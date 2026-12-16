"""mcp-data (28112): 5 công cụ chỉ đọc. CRM/ERP từ Postgres (agent_app), Gold từ API pipeline."""

from __future__ import annotations

from typing import Annotated

from mcp.server.fastmcp import Context
from pydantic import Field

from mcpkit import ToolFailure, build_app, invalid, new_server, not_found, secure_tool
from mcpkit.db import fetch
from mcpkit.util import HttpUpstream, check_choice, check_limit, check_str, env, jsonable

SERVER = "mcp-data"
mcp = new_server(
    SERVER,
    "Dữ liệu khách hàng (CRM), đơn hàng và yêu cầu hạn mức (ERP), số liệu Gold đã công bố và lineage. "
    "Chỉ đọc. Số tiền là VND (int).",
)
pipeline = HttpUpstream(env("PIPELINE_URL", "http://pipeline:8000"), env("PIPELINE_TOKEN", ""))

SEGMENTS = ("sme", "mid", "enterprise")
ERP_KINDS = ("orders", "credit_requests")
ERP_STATUS = {"orders": ("draft", "confirmed", "paid"), "credit_requests": ("submitted", "approved", "rejected")}
GOLD_VIEWS = ("account_facts", "region_summary")

DATASETS = {
    "crm.accounts": {
        "description": "Khách hàng (CRM). Đọc bằng read_crm.",
        "source": "postgres",
        "columns": [
            ("id", "text", "mã khách C-xxxx"), ("display_name", "text", "tên công ty"), ("region", "text", "vùng"),
            ("segment", "text", "sme|mid|enterprise"), ("status", "text", "active|paused|pending"),
            ("credit_vnd", "bigint", "hạn mức tín dụng hiện tại, VND"), ("updated_at", "timestamptz", "cập nhật lần cuối"),
        ],
    },
    "erp.orders": {
        "description": "Đơn hàng (ERP). Đọc bằng read_erp kind=orders.",
        "source": "postgres",
        "columns": [
            ("id", "text", "mã đơn O-xxxx"), ("account_id", "text", "mã khách"), ("amount_vnd", "bigint", "giá trị đơn, VND"),
            ("status", "text", "draft|confirmed|paid"), ("ordered_at", "timestamptz", "ngày đặt đơn"),
            ("updated_at", "timestamptz", "cập nhật lần cuối"),
        ],
    },
    "erp.credit_requests": {
        "description": "Yêu cầu nâng hạn mức (ERP). Đọc bằng read_erp kind=credit_requests; tạo bằng create_credit_request.",
        "source": "postgres",
        "columns": [
            ("id", "text", "mã R-<số>"), ("account_id", "text", "mã khách"), ("requested_vnd", "bigint", "hạn mức đề nghị, VND"),
            ("reason", "text", "lý do"), ("status", "text", "submitted|approved|rejected"),
            ("idempotency_key", "text", "khóa chống trùng"), ("created_at", "timestamptz", "thời điểm tạo"),
            ("updated_at", "timestamptz", "cập nhật lần cuối"),
        ],
    },
    "gold.account_facts": {
        "description": "Số liệu tổng hợp mỗi khách từ lakehouse Gold đã công bố. Đọc bằng query_gold view=account_facts.",
        "source": "gold",
        "columns": [
            ("account_id", "text", "mã khách"), ("display_name", "text", "tên"), ("region", "text", "vùng"),
            ("segment", "text", "phân khúc"), ("status", "text", "trạng thái"), ("credit_vnd", "bigint", "hạn mức"),
            ("confirmed_order_count", "int", "số đơn xác nhận (status confirmed hoặc paid, docs/DEFINITIONS.md)"),
            ("confirmed_total_vnd", "bigint", "tổng giá trị đơn xác nhận, VND"),
            ("open_request_count", "int", "số yêu cầu hạn mức đang mở (submitted)"),
        ],
    },
    "gold.region_summary": {
        "description": "Tổng hợp theo vùng từ Gold đã công bố. Đọc bằng query_gold view=region_summary.",
        "source": "gold",
        "columns": [
            ("region", "text", "vùng"), ("account_count", "int", "số khách"), ("active_account_count", "int", "số khách active"),
            ("total_credit_vnd", "bigint", "tổng hạn mức"), ("confirmed_order_count", "int", "số đơn xác nhận"),
            ("confirmed_total_vnd", "bigint", "tổng giá trị xác nhận"), ("open_request_count", "int", "số yêu cầu mở"),
        ],
    },
}


