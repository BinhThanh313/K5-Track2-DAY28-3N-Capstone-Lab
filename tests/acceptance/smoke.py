"""Transport smoke tests. Scripted tool calls never count as LLM acceptance."""

import json
import os
import uuid
from datetime import UTC, datetime

import httpx
from client import chat, login, request, restart, resume, tool


def script(name, **args):
    return json.dumps({"tool": name, "args": args}, ensure_ascii=False)


print(
    datetime.now(UTC).isoformat(),
    "Role C smoke only, scripted LLM, MCP stub, PostgreSQL, Docker",
    flush=True,
)
request("/threads/private", status=401)
request("/metrics", status=401)
a, v = login("analyst"), login("viewer")
account = tool(v, "read_crm")["accounts"][0]["id"]
tool(v, "read_erp", 403)
tool(a, "create_credit_request", 403)
tool(v, "unlisted", 404)
assert not tool(v, "get_document", doc_id="DOC-CREDIT-03")
assert "read_erp" in chat(v, script("read_erp", account_id=account))["denied_tools"]
print("PASS authentication, RBAC and document filtering", flush=True)

reason = uuid.uuid4().hex
amount = 12000000
write = script(
    "create_credit_request", account_id=account, requested_vnd=amount, reason=reason
)


def rows():
    return [
        r
        for r in tool(a, "read_erp", account_id=account, kind="credit_requests")[
            "credit_requests"
        ]
        if r["reason"] == reason
    ]


assert chat(a, "Tóm tắt tài liệu\n" + write)["status"] == "done"
msg = f"Tạo yêu cầu nâng hạn mức {amount} VND cho {account}, lý do {reason}\n" + write
pending = chat(a, msg)
assert pending["status"] == "approval_required" and not rows(), pending
tid = pending["thread_id"]
request("/threads/" + tid, v, status=404)
resume(v, tid, True, 403)
resume(a, tid, False)
assert not rows()
assert chat(a, msg, tid)["status"] == "approval_required"
restart("day28-c-smoke")
assert request("/threads/" + tid, a)["messages"] >= 4
assert resume(a, tid, True)["status"] == "done"
assert len(rows()) == 1
assert chat(a, msg, tid)["status"] == "approval_required"
resume(a, tid, True)
assert len(rows()) == 1
resume(a, tid, True, 409)
print("PASS isolated threads, reject, restart, approve and replay", flush=True)
probe = request("/sandbox/probe", a)
run = tool(a, "run_python", code="import os; print(os.getuid(),sum(range(11)))")
assert run["stdout"].strip() == "65534 55" and run["runtime"] == probe["runtime"], run
for code in [
    "import socket;socket.create_connection(('192.0.2.1',80),2)",
    "open('/forbidden','w')",
]:
    r = tool(v, "run_python", code=code)
    assert r["exit_code"] and r["stderr"] and not r["timed_out"], r
assert tool(a, "run_python", code="import time; time.sleep(15)")["timed_out"]
print("PASS sandbox", probe["runtime"], flush=True)
url = "http://127.0.0.1:28111/"
assert httpx.get(url + ".well-known/agent-card.json").is_success
assert httpx.post(url, json={}).status_code == 401
result = tool(a, "ask_research_agent", question="Trần tín dụng")
assert "DOC-" in result["answer"] and json.loads(result["sources"]), result
print("PASS A2A card, authentication, task and sources")
assert len(rows()) == 1
metrics = httpx.get(
    "http://127.0.0.1:28101/metrics",
    headers={"Authorization": "Bearer " + os.environ["METRICS_TOKEN"]},
)
assert (
    metrics.is_success
    and "day28_agent_chats_total" in metrics.text
    and "day28_agent_chat_seconds_bucket" in metrics.text
)
assert "day28_a2a_tasks_total" in httpx.get(url + "metrics").text
print("PASS Prometheus agent and research metrics")
