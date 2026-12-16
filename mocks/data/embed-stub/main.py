"""embed-stub (vai A, CHỈ để phát triển): giả lập POST /v1/embeddings của vllm-embedding/LiteLLM.

Trả vector 384 chiều XÁC ĐỊNH theo văn bản (feature hashing):
  - tách từ (chữ thường, giữ dấu tiếng Việt), lấy từ đơn + cặp từ liền nhau
  - mỗi đặc trưng băm bằng sha256 -> (chiều, dấu ±1), cộng dồn, chuẩn hóa L2
Cùng văn bản -> cùng vector; văn bản chung nhiều từ -> cosine cao. Không phải mô hình ngữ nghĩa:
chỉ đủ để thử luồng nạp Qdrant, lọc vai trò, tìm kiếm theo từ khóa. Nằm trong profile `mock`,
KHÔNG bật trong `make up`; hệ thật dùng alias `embed` qua LiteLLM của vai B.
"""

from __future__ import annotations

import hashlib
import math
import re

from fastapi import FastAPI
from pydantic import BaseModel

DIM = 384
app = FastAPI(title="embed-stub (mock)")
WORD = re.compile(r"\w+", re.UNICODE)


class EmbeddingRequest(BaseModel):
    model: str = "embed"
    input: str | list[str]


def embed(text: str) -> list[float]:
    words = WORD.findall(text.lower())
    feats = words + [f"{a} {b}" for a, b in zip(words, words[1:])]
    vec = [0.0] * DIM
    for f in feats:
        h = hashlib.sha256(f.encode("utf-8")).digest()
        idx = int.from_bytes(h[:4], "big") % DIM
        vec[idx] += 1.0 if h[4] & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/embeddings")
def embeddings(req: EmbeddingRequest) -> dict:
    texts = [req.input] if isinstance(req.input, str) else req.input
    return {
        "object": "list",
        "model": req.model,
        "data": [{"object": "embedding", "index": i, "embedding": embed(t)} for i, t in enumerate(texts)],
        "usage": {"prompt_tokens": sum(len(t.split()) for t in texts), "total_tokens": sum(len(t.split()) for t in texts)},
    }
