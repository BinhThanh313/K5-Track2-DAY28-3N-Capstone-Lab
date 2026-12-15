"""Bước publish: công bố version Gold mới nhất.

1. v = version mới nhất của gold/account_facts. Nếu đã công bố v -> changed=false.
2. Trong MỘT transaction Postgres (role ingest): upsert serving.account_features với gold_version=v,
   xóa khách không còn trong Gold.
3. Ghi manifests/latest.json (+ manifests/history/v<v>.json), cập nhật gauge.
API đọc (GET /facts...) chỉ đọc Gold tại version trong manifest, không phải bản Delta mới nhất.
"""

from __future__ import annotations

import time
from typing import Any

import psycopg

from .. import config, lake, metrics
from .bronze import last_cdc_delay

MANIFEST = "manifests/latest.json"

COLUMNS = ["account_id", "display_name", "region", "segment", "status", "credit_vnd",
           "confirmed_order_count", "confirmed_total_vnd", "open_request_count"]

UPSERT_SQL = f"""
INSERT INTO serving.account_features ({", ".join(COLUMNS)}, gold_version, published_at)
VALUES ({", ".join(["%s"] * len(COLUMNS))}, %s, %s)
ON CONFLICT (account_id) DO UPDATE SET
    {", ".join(f"{c} = EXCLUDED.{c}" for c in COLUMNS[1:])},
    gold_version = EXCLUDED.gold_version,
    published_at = EXCLUDED.published_at
"""


def manifest() -> dict[str, Any] | None:
    return lake.get_json(MANIFEST)


def refresh_gauges(m: dict[str, Any] | None) -> None:
    if not m:
        return
    metrics.gold_version.set(m["gold_version"])
    metrics.published_seconds.set(m["published_ms"] / 1000)
    if m.get("cdc_delay_seconds") is not None:
        metrics.cdc_delay_seconds.set(m["cdc_delay_seconds"])


def run(airflow_run_id: str) -> dict[str, Any]:
    v = lake.version("gold/account_facts")
    if v is None:
        return {"changed": False, "rows": 0, "_outputs": [], "message": "chưa có Gold"}
    current = manifest()
    if current and current["gold_version"] == v:
        refresh_gauges(current)
        return {"changed": False, "rows": current["rows"], "gold_version": v, "_outputs": []}

    facts = lake.read("gold/account_facts", version=v)
    rows = facts.to_pylist()
    published_ms = int(time.time() * 1000)
    published_at = lake.iso_ms(published_ms)
    with psycopg.connect(config.SERVING_DSN) as conn:   # with = một transaction, commit khi thoát
        with conn.cursor() as cur:
            cur.executemany(UPSERT_SQL, [[r[c] for c in COLUMNS] + [v, published_at] for r in rows])
            cur.execute("DELETE FROM serving.account_features WHERE NOT (account_id = ANY(%s))",
                        ([r["account_id"] for r in rows],))
            deleted = cur.rowcount

    m = {
        "gold_version": v,
        "region_summary_version": lake.version("gold/region_summary"),
        "published_at": published_at,
        "published_ms": published_ms,
        "cdc_delay_seconds": last_cdc_delay(),
        "rows": len(rows),
        "airflow_run_id": airflow_run_id,
    }
    lake.put_json(f"manifests/history/v{v:06d}.json", m)
    lake.put_json(MANIFEST, m)
    refresh_gauges(m)
    return {"changed": True, "rows": len(rows), "deleted": deleted, "gold_version": v,
            "_outputs": [("serving.account_features", v, len(rows)), (MANIFEST, v, len(rows))]}
