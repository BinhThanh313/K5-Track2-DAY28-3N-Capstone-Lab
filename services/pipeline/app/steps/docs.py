"""Các bước tài liệu: docs_bronze, docs_silver, docs_embed (docs_contract dùng contract.run).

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

from datetime import datetime, timezone

from .. import config, lake, metrics, qdrant

BRONZE_DOCS = "bronze/documents"
SILVER_DOCS = "silver/documents"
DOCS_SILVER_STATE = "state/docs_silver.json"
DOCS_EMBED_STATE = "state/docs_embed.json"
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
    return {"changed": bool(rows), "pending": bool(rows) or docs_pending(),
            "rows": len(rows), "quarantined": len(bad),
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
    bronze_version = lake.version(BRONZE_DOCS)
    bronze = lake.read(BRONZE_DOCS, version=bronze_version)
    if bronze is None:
        return {"changed": False, "rows": 0, "_outputs": [], "message": "bronze/documents chưa có dữ liệu"}
    con = duckdb.connect()
    con.register("bronze_documents", bronze)
    data = con.execute(DOCS_SILVER_SQL).fetch_arrow_table()
    con.close()
    changed, ver = lake.overwrite_if_changed(SILVER_DOCS, data, sort_by="doc_id")
    lake.put_json(DOCS_SILVER_STATE, {"bronze_version": bronze_version})
    return {"changed": changed, "rows": data.num_rows, "_outputs": [("silver/documents", ver, data.num_rows)]}


class NotImplementedYet(Exception):
    """Giữ lại cho tương thích main.py (không còn dùng)."""


def docs_pending() -> bool:
    """Các bước sau docs_bronze chưa bắt kịp: silver chưa xử lý bronze hiện tại, hoặc contract
    đã ĐẠT cho silver hiện tại mà Qdrant chưa nạp đúng version đó. Contract vi phạm -> không pending."""
    from .contract import passed_for_current_silver

    bronze_v = lake.version(BRONZE_DOCS)
    if bronze_v is None:
        return False
    s = lake.get_json(DOCS_SILVER_STATE)
    if not s or s.get("bronze_version") != bronze_v:
        return True
    if passed_for_current_silver("docs_contract", ["documents"]):
        e = lake.get_json(DOCS_EMBED_STATE)
        return (not e or e.get("silver_version") != lake.version(SILVER_DOCS)
                or e.get("embedder") != config.EMBEDDER)       # đổi bộ embed -> phải nạp lại
    return False


def run_embed(airflow_run_id: str) -> dict[str, Any]:
    """silver/documents -> Qdrant `docs` (contracts/qdrant.md).

    1. Tạo collection (384 chiều, cosine) + payload index doc_id/category/min_role nếu chưa có.
    2. Chỉ embed tài liệu mới, đổi revision hoặc đổi bộ embed (theo lô 16); kiểm 384 chiều, sai thì lỗi trước khi ghi.
    3. Upsert point id = uuid5(doc_id); xóa point có doc_id không còn trong Silver.
    4. Gauge day28_pipeline_docs_indexed = số point.
    """
    from .contract import passed_for_current_silver

    if not passed_for_current_silver("docs_contract", ["documents"]):
        raise RuntimeError("docs_contract chưa ĐẠT cho silver/documents hiện tại: không nạp Qdrant")
    silver_v = lake.version(SILVER_DOCS)
    docs = lake.read(SILVER_DOCS, version=silver_v).to_pylist()

    qdrant.ensure_collection()
    existing = qdrant.existing_points()
    # embed lại khi nội dung đổi HOẶC point được embed bằng bộ embed khác (vector không cùng không gian)
    todo = [d for d in docs
            if (existing.get(d["doc_id"], {}).get("revision"), existing.get(d["doc_id"], {}).get("embedder"))
            != (d["revision"], config.EMBEDDER)]
    vectors = qdrant.embed([f"{d['title']}\n\n{d['content']}" for d in todo]) if todo else []

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    qdrant.upsert([{
        "id": qdrant.point_id(d["doc_id"]),
        "vector": v,
        "payload": {k: d[k] for k in ("doc_id", "title", "category", "min_role", "content", "revision")}
                   | {"indexed_at": now, "embedder": config.EMBEDDER},
    } for d, v in zip(todo, vectors)])
    keep = {d["doc_id"] for d in docs}
    stale = [p["id"] for doc_id, p in existing.items() if doc_id not in keep]
    qdrant.delete(stale)

    n = qdrant.count()
    metrics.docs_indexed.set(n)
    lake.put_json(DOCS_EMBED_STATE, {"silver_version": silver_v, "points": n, "indexed_at": now,
                                      "embedder": config.EMBEDDER})
    return {"changed": bool(todo or stale), "embedded": len(todo), "deleted": len(stale), "points": n,
            "_outputs": [(f"qdrant://{config.QDRANT_COLLECTION}", silver_v, n)]}
