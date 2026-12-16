"""Bước bronze: Kafka (Debezium) -> bronze/cdc, chỉ nối thêm.

Nguồn sự thật cho "đã đọc tới đâu" là chính lakehouse: offset lớn nhất mỗi
topic/partition trong bronze/cdc và quarantine/envelope. Không dùng consumer
group commit, nên chạy lại (replay) không bao giờ ghi trùng dòng.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

import pyarrow as pa
from confluent_kafka import Consumer, KafkaError, KafkaException, TopicPartition

from .. import config, lake, metrics

BRONZE = "bronze/cdc"
QUARANTINE = "quarantine/envelope"
OPS = {"c", "u", "d", "r"}

BRONZE_SCHEMA = pa.schema([
    ("topic", pa.string()),
    ("partition", pa.int32()),
    ("offset_id", pa.int64()),
    ("key_id", pa.string()),
    ("op", pa.string()),            # c|u|d|r, hoặc t = tombstone (silver bỏ qua)
    ("after_json", pa.string()),    # null khi xóa / tombstone
    ("source_ms", pa.int64()),      # source.ts_ms: lúc nguồn ghi
    ("ingested_ms", pa.int64()),    # lúc vào bronze (cùng giá trị cho cả lô)
])
QUARANTINE_SCHEMA = pa.schema([
    ("topic", pa.string()),
    ("partition", pa.int32()),
    ("offset_id", pa.int64()),
    ("reason", pa.string()),
    ("raw", pa.string()),
    ("ingested_ms", pa.int64()),
])


def processed_offsets() -> dict[tuple[str, int], int]:
    """Offset lớn nhất đã xử lý (vào bronze hoặc quarantine) cho mỗi (topic, partition)."""
    done: dict[tuple[str, int], int] = {}
    for name in (BRONZE, QUARANTINE):
        t = lake.read(name, columns=["topic", "partition", "offset_id"])
        if t is None:
            continue
        for topic, part, off in zip(*(t.column(c).to_pylist() for c in ("topic", "partition", "offset_id"))):
            key = (topic, part)
            done[key] = max(done.get(key, -1), off)
    return done


def _id_re(prefix: str) -> re.Pattern:
    return re.compile(rf"^{prefix}-\d+$")


def check_envelope(topic: str, key: bytes | None, value: bytes | None) -> tuple[dict | None, str | None]:
    """Kiểm envelope. Trả (dòng bronze, None) nếu hợp lệ, (None, lý do) nếu sai."""
    _, prefix = config.CDC_TOPICS[topic]
    try:
        key_obj = json.loads(key) if key else None
    except ValueError:
        return None, "key không phải JSON"
    key_id = key_obj.get("id") if isinstance(key_obj, dict) else None
    if not isinstance(key_id, str) or not _id_re(prefix).match(key_id):
        return None, f"khóa thiếu hoặc sai dạng {prefix}-<số>"
    if value is None:  # tombstone sau sự kiện xóa
        return {"key_id": key_id, "op": "t", "after_json": None, "source_ms": None}, None
    try:
        env = json.loads(value)
    except ValueError:
        return None, "value không phải JSON"
    op = env.get("op")
    if op not in OPS:
        return None, f"op không hợp lệ: {op!r}"
    after = env.get("after")
    if op != "d":
        if not isinstance(after, dict) or after.get("id") != key_id:
            return None, "thiếu after hoặc after.id khác khóa"
    source_ms = (env.get("source") or {}).get("ts_ms")
    if not isinstance(source_ms, int):
        return None, "thiếu source.ts_ms"
    return {
        "key_id": key_id,
        "op": op,
        "after_json": json.dumps(after, ensure_ascii=False, sort_keys=True) if op != "d" else None,
        "source_ms": source_ms,
    }, None


def run(airflow_run_id: str) -> dict[str, Any]:
    done = processed_offsets()
    consumer = Consumer({
        "bootstrap.servers": config.KAFKA_BOOTSTRAP,
        "group.id": "vin-pipeline-bronze",   # không commit: offset nằm trong bronze
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
        "enable.partition.eof": True,
    })
    rows: list[dict] = []
    bad: list[dict] = []
    try:
        meta = consumer.list_topics(timeout=10)
        assignments: list[TopicPartition] = []
        targets: dict[tuple[str, int], int] = {}
        for topic in config.CDC_TOPICS:
            if topic not in meta.topics:
                continue  # connector chưa tạo topic (chưa có dữ liệu)
            for part in meta.topics[topic].partitions:
                low, high = consumer.get_watermark_offsets(TopicPartition(topic, part), timeout=10)
                start = max(done.get((topic, part), -1) + 1, low)
                if start < high:
                    assignments.append(TopicPartition(topic, part, start))
                    targets[(topic, part)] = high
        if assignments:
            consumer.assign(assignments)
            deadline = time.monotonic() + config.BRONZE_MAX_SECONDS
            remaining = dict(targets)
            while remaining and time.monotonic() < deadline and len(rows) + len(bad) < config.BRONZE_MAX_MESSAGES:
                msg = consumer.poll(1.0)
                if msg is None:
                    continue
                if msg.error():
                    if msg.error().code() == KafkaError._PARTITION_EOF:
                        remaining.pop((msg.topic(), msg.partition()), None)
                        continue
                    raise KafkaException(msg.error())
                tp = (msg.topic(), msg.partition())
                row, reason = check_envelope(msg.topic(), msg.key(), msg.value())
                base = {"topic": msg.topic(), "partition": msg.partition(), "offset_id": msg.offset()}
                if row:
                    rows.append({**base, **row})
                else:
                    raw = (msg.value() or b"")[:2000].decode("utf-8", "replace")
                    bad.append({**base, "reason": reason, "raw": raw})
                if msg.offset() + 1 >= targets[tp]:
                    remaining.pop(tp, None)
    finally:
        consumer.close()

    now_ms = int(time.time() * 1000)
    if bad:
        lake.append(QUARANTINE, pa.Table.from_pylist([{**b, "ingested_ms": now_ms} for b in bad],
                                                     schema=QUARANTINE_SCHEMA))
        metrics.quarantine_rows_total.labels("envelope").inc(len(bad))
        metrics.contract_failures_total.labels("bronze.cdc", "envelope").inc(len(bad))
    if rows:
        lake.append(BRONZE, pa.Table.from_pylist([{**r, "ingested_ms": now_ms} for r in rows],
                                                 schema=BRONZE_SCHEMA))
        for topic in {r["topic"] for r in rows}:
            metrics.bronze_rows_total.labels(topic).inc(sum(1 for r in rows if r["topic"] == topic))
        newest = max((r["source_ms"] for r in rows if r["source_ms"] is not None), default=None)
        if newest is not None:
            metrics.cdc_delay_seconds.set(max(0.0, (now_ms - newest) / 1000))
    from .progress import downstream_pending
    return {
        "changed": bool(rows),
        # DAG chạy tiếp khi có sự kiện mới HOẶC các bước sau chưa bắt kịp (xem progress.py)
        "pending": bool(rows) or downstream_pending(),
        "rows": len(rows),
        "quarantined": len(bad),
        "_outputs": [("bronze/cdc", lake.version(BRONZE), len(rows))] if rows else [],
    }


def last_cdc_delay() -> float | None:
    """Độ trễ CDC của lô bronze gần nhất (dùng khi publish và khi khởi động lại)."""
    t = lake.read(BRONZE, columns=["source_ms", "ingested_ms"])
    if t is None or t.num_rows == 0:
        return None
    ing = t.column("ingested_ms").to_pylist()
    last = max(ing)
    src = [s for s, i in zip(t.column("source_ms").to_pylist(), ing) if i == last and s is not None]
    return round(max(0.0, (last - max(src)) / 1000), 3) if src else None
