from __future__ import annotations

import os
import time
from dataclasses import dataclass

import jwt as pyjwt

from .errors import Forbidden, Unauthorized
from .roles import ROLES

ISSUER = "vin-day28"
ALGORITHM = "HS256"  # cố định: không nhận "none" hay thuật toán do token tự khai
DEFAULT_TTL = int(os.environ.get("JWT_TTL_SECONDS", "3600"))


@dataclass(frozen=True)
class Claims:
    sub: str
    role: str
    iat: int
    exp: int

    def as_dict(self) -> dict:
        return {"iss": ISSUER, "sub": self.sub, "role": self.role, "iat": self.iat, "exp": self.exp}


def _secret(secret: str | None) -> str:
    value = secret or os.environ.get("JWT_SECRET", "")
    if len(value) < 16:
        raise RuntimeError("JWT_SECRET chưa đặt hoặc quá ngắn (>= 16 ký tự)")
    return value


def issue(sub: str, role: str, ttl: int | None = None, *, secret: str | None = None) -> str:
    """Ký token HS256 {iss, sub, role, iat, exp}. Vai trò phải thuộc ROLES."""
    if role not in ROLES:
        raise ValueError(f"vai trò không hợp lệ: {role!r}")
    if not sub:
        raise ValueError("sub rỗng")
    now = int(time.time())
    payload = {"iss": ISSUER, "sub": sub, "role": role, "iat": now, "exp": now + (ttl or DEFAULT_TTL)}
    return pyjwt.encode(payload, _secret(secret), algorithm=ALGORITHM)


def _strip_bearer(token: str | None) -> str:
    if not token:
        raise Unauthorized("thiếu token")
    token = token.strip()
    if token[:7].lower() == "bearer ":
        token = token[7:].strip()
    if not token:
        raise Unauthorized("thiếu token")
    return token


def verify(token: str | None, *, secret: str | None = None, leeway: int = 5) -> Claims:
    """Giải mã và kiểm token. Nhận chuỗi JWT hoặc nguyên header Authorization.

    Unauthorized: thiếu/sai chữ ký/sai thuật toán/sai issuer/hết hạn/thiếu exp, sub, role.
    Forbidden:    vai trò không thuộc tập biết trước.
    """
    raw = _strip_bearer(token)
    try:
        payload = pyjwt.decode(
            raw,
            _secret(secret),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            leeway=leeway,
            options={"require": ["exp", "iat", "iss", "sub", "role"]},
        )
    except pyjwt.ExpiredSignatureError as e:
        raise Unauthorized("token hết hạn") from e
    except pyjwt.InvalidTokenError as e:
        raise Unauthorized(f"token không hợp lệ: {e}") from e

    role, sub = payload.get("role"), payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise Unauthorized("sub không hợp lệ")
    if role not in ROLES:
        raise Forbidden(f"vai trò không được biết: {role!r}")
    return Claims(sub=sub, role=role, iat=int(payload["iat"]), exp=int(payload["exp"]))
