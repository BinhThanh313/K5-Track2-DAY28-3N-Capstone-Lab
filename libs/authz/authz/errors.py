class AuthError(Exception):
    """Lỗi xác thực/phân quyền. `status` là mã HTTP nên trả về, `code` là mã lỗi trong contracts/mcp-tools.md."""

    status = 401
    code = "unauthorized"


class Unauthorized(AuthError):
    """Thiếu token, token sai chữ ký/thuật toán/issuer, hết hạn, thiếu claim bắt buộc."""


class Forbidden(AuthError):
    """Token hợp lệ nhưng vai trò không được phép (hoặc vai trò lạ)."""

    status = 403
    code = "forbidden"


class UnknownTool(AuthError):
    """Tên công cụ không có trong ma trận quyền."""

    status = 404
    code = "unknown_tool"
