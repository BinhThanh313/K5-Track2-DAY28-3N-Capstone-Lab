"""load-docs-small (profile mock): nạp contracts/fixtures/docs_small.json vào Qdrant `docs` qua LiteLLM alias `embed`.

Chỉ để B/C thử mcp-knowledge trước khi có bước `docs_embed` thật của A. Theo đúng contracts/qdrant.md:
1 point mỗi tài liệu, id = uuid5(NAMESPACE_URL, "vin-day28:" + doc_id), embed `title + "\\n\\n" + content`.
Chạy lại an toàn (ghi đè cùng id).
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone

import httpx

DOCS = os.environ.get("DOCS_FILE", "/contracts/fixtures/docs_small.json")
COLL = os.environ.get("QDRANT_COLLECTION", "docs")
DIM = int(os.environ.get("EMBED_DIM", "384"))

llm = httpx.Client(base_url=os.environ.get("LITELLM_URL", "http://litellm:4000"),
                   headers={"Authorization": f"Bearer {os.environ['MCP_LITELLM_KEY']}"}, timeout=180)
qd = httpx.Client(base_url=os.environ.get("QDRANT_URL", "http://qdrant:6333"),
                  headers={"api-key": os.environ["QDRANT_API_KEY"]}, timeout=30)


def ok(resp: httpx.Response) -> dict:
    if resp.status_code >= 400:
        sys.exit(f"{resp.request.method} {resp.request.url.path} -> {resp.status_code}: {resp.text[:300]}")
    return resp.json()


def main() -> None:
    docs = json.load(open(DOCS, encoding="utf-8"))
    if qd.get(f"/collections/{COLL}").status_code == 404:
        ok(qd.put(f"/collections/{COLL}", json={"vectors": {"size": DIM, "distance": "Cosine"}}))
        for field in ("doc_id", "category", "min_role"):
            ok(qd.put(f"/collections/{COLL}/index", params={"wait": "true"},
                      json={"field_name": field, "field_schema": "keyword"}))
    texts = [f"{d['title']}\n\n{d['content']}" for d in docs]
    emb = ok(llm.post("/v1/embeddings", json={"model": "embed", "input": texts}))
    vectors = [e["embedding"] for e in sorted(emb["data"], key=lambda e: e["index"])]
    if any(len(v) != DIM for v in vectors):
        sys.exit(f"sai số chiều embedding: {[len(v) for v in vectors]}")
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    points = [
        {
            "id": str(uuid.uuid5(uuid.NAMESPACE_URL, "vin-day28:" + d["id"])),
            "vector": v,
            "payload": {
                "doc_id": d["id"], "title": d["title"], "category": d["category"], "min_role": d["min_role"],
                "content": d["content"],
                "revision": hashlib.sha256((d["title"] + d["content"]).encode()).hexdigest(),
                "indexed_at": now,
            },
        }
        for d, v in zip(docs, vectors)
    ]
    ok(qd.put(f"/collections/{COLL}/points", params={"wait": "true"}, json={"points": points}))
    print(f"đã nạp {len(points)} tài liệu vào {COLL} ({DIM} chiều)")


if __name__ == "__main__":
    main()
