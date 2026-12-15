"""Cấu hình service pipeline, đọc hoàn toàn từ biến môi trường (compose/data.yml)."""

from __future__ import annotations

import os


def env(key: str, default: str | None = None) -> str:
    value = os.environ.get(key, default)
    if value is None or value == "":
        raise RuntimeError(f"thiếu biến môi trường {key}")
    return value


PIPELINE_TOKEN = env("PIPELINE_TOKEN")

# Kafka / CDC
KAFKA_BOOTSTRAP = env("KAFKA_BOOTSTRAP", "kafka:9092")
# topic -> (bảng Silver, tiền tố id hợp lệ)
CDC_TOPICS = {
    "vin.crm.accounts": ("accounts", "C"),
    "vin.erp.orders": ("orders", "O"),
    "vin.erp.credit_requests": ("credit_requests", "R"),
}
BRONZE_MAX_SECONDS = float(env("BRONZE_MAX_SECONDS", "20"))
BRONZE_MAX_MESSAGES = int(env("BRONZE_MAX_MESSAGES", "50000"))

# MinIO / Delta
MINIO_ENDPOINT = env("MINIO_ENDPOINT", "http://minio:9000")
MINIO_ACCESS_KEY = env("MINIO_ROOT_USER", "minioadmin")
MINIO_SECRET_KEY = env("MINIO_ROOT_PASSWORD")
LAKE_BUCKET = env("LAKE_BUCKET", "lake")

# Postgres (role ingest: chỉ ghi serving.*)
SERVING_DSN = env("SERVING_DSN")

# Tài liệu chính sách (mount từ data/docs)
DOCS_PATH = env("DOCS_PATH", "/data/docs/policies.json")

# Data contract
CONTRACT_PATH = env("CONTRACT_PATH", "/app/contracts/silver.yaml")
