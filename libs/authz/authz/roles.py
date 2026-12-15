"""Ma trận quyền: nguồn sự thật duy nhất, khớp bảng trong docs/API-SPEC.md và contracts/mcp-tools.md."""

from __future__ import annotations

from .errors import Forbidden, UnknownTool

ROLES: frozenset[str] = frozenset({"viewer", "analyst", "admin", "research"})

_ALL = frozenset({"viewer", "analyst", "admin"})
_PRIV = frozenset({"analyst", "admin"})

TOOL_ROLES: dict[str, frozenset[str]] = {
    # mcp-data
    "describe_dataset": _ALL | {"research"},
    "read_crm": _ALL,
    "read_erp": _PRIV,
    "query_gold": _ALL,
    "get_lineage": _ALL,
    # mcp-knowledge
    "search_documents": _ALL | {"research"},
    "get_document": _ALL | {"research"},
    # mcp-actions
    "create_credit_request": _PRIV,
    # công cụ của agent-api (không phải MCP)
    "run_python": _ALL,
    "ask_research_agent": _PRIV,
}

# Lọc tài liệu theo min_role: người gọi thấy tài liệu có min_role <= hạng của mình.
# research (research-agent) thấy viewer + analyst, theo contracts/qdrant.md
# (chỉ analyst/admin mới gọi được ask_research_agent).
DOC_ROLE_RANK: dict[str, int] = {"viewer": 0, "analyst": 1, "admin": 2}
_CALLER_RANK: dict[str, int] = {**DOC_ROLE_RANK, "research": 1}


def can_use_tool(role: str, tool: str) -> bool:
    if tool not in TOOL_ROLES:
        raise UnknownTool(f"công cụ không tồn tại: {tool!r}")
    return role in TOOL_ROLES[tool]


def require_tool(role: str, tool: str) -> None:
    """UnknownTool (404) nếu tool lạ, Forbidden (403) nếu vai trò không được phép."""
    if not can_use_tool(role, tool):
        raise Forbidden(f"vai trò {role!r} không được dùng {tool!r}")


def allowed_tools(role: str) -> list[str]:
    return sorted(t for t, roles in TOOL_ROLES.items() if role in roles)


def visible_min_roles(role: str) -> list[str]:
    """Các giá trị min_role người gọi được thấy -> đưa vào filter `match any` của truy vấn Qdrant."""
    if role not in _CALLER_RANK:
        raise Forbidden(f"vai trò không được biết: {role!r}")
    rank = _CALLER_RANK[role]
    return [r for r, v in DOC_ROLE_RANK.items() if v <= rank]
