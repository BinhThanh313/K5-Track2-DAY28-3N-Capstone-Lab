"""Tạo/cập nhật virtual key LiteLLM cho từng service, có ngân sách (chạy trong container litellm-init).

Idempotent: key đã có thì chỉ cập nhật ngân sách/model; giá trị key lấy từ .env (init-env.sh sinh sẵn),
nên service dùng được key ngay mà không phải đọc lại từ LiteLLM. Không in giá trị key ra log.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("LITELLM_URL", "http://litellm:4000").rstrip("/")
MASTER = os.environ["LITELLM_MASTER_KEY"]

# (biến môi trường, alias, ngân sách USD, model được dùng, MCP server được dùng qua /mcp)
# LiteLLM từ chối /mcp (403 "The key has no MCP servers granted") với virtual key chưa được cấp server,
# nên cấp theo quyền tối thiểu: agent-api cần cả 3, research-agent chỉ đọc tài liệu.
KEYS = [
    ("AGENT_LITELLM_KEY", "agent-api", 1.0, ["llm", "embed"], ["mcp_data", "mcp_knowledge", "mcp_actions"]),
    ("RESEARCH_LITELLM_KEY", "research-agent", 0.5, ["llm", "embed"], ["mcp_knowledge"]),
    ("PIPELINE_LITELLM_KEY", "pipeline", 0.1, ["embed"], []),
    ("MCP_LITELLM_KEY", "mcp-knowledge", 0.1, ["embed"], []),
]


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(
        BASE + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {MASTER}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def main() -> int:
    for _ in range(30):  # LiteLLM healthy nhưng DB có thể chưa sẵn sàng ngay
        status, _ = call("GET", "/key/list?page_size=1")
        if status == 200:
            break
        time.sleep(2)
    failed = 0
    for env, alias, budget, models, mcp_servers in KEYS:
        key = os.environ.get(env, "")
        if not key.startswith("sk-"):
            print(f"[litellm-init] {env}: thiếu hoặc không bắt đầu bằng sk- -> bỏ qua", file=sys.stderr)
            failed += 1
            continue
        body = {"key": key, "key_alias": alias, "max_budget": budget, "models": models,
                "object_permission": {"mcp_servers": mcp_servers},
                "metadata": {"service": alias, "managed_by": "litellm-init"}}
        status, _ = call("GET", f"/key/info?key={key}")
        if status == 200:
            status, resp = call("POST", "/key/update", body)
            action = "cập nhật"
        else:
            status, resp = call("POST", "/key/generate", body)
            action = "tạo"
        if status == 200:
            print(f"[litellm-init] {action} key {alias}: max_budget={budget} USD, models={models}, mcp={mcp_servers}")
        else:
            print(f"[litellm-init] LỖI {action} key {alias}: HTTP {status} {str(resp)[:200]}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
