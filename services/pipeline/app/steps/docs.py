"""Các bước tài liệu: docs_bronze, docs_silver (docs_contract dùng contract.run, docs_embed ở giai đoạn 5).

docs_bronze đọc data/docs/policies.json, so revision (sha256(title + content)) với bản mới nhất
trong bronze/documents: tài liệu mới hoặc đổi -> nối dòng op='u'; tài liệu biến mất khỏi file ->
nối dòng op='d'. Giống CDC: bronze chỉ nối thêm, silver lấy bản mới nhất theo doc_id.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

import duckdb
import pyarrow as pa

from .. import config, lake, metrics

BRONZE_DOCS = "bronze/documents"
QUARANTINE_DOCS = "quarantine/documents"
FIELDS = ["doc_id", "title", "category", "min_role", "content"]

DOCS_SCHEMA = pa.schema([
    ("doc_id", pa.string()),
    ("revision", pa.string()),
    ("op", pa.string()),           # u = thêm/sửa, d = xóa khỏi file
    ("doc_json", pa.string()),
    ("ingested_ms", pa.int64()),
])


def revision(title: str, content: str) -> str:
    return hashlib.sha256((title + content).encode("utf-8")).hexdigest()


def _latest(bronze: pa.Table | None) -> dict[str, tuple[str, str]]:
    """doc_id -> (op, revision) của dòng mới nhất trong bronze/documents."""
    if bronze is None:
        return {}
    out: dict[str, tuple[int, str, str]] = {}
    for d, r, op, ts in zip(*(bronze.column(c).to_pylist() for c in ("doc_id", "revision", "op", "ingested_ms"))):
        if d not in out or ts >= out[d][0]:
            out[d] = (ts, op, r)
    return {d: (op, r) for d, (_, op, r) in out.items()}


def run_bronze(airflow_run_id: str) -> dict[str, Any]:
    with open(config.DOCS_PATH, encoding="utf-8") as f:
        docs = json.load(f)
    latest = _latest(lake.read(BRONZE_DOCS))
    now_ms = int(time.time() * 1000)
    rows, bad, seen = [], [], set()
    for d in docs:
        doc_id = d.get("id") if isinstance(d, dict) else None
        if not isinstance(doc_id, str) or not doc_id:
            bad.append({"raw": json.dumps(d, ensure_ascii=False)[:2000], "reason": "thiếu id"})
            continue
        seen.add(doc_id)
        body = {"doc_id": doc_id, **{k: d.get(k) for k in FIELDS[1:]}}
        rev = revision(str(body["title"] or ""), str(body["content"] or ""))
        if latest.get(doc_id) != ("u", rev):
            rows.append({"doc_id": doc_id, "revision": rev, "op": "u",
                         "doc_json": json.dumps(body, ensure_ascii=False, sort_keys=True), "ingested_ms": now_ms})
    for doc_id, (op, rev) in latest.items():
        if op == "u" and doc_id not in seen:
            rows.append({"doc_id": doc_id, "revision": rev, "op": "d", "doc_json": None, "ingested_ms": now_ms})
    if bad:
        lake.append(QUARANTINE_DOCS, pa.Table.from_pylist(
            [{**b, "ingested_ms": now_ms} for b in bad],
            schema=pa.schema([("raw", pa.string()), ("reason", pa.string()), ("ingested_ms", pa.int64())])))
        metrics.quarantine_rows_total.labels("envelope").inc(len(bad))
    if rows:
        lake.append(BRONZE_DOCS, pa.Table.from_pylist(rows, schema=DOCS_SCHEMA))
    return {"changed": bool(rows), "rows": len(rows), "quarantined": len(bad),
            "_outputs": [(BRONZE_DOCS, lake.version(BRONZE_DOCS), len(rows))] if rows else []}


DOCS_SILVER_SQL = """
WITH ranked AS (
    SELECT doc_id, revision, op, doc_json,
           ROW_NUMBER() OVER (PARTITION BY doc_id ORDER BY ingested_ms DESC) AS rn
    FROM bronze_documents
)
SELECT doc_id,
       json_extract_string(doc_json, '$.title')    AS title,
       json_extract_string(doc_json, '$.category') AS category,
       json_extract_string(doc_json, '$.min_role') AS min_role,
       json_extract_string(doc_json, '$.content')  AS content,
       revision
FROM ranked
WHERE rn = 1 AND op <> 'd'
ORDER BY doc_id
"""


def run_silver(airflow_run_id: str) -> dict[str, Any]:
    bronze = lake.read(BRONZE_DOCS)
    if bronze is None:
        return {"changed": False, "rows": 0, "_outputs": [], "message": "bronze/documents chưa có dữ liệu"}
    con = duckdb.connect()
    con.register("bronze_documents", bronze)
    data = con.execute(DOCS_SILVER_SQL).fetch_arrow_table()
    con.close()
    changed, ver = lake.overwrite_if_changed("silver/documents", data, sort_by="doc_id")
    return {"changed": changed, "rows": data.num_rows, "_outputs": [("silver/documents", ver, data.num_rows)]}


class NotImplementedYet(Exception):
    pass


def run_embed(airflow_run_id: str) -> dict[str, Any]:
    raise NotImplementedYet("docs_embed: cài ở giai đoạn 5 (embed qua LiteLLM -> Qdrant)")
