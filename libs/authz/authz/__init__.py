"""HỢP ĐỒNG NGÀY 0 · thư viện dùng chung B + C: JWT HS256 và ma trận quyền công cụ.

Nguồn: docs/API-SPEC.md, pseudocode/03-auth-mcp.md, contracts/mcp-tools.md.
Mọi service (agent-api, từng MCP server, research-agent) tự verify token, không tin nhau.

    from authz import issue, verify, require_tool, Forbidden, Unauthorized

    token = issue("analyst", "analyst")
    claims = verify(request.headers["authorization"])   # nhận cả "Bearer <jwt>" lẫn "<jwt>"
    require_tool(claims.role, "read_erp")                # Forbidden nếu không có quyền
"""

from .errors import AuthError, Forbidden, Unauthorized, UnknownTool
from .tokens import ISSUER, Claims, issue, verify
from .roles import (
    DOC_ROLE_RANK,
    ROLES,
    TOOL_ROLES,
    allowed_tools,
    can_use_tool,
    require_tool,
    visible_min_roles,
)

__all__ = [
    "AuthError",
    "Claims",
    "DOC_ROLE_RANK",
    "Forbidden",
    "ISSUER",
    "ROLES",
    "TOOL_ROLES",
    "Unauthorized",
    "UnknownTool",
    "allowed_tools",
    "can_use_tool",
    "issue",
    "require_tool",
    "verify",
    "visible_min_roles",
]
