"""Truy cập lakehouse trên MinIO: bảng Delta (deltalake) và file JSON (pyarrow S3).

Mọi trạng thái của pipeline nằm ở đây (không giữ trạng thái trong container),
nên restart service không làm mất "đã đọc tới đâu" hay "đã công bố version nào".
"""

from __future__ import annotations

import hashlib
import json
from typing import Any
from urllib.parse import urlparse

import pyarrow as pa
from deltalake import DeltaTable, write_deltalake
from deltalake.exceptions import TableNotFoundError
from pyarrow import fs

from . import config

_endpoint = urlparse(config.MINIO_ENDPOINT)

STORAGE_OPTIONS = {
    "AWS_ENDPOINT_URL": config.MINIO_ENDPOINT,
    "AWS_ACCESS_KEY_ID": config.MINIO_ACCESS_KEY,
    "AWS_SECRET_ACCESS_KEY": config.MINIO_SECRET_KEY,
    "AWS_REGION": "us-east-1",
    "AWS_ALLOW_HTTP": "true" if _endpoint.scheme == "http" else "false",
    # Chỉ một tiến trình ghi (service pipeline, có khóa trong tiến trình) -> không cần DynamoDB lock
    "AWS_S3_ALLOW_UNSAFE_RENAME": "true",
}

S3 = fs.S3FileSystem(
    access_key=config.MINIO_ACCESS_KEY,
    secret_key=config.MINIO_SECRET_KEY,
    endpoint_override=_endpoint.netloc,
    scheme=_endpoint.scheme,
    region="us-east-1",
)


def uri(name: str) -> str:
    """'silver/accounts' -> 's3://lake/silver/accounts'"""
    return f"s3://{config.LAKE_BUCKET}/{name}"


# ---------------------------------------------------------------------------
# Delta
# ---------------------------------------------------------------------------
def table(name: str, version: int | None = None) -> DeltaTable | None:
    try:
        return DeltaTable(uri(name), storage_options=STORAGE_OPTIONS, version=version)
    except TableNotFoundError:
        return None


def read(name: str, version: int | None = None, columns: list[str] | None = None) -> pa.Table | None:
    dt = table(name, version)
    if dt is None:
        return None
    return dt.to_pyarrow_table(columns=columns)


def version(name: str) -> int | None:
    dt = table(name)
    return None if dt is None else dt.version()


def append(name: str, data: pa.Table) -> int:
    write_deltalake(uri(name), data, mode="append", storage_options=STORAGE_OPTIONS)
    return version(name)  # type: ignore[return-value]


def content_hash(data: pa.Table, sort_by: str) -> str:
    """Hash nội dung không phụ thuộc thứ tự dòng: dùng để biết bảng có thật sự đổi không."""
    rows = data.sort_by(sort_by).to_pylist() if data.num_rows else []
    blob = json.dumps({"schema": data.schema.names, "rows": rows}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def overwrite_if_changed(name: str, data: pa.Table, sort_by: str) -> tuple[bool, int]:
    """Ghi đè bảng Delta chỉ khi nội dung khác bản mới nhất. Trả (đã_đổi, version hiện tại).

    Nhờ vậy chạy lại một bước với cùng đầu vào không tạo version mới (Gold không đổi khi replay).
    """
    current = read(name)
    if current is not None and content_hash(current, sort_by) == content_hash(data, sort_by):
        return False, version(name)  # type: ignore[return-value]
    write_deltalake(uri(name), data, mode="overwrite", schema_mode="overwrite",
                    storage_options=STORAGE_OPTIONS)
    return True, version(name)  # type: ignore[return-value]


def describe(name: str) -> dict[str, Any] | None:
    """version, số dòng, thời điểm commit gần nhất (cho GET /tables)."""
    dt = table(name)
    if dt is None:
        return None
    hist = list(dt.history(1))  # deltalake 1.x trả generator
    ts_ms = hist[0].get("timestamp") if hist else None
    return {
        "name": name,
        "layer": name.split("/")[0],
        "version": dt.version(),
        "rows": dt.to_pyarrow_table(columns=[dt.schema().fields[0].name]).num_rows,
        "updated_at": iso_ms(ts_ms) if ts_ms else None,
    }


# ---------------------------------------------------------------------------
# JSON (manifest, báo cáo contract, quarantine, lineage)
# ---------------------------------------------------------------------------
def _path(key: str) -> str:
    return f"{config.LAKE_BUCKET}/{key}"


def put_json(key: str, obj: Any) -> str:
    data = json.dumps(obj, ensure_ascii=False, indent=2, default=str).encode("utf-8")
    with S3.open_output_stream(_path(key)) as out:
        out.write(data)
    return f"s3://{config.LAKE_BUCKET}/{key}"


def get_json(key: str) -> Any | None:
    try:
        with S3.open_input_stream(_path(key)) as src:
            return json.loads(src.read())
    except (FileNotFoundError, OSError):
        return None


def list_keys(prefix: str) -> list[str]:
    """Liệt kê key dưới prefix (đệ quy), trả về key tương đối trong bucket."""
    try:
        infos = S3.get_file_info(fs.FileSelector(_path(prefix), recursive=True, allow_not_found=True))
    except (FileNotFoundError, OSError):
        return []
    head = config.LAKE_BUCKET + "/"
    return [i.path[len(head):] for i in infos if i.type == fs.FileType.File]


def iso_ms(ms: int | float) -> str:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
