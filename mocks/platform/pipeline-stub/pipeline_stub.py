"""pipeline-stub (profile mock): giả lập API đọc của service `pipeline` (vai A) theo contracts/pipeline-api/.

Không có lakehouse: "Gold" được tính thẳng từ Postgres bằng vai trò agent_app (chỉ đọc), cùng định nghĩa
docs/DEFINITIONS.md (đơn xác nhận = status IN ('confirmed','paid')). Nhờ vậy mcp-data và bộ test có số
khớp nguồn. Chỉ dùng khi phát triển; KHÔNG bật trong `make up`.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route

CONTRACTS = Path(os.environ.get("CONTRACTS_DIR", "/contracts/pipeline-api"))
TOKEN = os.environ["PIPELINE_TOKEN"]
VERSION = int(os.environ.get("STUB_GOLD_VERSION", "1"))
PUBLISHED = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
CONFIRMED = ["confirmed", "paid"]

FACTS_SQL = """
SELECT a.id AS account_id, a.display_name, a.region, a.segment, a.status, a.credit_vnd,
       count(o.id) FILTER (WHERE o.status = ANY(%(st)s))::int                       AS confirmed_order_count,
       coalesce(sum(o.amount_vnd) FILTER (WHERE o.status = ANY(%(st)s)), 0)::bigint AS confirmed_total_vnd,
       (SELECT count(*) FROM erp.credit_requests r
         WHERE r.account_id = a.id AND r.status = 'submitted')::int                 AS open_request_count
  FROM crm.accounts a LEFT JOIN erp.orders o ON o.account_id = a.id
 WHERE (%(id)s::text IS NULL OR a.id = %(id)s)
   AND (%(region)s::text IS NULL OR a.region = %(region)s)
   AND (%(segment)s::text IS NULL OR a.segment = %(segment)s)
 GROUP BY a.id
 ORDER BY a.id
 LIMIT %(limit)s
"""


def _query(sql: str, params: dict) -> list[dict]:
    with psycopg.connect(
        host=os.environ.get("PGHOST", "postgres"), dbname="capstone", user="agent_app",
        password=os.environ["PGPASSWORD"], row_factory=dict_row, connect_timeout=5,
    ) as conn:
        return conn.execute(sql, params).fetchall()


def _facts(account_id=None, region=None, segment=None, limit=500) -> list[dict]:
    return _query(FACTS_SQL, {"id": account_id, "region": region, "segment": segment, "limit": limit, "st": CONFIRMED})


def _unauthorized(request: Request) -> JSONResponse | None:
    if request.headers.get("authorization") != f"Bearer {TOKEN}":
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    return None


def _meta() -> dict:
    return {"gold_version": VERSION, "published_at": PUBLISHED}


async def health(_: Request):
    return JSONResponse({"status": "ok"})


async def metrics(_: Request):
    return PlainTextResponse(f"# stub\nday28_pipeline_gold_version {VERSION}\n")


async def publication(request: Request):
    if (r := _unauthorized(request)):
        return r
    rows = len(_facts())
    return JSONResponse({**_meta(), "region_summary_version": VERSION, "cdc_delay_seconds": 0.0,
                         "rows": rows, "airflow_run_id": "stub"})


async def fact_one(request: Request):
    if (r := _unauthorized(request)):
        return r
    account_id = request.path_params["account_id"]
    rows = _facts(account_id=account_id, limit=1)
    if not rows:
        return JSONResponse({"detail": "account not found", "account_id": account_id, "gold_version": VERSION},
                            status_code=404)
    return JSONResponse({**rows[0], **_meta(), "source": "gold/account_facts"})


async def fact_list(request: Request):
    if (r := _unauthorized(request)):
        return r
    q = request.query_params
    limit = max(1, min(int(q.get("limit", "50")), 500))
    rows = _facts(region=q.get("region") or None, segment=q.get("segment") or None, limit=limit)
    return JSONResponse({**_meta(), "count": len(rows), "rows": rows})


async def region_summary(request: Request):
    if (r := _unauthorized(request)):
        return r
    facts = _facts()
    regions: dict[str, dict] = {}
    for f in facts:
        g = regions.setdefault(f["region"], {
            "region": f["region"], "account_count": 0, "active_account_count": 0, "total_credit_vnd": 0,
            "confirmed_order_count": 0, "confirmed_total_vnd": 0, "open_request_count": 0,
        })
        g["account_count"] += 1
        g["active_account_count"] += f["status"] == "active"
        g["total_credit_vnd"] += f["credit_vnd"]
        g["confirmed_order_count"] += f["confirmed_order_count"]
        g["confirmed_total_vnd"] += f["confirmed_total_vnd"]
        g["open_request_count"] += f["open_request_count"]
    return JSONResponse({**_meta(), "region_summary_version": VERSION, "rows": sorted(regions.values(), key=lambda g: g["region"])})


async def tables(request: Request):
    if (r := _unauthorized(request)):
        return r
    return JSONResponse(json.loads((CONTRACTS / "tables.json").read_text(encoding="utf-8")))


async def lineage(request: Request):
    if (r := _unauthorized(request)):
        return r
    limit = max(1, min(int(request.query_params.get("limit", "20")), 200))
    data = json.loads((CONTRACTS / "lineage_events.json").read_text(encoding="utf-8"))
    events = data["events"][:limit]
    return JSONResponse({"count": len(events), "events": events})


app = Starlette(routes=[
    Route("/health", health), Route("/metrics", metrics), Route("/publication", publication),
    Route("/facts", fact_list), Route("/facts/{account_id}", fact_one),
    Route("/gold/region_summary", region_summary), Route("/tables", tables), Route("/lineage/events", lineage),
])