@secure_tool(mcp, SERVER)
async def describe_dataset(
    ctx: Context,
    name: Annotated[str | None, Field(description="crm.accounts | erp.orders | erp.credit_requests | gold.account_facts | gold.region_summary; bỏ trống = tất cả")] = None,
) -> dict:
    """Mô tả các tập dữ liệu có thể truy vấn (cột, kiểu, ý nghĩa, nguồn).
    Dùng khi cần biết có dữ liệu gì hoặc một cột nghĩa là gì trước khi gọi công cụ đọc.
    Quyền: viewer, analyst, admin, research."""
    if name:
        if name not in DATASETS:
            raise not_found(f"không có tập dữ liệu {name!r}")
        names = [name]
    else:
        names = list(DATASETS)
    return {
        "datasets": [
            {
                "name": n,
                "description": DATASETS[n]["description"],
                "source": DATASETS[n]["source"],
                "columns": [{"name": c, "type": t, "description": d} for c, t, d in DATASETS[n]["columns"]],
            }
            for n in names
        ]
    }


@secure_tool(mcp, SERVER)
async def read_crm(
    ctx: Context,
    account_id: Annotated[str | None, Field(description="mã khách, vd. C-1001")] = None,
    region: Annotated[str | None, Field(description="tên vùng, khớp chính xác")] = None,
    segment: Annotated[str | None, Field(description="sme | mid | enterprise")] = None,
    limit: Annotated[int | None, Field(description="số dòng tối đa 1..1000, mặc định 20")] = None,
) -> dict:
    """Đọc thông tin khách hàng từ CRM: tên, vùng, phân khúc, trạng thái, hạn mức tín dụng (credit_vnd, VND).
    Dùng khi hỏi về một khách cụ thể (theo account_id) hoặc liệt kê khách theo vùng/phân khúc.
    Không có khách -> count=0. Quyền: viewer, analyst, admin."""
    account_id = check_str("account_id", account_id, 1, 40)
    region = check_str("region", region, 1, 100)
    segment = check_choice("segment", segment, SEGMENTS)
    lim = check_limit(limit, 20, 1000)
    rows = await fetch(
        """SELECT id, display_name, region, segment, status, credit_vnd, updated_at
             FROM crm.accounts
            WHERE (%(id)s::text IS NULL OR id = %(id)s)
              AND (%(region)s::text IS NULL OR region = %(region)s)
              AND (%(segment)s::text IS NULL OR segment = %(segment)s)
            ORDER BY id LIMIT %(lim)s""",
        {"id": account_id, "region": region, "segment": segment, "lim": lim},
    )
    return {"count": len(rows), "rows": jsonable(rows)}


