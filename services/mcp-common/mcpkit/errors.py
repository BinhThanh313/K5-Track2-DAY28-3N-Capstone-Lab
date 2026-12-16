from __future__ import annotations

from contextvars import ContextVar

from authz import Claims

# Claims của request đang xử lý; secure_tool đặt trước khi gọi thân tool.
current_claims: ContextVar[Claims] = ContextVar("current_claims")


class ToolFailure(Exception):
    """Lỗi có mã theo contracts/mcp-tools.md: unauthorized, forbidden, unknown_tool,
    invalid_argument, not_found, conflict, upstream_error."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message}}


def invalid(message: str) -> ToolFailure:
    return ToolFailure("invalid_argument", message)


def not_found(message: str) -> ToolFailure:
    return ToolFailure("not_found", message)


def upstream(message: str) -> ToolFailure:
    return ToolFailure("upstream_error", message)
