"""Bước silver: bronze/cdc -> silver/<bảng>, bản mới nhất theo khóa.

- Mỗi key_id lấy sự kiện có offset lớn nhất (mỗi topic 1 partition nên offset là thứ tự thời gian).
- op='d' (xóa) -> dòng biến mất; tombstone (op='t') bỏ qua.
- Parse after_json thành cột có kiểu. TRY_CAST: giá trị sai kiểu thành NULL để data contract bắt,
  thay vì làm bước silver lỗi.
- Chỉ ghi version mới khi nội dung đổi (lake.overwrite_if_changed).
"""

from __future__ import annotations

from typing import Any

import duckdb

from .. import lake
from . import progress
from .bronze import BRONZE

# bảng Silver -> (topic, danh sách (cột, kiểu DuckDB))
TABLES: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "accounts": ("vin.crm.accounts", [
        ("id", "VARCHAR"), ("display_name", "VARCHAR"), ("region", "VARCHAR"),
        ("segment", "VARCHAR"), ("status", "VARCHAR"), ("credit_vnd", "BIGINT"),
        ("updated_at", "VARCHAR"),
    ]),
    "orders": ("vin.erp.orders", [
        ("id", "VARCHAR"), ("account_id", "VARCHAR"), ("amount_vnd", "BIGINT"),
        ("status", "VARCHAR"), ("ordered_at", "VARCHAR"), ("updated_at", "VARCHAR"),
    ]),
    "credit_requests": ("vin.erp.credit_requests", [
        ("id", "VARCHAR"), ("account_id", "VARCHAR"), ("requested_vnd", "BIGINT"),
        ("reason", "VARCHAR"), ("status", "VARCHAR"), ("idempotency_key", "VARCHAR"),
        ("created_at", "VARCHAR"), ("updated_at", "VARCHAR"),
    ]),
}


def latest_sql(columns: list[tuple[str, str]]) -> str:
    cols = ",\n       ".join(
        f"TRY_CAST(json_extract_string(after_json, '$.{c}') AS {t}) AS {c}" for c, t in columns)
    return f"""
WITH ranked AS (
    SELECT key_id, op, after_json,
           ROW_NUMBER() OVER (PARTITION BY key_id ORDER BY offset_id DESC) AS rn
    FROM bronze
    WHERE topic = $topic AND op <> 't'
)
SELECT {cols}
FROM ranked
WHERE rn = 1 AND op <> 'd'
ORDER BY key_id
"""


def run(airflow_run_id: str) -> dict[str, Any]:
    bronze_version = lake.version(BRONZE)
    bronze = lake.read(BRONZE, version=bronze_version,
                       columns=["topic", "offset_id", "key_id", "op", "after_json"])
    if bronze is None:
        return {"changed": False, "rows": 0, "_outputs": [], "message": "bronze chưa có dữ liệu"}
    con = duckdb.connect()
    con.register("bronze", bronze)
    changed_any, outputs, total = False, [], 0
    for name, (topic, columns) in TABLES.items():
        data = con.execute(latest_sql(columns), {"topic": topic}).fetch_arrow_table()
        changed, ver = lake.overwrite_if_changed(f"silver/{name}", data, sort_by="id")
        changed_any |= changed
        total += data.num_rows
        outputs.append((f"silver/{name}", ver, data.num_rows))
    con.close()
    progress.record_silver(bronze_version)
    return {"changed": changed_any, "rows": total, "_outputs": outputs}