@secure_tool(mcp, SERVER)
async def read_erp(
    ctx: Context,
    account_id: Annotated[str | None, Field(description="mã khách, vd. C-1001")] = None,
    kind: Annotated[str, Field(description="orders | credit_requests")] = "orders",
    status: Annotated[str | None, Field(description="orders: draft|confirmed|paid; credit_requests: submitted|approved|rejected")] = None,
    limit: Annotated[int | None, Field(description="số dòng tối đa 1..1000, mặc định 20")] = None,
) -> dict:
    """Đọc dữ liệu ERP: đơn hàng (kind=orders) hoặc yêu cầu nâng hạn mức (kind=credit_requests), lọc theo khách/trạng thái.
    Dùng khi cần chi tiết đơn hàng hoặc lịch sử yêu cầu hạn mức. Mới nhất trước.
    Quyền: analyst, admin (viewer bị từ chối)."""
    kind = check_choice("kind", kind, ERP_KINDS, required=True)
    account_id = check_str("account_id", account_id, 1, 40)
    status = check_choice("status", status, ERP_STATUS[kind])
    lim = check_limit(limit, 20, 1000)
    if kind == "orders":
        sql = """SELECT id, account_id, amount_vnd, status, ordered_at, updated_at FROM erp.orders"""
    else:
        sql = """SELECT id, account_id, requested_vnd, reason, status, idempotency_key, created_at, updated_at
                   FROM erp.credit_requests"""
    rows = await fetch(
        sql
        + """ WHERE (%(id)s::text IS NULL OR account_id = %(id)s)
                AND (%(status)s::text IS NULL OR status = %(status)s)
              ORDER BY updated_at DESC, id LIMIT %(lim)s""",
        {"id": account_id, "status": status, "lim": lim},
    )
    return {"kind": kind, "count": len(rows), "rows": jsonable(rows)}


@secure_tool(mcp, SERVER)
async def query_gold(
    ctx: Context,
    view: Annotated[str, Field(description="account_facts | region_summary")],
    account_id: Annotated[str | None, Field(description="bắt buộc với account_facts; không dùng với region_summary")] = None,
) -> dict:
    """Đọc số liệu Gold ĐÃ CÔNG BỐ từ lakehouse: account_facts (mỗi khách: hạn mức, số đơn xác nhận
    confirmed_order_count, doanh thu xác nhận confirmed_total_vnd, số yêu cầu mở) hoặc region_summary (theo vùng).
    Dùng cho câu hỏi doanh thu/tổng hợp. Luôn kèm gold_version: hãy nêu phiên bản này khi trả lời.
    Quyền: viewer, analyst, admin."""
    view = check_choice("view", view, GOLD_VIEWS, required=True)
    account_id = check_str("account_id", account_id, 1, 40)
    if view == "region_summary":
        if account_id:
            raise invalid("region_summary không nhận account_id")
        data = await pipeline.request("GET", "/gold/region_summary")
        return {"view": view, "gold_version": data.get("gold_version"), "published_at": data.get("published_at"), "rows": data.get("rows", [])}
    if not account_id:
        raise invalid("account_facts cần account_id")
    try:
        data = await pipeline.request("GET", f"/facts/{account_id}", not_found_msg="no-facts")
    except ToolFailure as e:  # khách không có trong Gold -> rows rỗng, vẫn nêu phiên bản
        if e.code != "not_found":
            raise
        pub = await pipeline.request("GET", "/publication")
        return {"view": view, "gold_version": pub.get("gold_version"), "published_at": pub.get("published_at"), "rows": []}
    row = {k: v for k, v in data.items() if k not in ("gold_version", "published_at", "region_summary_version")}
    return {"view": view, "gold_version": data.get("gold_version"), "published_at": data.get("published_at"), "rows": [row]}


@secure_tool(mcp, SERVER)
async def get_lineage(
    ctx: Context,
    limit: Annotated[int | None, Field(description="số sự kiện 1..100, mặc định 10")] = None,
) -> dict:
    """Xem lineage (OpenLineage) gần nhất của pipeline: bước nào chạy lúc nào, đọc/ghi bảng nào, bao nhiêu dòng,
    kèm gold_version đang công bố. Dùng khi được hỏi số liệu lấy từ đâu/phiên bản nào.
    Quyền: viewer, analyst, admin."""
    lim = check_limit(limit, 10, 100)
    pub = await pipeline.request("GET", "/publication")
    data = await pipeline.request("GET", "/lineage/events", params={"limit": lim})
    return {"gold_version": pub.get("gold_version"), "published_at": pub.get("published_at"), "events": data.get("events", [])[:lim]}


app = build_app(mcp)
