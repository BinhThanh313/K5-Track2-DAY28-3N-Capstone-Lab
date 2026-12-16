"""Client nhỏ cho Qdrant REST và API embeddings kiểu OpenAI (theo contracts/qdrant.md)."""

from __future__ import annotations

import uuid
from typing import Any

import httpx

from . import config

KEYWORD_FIELDS = ["doc_id", "category", "min_role"]


class EmbeddingError(RuntimeError):
    pass


def point_id(doc_id: str) -> str:
    """Cùng doc_id luôn ra cùng id -> nạp lại là ghi đè, không trùng."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "vin-day28:" + doc_id))


def _client() -> httpx.Client:
    return httpx.Client(base_url=config.QDRANT_URL, headers={"api-key": config.QDRANT_API_KEY}, timeout=30)


def _ok(resp: httpx.Response) -> Any:
    if resp.status_code >= 400:
        raise RuntimeError(f"Qdrant {resp.request.method} {resp.request.url.path}: HTTP {resp.status_code} {resp.text[:200]}")
    return resp.json().get("result")


def ensure_collection() -> None:
    col = config.QDRANT_COLLECTION
    with _client() as c:
        r = c.get(f"/collections/{col}")
        if r.status_code == 404:
            _ok(c.put(f"/collections/{col}", json={"vectors": {"size": config.EMBED_DIM, "distance": "Cosine"}}))
        else:
            size = _ok(r)["config"]["params"]["vectors"]["size"]
            if size != config.EMBED_DIM:
                raise RuntimeError(f"collection {col} có {size} chiều, hợp đồng là {config.EMBED_DIM}")
        for field in KEYWORD_FIELDS:   # idempotent: tạo lại index đã có không lỗi
            _ok(c.put(f"/collections/{col}/index?wait=true",
                      json={"field_name": field, "field_schema": "keyword"}))


def existing_points() -> dict[str, dict[str, Any]]:
    """doc_id -> {id, revision, embedder} của mọi point đang có (scroll theo trang)."""
    out: dict[str, dict[str, Any]] = {}
    offset = None
    with _client() as c:
        while True:
            body: dict[str, Any] = {"limit": 256, "with_payload": ["doc_id", "revision", "embedder"], "with_vector": False}
            if offset is not None:
                body["offset"] = offset
            res = _ok(c.post(f"/collections/{config.QDRANT_COLLECTION}/points/scroll", json=body))
            for p in res["points"]:
                payload = p.get("payload") or {}
                out[payload.get("doc_id", "")] = {"id": p["id"], "revision": payload.get("revision"),
                                                  "embedder": payload.get("embedder")}
            offset = res.get("next_page_offset")
            if offset is None:
                return out


def upsert(points: list[dict[str, Any]]) -> None:
    with _client() as c:
        for i in range(0, len(points), 64):
            _ok(c.put(f"/collections/{config.QDRANT_COLLECTION}/points?wait=true", json={"points": points[i:i + 64]}))


def delete(ids: list[str]) -> None:
    if ids:
        with _client() as c:
            _ok(c.post(f"/collections/{config.QDRANT_COLLECTION}/points/delete?wait=true", json={"points": ids}))


def count() -> int:
    with _client() as c:
        return _ok(c.post(f"/collections/{config.QDRANT_COLLECTION}/points/count", json={"exact": True}))["count"]


def embed(texts: list[str]) -> list[list[float]]:
    """Embed theo lô EMBED_BATCH qua API kiểu OpenAI. Sai số chiều -> lỗi (không ghi một phần)."""
    headers = {"Authorization": f"Bearer {config.EMBED_API_KEY}"} if config.EMBED_API_KEY else {}
    vectors: list[list[float]] = []
    with httpx.Client(timeout=120, headers=headers) as c:
        for i in range(0, len(texts), config.EMBED_BATCH):
            batch = texts[i:i + config.EMBED_BATCH]
            r = c.post(config.EMBED_URL, json={"model": config.EMBED_MODEL, "input": batch})
            if r.status_code != 200:
                raise EmbeddingError(f"embeddings HTTP {r.status_code}: {r.text[:200]}")
            data = sorted(r.json()["data"], key=lambda d: d["index"])
            if len(data) != len(batch):
                raise EmbeddingError(f"embeddings trả {len(data)} vector cho {len(batch)} văn bản")
            for d in data:
                if len(d["embedding"]) != config.EMBED_DIM:
                    raise EmbeddingError(f"vector {len(d['embedding'])} chiều, hợp đồng là {config.EMBED_DIM}")
                vectors.append(d["embedding"])
    return vectors
