from __future__ import annotations

import functools
import inspect
import json
import logging
import os
import time
from typing import Any, Awaitable, Callable

from authz import AuthError, Forbidden, require_tool, verify
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from .errors import ToolFailure, current_claims

log = logging.getLogger("mcpkit")

TOOL_CALLS = Counter("day28_mcp_tool_calls_total", "Lời gọi tool MCP", ["server", "tool", "outcome"])
TOOL_DENIED = Counter("day28_mcp_tool_denied_total", "Lời gọi tool bị từ chối quyền", ["server", "tool", "role"])
TOOL_SECONDS = Histogram("day28_mcp_tool_seconds", "Thời gian chạy tool MCP", ["server", "tool"])


def _json_text(payload: Any) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps(payload, ensure_ascii=False, default=str))]


def _error_result(err: ToolFailure) -> CallToolResult:
    return CallToolResult(content=_json_text(err.as_dict()), isError=True)


def _claims_from_ctx(ctx: Context | None):
    request = getattr(getattr(ctx, "request_context", None), "request", None) if ctx else None
    state = getattr(request, "state", None)
    claims = getattr(state, "claims", None)
    if claims is not None:
        return claims
    header = request.headers.get("authorization") if request is not None else None
    return verify(header)


def secure_tool(mcp: FastMCP, server: str):
    """Đăng ký tool: kiểm quyền theo ma trận authz, đo metric, chuẩn hóa kết quả/lỗi.

    Thân tool là hàm async có tham số `ctx: Context`, trả dict; ném ToolFailure khi lỗi.
    Vai trò lấy từ JWT của request (current_claims), KHÔNG từ tham số tool.
    Docstring của hàm là hợp đồng với mô hình.
    """

    def deco(fn: Callable[..., Awaitable[dict]]):
        name = fn.__name__

        @functools.wraps(fn)
        async def wrapper(*args, **kwargs) -> CallToolResult:
            start = time.perf_counter()
            outcome = "error"
            claims = None
            try:
                try:
                    claims = _claims_from_ctx(kwargs.get("ctx"))
                    require_tool(claims.role, name)
                except Forbidden as e:
                    TOOL_DENIED.labels(server, name, claims.role if claims else "unknown").inc()
                    raise ToolFailure("forbidden", str(e)) from e
                except AuthError as e:
                    raise ToolFailure(e.code, str(e)) from e
                token = current_claims.set(claims)
                try:
                    result = await fn(*args, **kwargs)
                finally:
                    current_claims.reset(token)
                outcome = "ok"
                return CallToolResult(content=_json_text(result), structuredContent=result)
            except ToolFailure as e:
                # nhãn outcome theo contracts/metrics.md: ok | denied | invalid | error
                if e.code in ("forbidden", "unauthorized"):
                    outcome = "denied"
                elif e.code in ("invalid_argument", "not_found", "conflict", "unknown_tool"):
                    outcome = "invalid"
                log.info("tool %s lỗi %s: %s", name, e.code, e.message)
                return _error_result(e)
            except Exception as e:  # lỗi không lường trước: không lộ chi tiết nội bộ
                log.exception("tool %s lỗi không mong đợi", name)
                return _error_result(ToolFailure("upstream_error", f"{type(e).__name__}"))
            finally:
                TOOL_CALLS.labels(server, name, outcome).inc()
                TOOL_SECONDS.labels(server, name).observe(time.perf_counter() - start)

        sig = inspect.signature(fn)
        wrapper.__signature__ = sig.replace(return_annotation=CallToolResult)  # type: ignore[attr-defined]
        mcp.tool(name=name, description=inspect.getdoc(fn))(wrapper)
        return fn

    return deco


class JWTMiddleware:
    """Chặn ở tầng HTTP: /mcp cần JWT hợp lệ (401), vai trò lạ (403). Claims gắn vào request.state."""

    def __init__(self, app: ASGIApp, protected_prefix: str = "/mcp"):
        self.app = app
        self.prefix = protected_prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(self.prefix):
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        try:
            claims = verify(request.headers.get("authorization"))
        except AuthError as e:
            resp = JSONResponse(
                {"error": {"code": e.code, "message": str(e)}},
                status_code=e.status,
                headers={"WWW-Authenticate": "Bearer"} if e.status == 401 else None,
            )
            await resp(scope, receive, send)
            return
        scope.setdefault("state", {})["claims"] = claims
        await self.app(scope, receive, send)


def build_app(mcp: FastMCP):
    """Starlette app: /mcp (streamable HTTP, stateless, JSON), /health, /metrics."""

    async def health(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "server": mcp.name})

    async def metrics(_: Request) -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    app = mcp.streamable_http_app()
    app.router.routes.extend([Route("/health", health), Route("/metrics", metrics)])
    app.add_middleware(JWTMiddleware)
    return app


def new_server(name: str, instructions: str) -> FastMCP:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
    return FastMCP(
        name=name,
        instructions=instructions,
        stateless_http=True,
        json_response=True,
        host="0.0.0.0",
        # chỉ nghe trong mạng nội bộ compose; tên host là mcp-*, litellm gọi tới
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
