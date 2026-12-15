"""Tự kiểm CP1 (phần LiteLLM/embed) và CP4 (JWT, 3 MCP server, /mcp qua LiteLLM, idempotent).

Chạy BÊN TRONG container mcp-data (có authz, mcp SDK, httpx, psycopg và vào được mạng nội bộ):
    docker compose exec -T mcp-data python - < scripts/verify_platform.py
Không hardcode ID: lấy khách/tài liệu từ chính hệ thống. In PASS/FAIL/SKIP, thoát mã 1 nếu có FAIL.
Không in token hay khóa.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid

import httpx
import psycopg
from authz import issue
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

MCP = {
    "mcp_data": "http://mcp-data:8000/mcp",
    "mcp_knowledge": "http://mcp-knowledge:8000/mcp",
    "mcp_actions": "http://mcp-actions:8000/mcp",
}
LITELLM = "http://litellm:4000"
EXPECTED = {
    "mcp_data": {"describe_dataset", "read_crm", "read_erp", "query_gold", "get_lineage"},
    "mcp_knowledge": {"search_documents", "get_document"},
    "mcp_actions": {"create_credit_request"},
}
results: list[tuple[str, str, str]] = []


def record(status: str, name: str, detail: str = "") -> None:
    results.append((status, name, detail))
    print(f"[{status}] {name}" + (f" | {detail}" if detail else ""), flush=True)


def check(cond: bool, name: str, detail: str = "") -> bool:
    record("PASS" if cond else "FAIL", name, detail)
    return cond


async def call(url: str, headers: dict, tool: str | None = None, args: dict | None = None):
    async with streamablehttp_client(url, headers=headers, timeout=60) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            if tool is None:
                return (await s.list_tools()).tools
            res = await s.call_tool(tool, args or {})
            payload = res.structuredContent
            if payload is None and res.content:
                try:
                    payload = json.loads(res.content[0].text)
                except (ValueError, AttributeError):
                    payload = {"text": getattr(res.content[0], "text", "")}
            return res.isError, payload


def bearer(role: str) -> dict:
    return {"Authorization": f"Bearer {issue('verify-' + role, role, 300)}"}


def err_code(payload) -> str | None:
    return (payload or {}).get("error", {}).get("code") if isinstance(payload, dict) else None


async def main() -> int:
    master = {"Authorization": f"Bearer {os.environ.get('VERIFY_LITELLM_KEY', '')}"}
    analyst, viewer, research = bearer("analyst"), bearer("viewer"), bearer("research")

    # ---------------- CP1: LiteLLM + embed ----------------
    async with httpx.AsyncClient(base_url=LITELLM, timeout=120) as c:
        r = await c.get("/health/liveliness")
        check(r.status_code == 200, "CP1 litellm /health/liveliness", str(r.status_code))
        r = await c.get("/v1/models", headers={"Authorization": "Bearer sk-sai-khoa"})
        check(r.status_code == 401, "CP1 litellm key sai -> 401", str(r.status_code))
        models = {m["id"] for m in (await c.get("/v1/models", headers=master)).json().get("data", [])}
        check({"llm", "embed"} <= models, "CP1 alias llm + embed", ",".join(sorted(models)))
        r = await c.post("/v1/embeddings", headers=master, json={"model": "embed", "input": ["Ai được phê duyệt hạn mức?"]})
        dim = len(r.json()["data"][0]["embedding"]) if r.status_code == 200 else 0
        check(dim == 384, "CP1 POST /v1/embeddings model=embed -> 384 chiều", f"dim={dim}")
        r = await c.get("/metrics/")
        n = sum(1 for line in r.text.splitlines() if line.startswith("litellm_"))
        check(r.status_code == 200 and n > 0, "CP1 /metrics/ có litellm_*", f"{n} dòng")
        r = await c.get("/metrics", follow_redirects=False)
        check(r.status_code == 307, "CP1 /metrics (thiếu /) -> 307", str(r.status_code))
        if os.environ.get("HAS_LLM_KEY") == "1":
            r = await c.post("/v1/chat/completions", headers=master,
                             json={"model": "llm", "max_tokens": 20, "messages": [{"role": "user", "content": "Trả lời đúng một từ: xin chào"}]})
            ok = r.status_code == 200 and r.json()["choices"][0]["message"]["content"]
            check(bool(ok), "CP1 chat qua alias llm", str(r.status_code))
        else:
            record("SKIP", "CP1 chat qua alias llm", ".llm.env chưa có LLM_API_KEY")
        for alias in ("agent-api", "research-agent", "pipeline", "mcp-knowledge"):
            r = await c.get("/key/list", headers=master, params={"key_alias": alias, "return_full_object": "true"})
            keys = r.json().get("keys", []) if r.status_code == 200 else []
            budget = keys[0].get("max_budget") if keys else None
            check(bool(keys) and budget is not None, f"CP1 virtual key {alias} có ngân sách", f"max_budget={budget}")

    # ---------------- CP4: MCP trực tiếp ----------------
    for server, url in MCP.items():
        names = {t.name for t in await call(url, analyst)}
        check(EXPECTED[server] <= names, f"CP4 tools/list {server} (trực tiếp)", ",".join(sorted(names)))
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post(MCP["mcp_data"], json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                         headers={"Accept": "application/json, text/event-stream"})
        check(r.status_code == 401, "CP4 MCP không có token -> 401", str(r.status_code))
        forged = issue("x", "admin", 60, secret="khoa-gia-mao-0123456789abcdef-0123456789")
        r = await c.post(MCP["mcp_data"], json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                         headers={"Accept": "application/json, text/event-stream", "Authorization": f"Bearer {forged}"})
        check(r.status_code == 401, "CP4 MCP token ký sai khóa -> 401", str(r.status_code))

    is_err, crm = await call(MCP["mcp_data"], viewer, "read_crm", {"limit": 5})
    rows = (crm or {}).get("rows", [])
    if not check(not is_err and len(rows) > 0, "CP4 viewer read_crm được phép", f"{len(rows)} dòng"):
        record("SKIP", "CP4 các kiểm tra cần dữ liệu", "chưa có khách: chạy make mock-up (seed-small)")
        return summary()
    account = rows[0]["id"]

    is_err, p = await call(MCP["mcp_data"], viewer, "read_erp", {"kind": "orders"})
    check(is_err and err_code(p) == "forbidden", "CP4 viewer read_erp -> forbidden (MCP trực tiếp)", err_code(p) or "")
    is_err, p = await call(MCP["mcp_actions"], viewer, "create_credit_request",
                           {"account_id": account, "requested_vnd": 10_000_000, "reason": "kiểm thử", "idempotency_key": "viewer-" + uuid.uuid4().hex[:12]})
    check(is_err and err_code(p) == "forbidden", "CP4 viewer create_credit_request -> forbidden", err_code(p) or "")
    is_err, p = await call(MCP["mcp_data"], research, "read_crm", {"limit": 1})
    check(is_err and err_code(p) == "forbidden", "CP4 research read_crm -> forbidden", err_code(p) or "")
    is_err, p = await call(MCP["mcp_data"], analyst, "read_erp", {"account_id": account, "kind": "orders", "limit": 1000})
    check(not is_err and "rows" in p, "CP4 analyst read_erp limit=1000", f"{len(p.get('rows', []))} đơn")

    is_err, p = await call(MCP["mcp_data"], analyst, "query_gold", {"view": "account_facts", "account_id": account})
    gold_ok = not is_err and p.get("gold_version") is not None and p.get("rows")
    check(bool(gold_ok), "CP4 query_gold account_facts có gold_version",
          f"gold_version={p.get('gold_version')}" if isinstance(p, dict) else "")
    is_err, p = await call(MCP["mcp_data"], analyst, "get_lineage", {"limit": 2})
    check(not is_err and "events" in p, "CP4 get_lineage", f"{len(p.get('events', []))} sự kiện")
    is_err, p = await call(MCP["mcp_data"], analyst, "read_crm", {"limit": 0})
    check(is_err and err_code(p) == "invalid_argument", "CP4 tham số sai -> invalid_argument", err_code(p) or "")

    # min_role lọc trong truy vấn Qdrant
    is_err, v = await call(MCP["mcp_knowledge"], viewer, "search_documents", {"query": "rủi ro tín dụng chấm điểm", "top_k": 20})
    is_err2, a = await call(MCP["mcp_knowledge"], analyst, "search_documents", {"query": "rủi ro tín dụng chấm điểm", "top_k": 20})
    v_roles = {d["min_role"] for d in v.get("documents", [])} if not is_err else set()
    a_roles = {d["min_role"] for d in a.get("documents", [])} if not is_err2 else set()
    check(bool(v.get("documents")) and v_roles <= {"viewer"}, "CP4 viewer chỉ thấy tài liệu min_role=viewer", ",".join(sorted(v_roles)))
    check("analyst" in a_roles, "CP4 analyst thấy cả tài liệu min_role=analyst", ",".join(sorted(a_roles)))
    hidden = next((d["doc_id"] for d in a.get("documents", []) if d["min_role"] == "analyst"), None)
    if hidden:
        is_err, p = await call(MCP["mcp_knowledge"], viewer, "get_document", {"doc_id": hidden})
        check(is_err and err_code(p) == "not_found", "CP4 viewer get_document tài liệu analyst -> not_found", err_code(p) or "")
    is_err, p = await call(MCP["mcp_knowledge"], analyst, "search_documents", {"query": "Ai được phê duyệt hạn mức tín dụng?", "top_k": 3})
    top = [d["doc_id"] for d in p.get("documents", [])] if not is_err else []
    check(bool(top), "CP4 search_documents trả kết quả", ",".join(top))

    # idempotent: gọi 2 lần cùng key -> 1 dòng
    key = "verify-" + uuid.uuid4().hex[:16]
    args = {"account_id": account, "requested_vnd": 50_000_000, "reason": "kiểm thử idempotent", "idempotency_key": key}
    e1, r1 = await call(MCP["mcp_actions"], analyst, "create_credit_request", args)
    e2, r2 = await call(MCP["mcp_actions"], analyst, "create_credit_request", args)
    with psycopg.connect(host="postgres", dbname="capstone", user="agent_app", password=os.environ["PGPASSWORD"]) as conn:
        n = conn.execute("SELECT count(*) FROM erp.credit_requests WHERE idempotency_key = %s", (key,)).fetchone()[0]
    check(not e1 and r1.get("created") is True and r1["request_id"].startswith("R-"), "CP4 create_credit_request lần 1 tạo mới", r1.get("request_id", ""))
    check(not e2 and r2.get("idempotent_replay") is True and r2.get("request_id") == r1.get("request_id"),
          "CP4 lần 2 cùng key -> cùng mã, idempotent_replay", r2.get("request_id", ""))
    check(n == 1, "CP4 gọi 2 lần cùng key -> đúng 1 dòng trong ERP", f"{n} dòng")
    e3, r3 = await call(MCP["mcp_actions"], analyst, "create_credit_request", {**args, "requested_vnd": 60_000_000})
    check(e3 and err_code(r3) == "conflict", "CP4 cùng key khác số tiền -> conflict", err_code(r3) or "")

    # ---------------- CP4: /mcp qua LiteLLM, chuyển tiếp JWT ----------------
    def via(role_headers: dict) -> dict:
        h = {"Authorization": master["Authorization"]}
        for s in MCP:
            h[f"x-mcp-{s}-authorization"] = role_headers["Authorization"]
        return h

    try:
        names = {t.name for t in await call(f"{LITELLM}/mcp", via(analyst))}
        want = {t for s in EXPECTED.values() for t in s}
        short = {n.split("-", 1)[-1] for n in names}
        check(want <= short, "CP4 tools/list qua LiteLLM /mcp đủ 8 công cụ", f"{len(names)} công cụ")
        erp = next((n for n in names if n.endswith("read_erp")), "read_erp")
        crm_name = next((n for n in names if n.endswith("read_crm")), "read_crm")
        is_err, p = await call(f"{LITELLM}/mcp", via(viewer), erp, {"kind": "orders"})
        check(is_err, "CP4 viewer read_erp qua LiteLLM -> bị từ chối (JWT chuyển tiếp)", str(p)[:120])
        is_err, p = await call(f"{LITELLM}/mcp", via(analyst), crm_name, {"limit": 1})
        check(not is_err, "CP4 analyst read_crm qua LiteLLM", "")
    except Exception as e:  # noqa: BLE001
        record("FAIL", "CP4 /mcp qua LiteLLM", f"{type(e).__name__}: {str(e)[:200]}")

    return summary()


def summary() -> int:
    fails = [r for r in results if r[0] == "FAIL"]
    print(f"\nTổng: {sum(r[0] == 'PASS' for r in results)} PASS, {len(fails)} FAIL, "
          f"{sum(r[0] == 'SKIP' for r in results)} SKIP", flush=True)
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
