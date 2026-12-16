from __future__ import annotations

import os
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

import httpx

from .errors import invalid, not_found, upstream


def jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def check_limit(limit: int | None, default: int, maximum: int) -> int:
    if limit is None:
        return default
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= maximum:
        raise invalid(f"limit phải là số nguyên 1..{maximum}")
    return limit


def check_choice(name: str, value: str | None, choices: tuple[str, ...], required: bool = False) -> str | None:
    if value is None or value == "":
        if required:
            raise invalid(f"{name} là bắt buộc, một trong {', '.join(choices)}")
        return None
    if value not in choices:
        raise invalid(f"{name} phải là một trong {', '.join(choices)}")
    return value


def check_str(name: str, value: str | None, min_len: int = 1, max_len: int = 200, required: bool = False) -> str | None:
    if value is None or (isinstance(value, str) and value.strip() == "" and not required):
        if required:
            raise invalid(f"{name} là bắt buộc")
        return None
    if not isinstance(value, str) or not min_len <= len(value.strip()) <= max_len:
        raise invalid(f"{name} phải là chuỗi {min_len}..{max_len} ký tự")
    return value.strip()


class HttpUpstream:
    """Client HTTP nội bộ có bearer, ánh xạ lỗi về mã trong hợp đồng."""

    def __init__(self, base_url: str, token: str | None = None, timeout: float = 15.0, header: str = "Authorization"):
        headers = {}
        if token:
            headers[header] = f"Bearer {token}" if header == "Authorization" else token
        self.name = base_url
        self.client = httpx.AsyncClient(base_url=base_url.rstrip("/"), headers=headers, timeout=timeout)

    async def request(self, method: str, path: str, *, not_found_msg: str | None = None, **kw) -> Any:
        try:
            resp = await self.client.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise upstream(f"không gọi được {self.name}: {type(e).__name__}") from e
        if resp.status_code == 404 and not_found_msg:
            raise not_found(not_found_msg)
        if resp.status_code >= 400:
            raise upstream(f"{self.name}{path} trả HTTP {resp.status_code}")
        return resp.json()


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"thiếu biến môi trường {name}")
    return value
