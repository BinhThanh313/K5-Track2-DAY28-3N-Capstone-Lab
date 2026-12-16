"""Khung chung cho 3 MCP server (mcp-data, mcp-knowledge, mcp-actions).

- Xác thực JWT ở tầng HTTP (401) và ở từng tool (ma trận quyền, 403) bằng libs/authz.
- Kết quả/lỗi đúng contracts/mcp-tools.md: structuredContent hoặc isError + {"error": {code, message}}.
- /health, /metrics (day28_mcp_tool_*), streamable HTTP tại /mcp.
"""

from .app import build_app, new_server, secure_tool
from .errors import ToolFailure, current_claims, invalid, not_found, upstream

__all__ = [
    "ToolFailure",
    "build_app",
    "current_claims",
    "invalid",
    "new_server",
    "not_found",
    "secure_tool",
    "upstream",
]
