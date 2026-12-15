"""Role C adapters until the team publishes libs/authz and MCP contracts."""

import os
import secrets
import time
from contextlib import asynccontextmanager

import httpx
import jwt
from fastapi import HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

DATA = ("describe_dataset", "read_crm", "read_erp", "query_gold", "get_lineage")
DOCS = ("search_documents", "get_document")
WRITE = "create_credit_request"
TOOLS = (*DATA, *DOCS, WRITE, "run_python", "ask_research_agent")
ROLES = {
    "admin": set(TOOLS),
    "analyst": set(TOOLS),
    "viewer": {
        "describe_dataset",
        "read_crm",
        "query_gold",
        "get_lineage",
        *DOCS,
        "run_python",
    },
    "research": {"describe_dataset", *DOCS},
}


def env(key):
    value = os.environ.get(key)
    if not value:
        raise RuntimeError(f"Missing {key}")
    return value


def bearer(value):
    scheme, _, token = (value or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401)
    return token


def require_service(value, key):
    if not secrets.compare_digest(bearer(value).encode(), env(key).encode()):
        raise HTTPException(401)


def issue(sub, role, ttl=3600):
    now = int(time.time())
    return jwt.encode(
        {"iss": "vin-day28", "sub": sub, "role": role, "iat": now, "exp": now + ttl},
        env("JWT_SECRET"),
        algorithm="HS256",
    )


def verify(token):
    try:
        claims = jwt.decode(
            token,
            env("JWT_SECRET"),
            algorithms=["HS256"],
            issuer="vin-day28",
            options={"require": ["sub", "exp", "iat", "role"]},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401) from None
    if not isinstance(claims["role"], str) or claims["role"] not in ROLES:
        raise HTTPException(403)
    if not isinstance(claims["sub"], str) or not claims["sub"] or ":" in claims["sub"]:
        raise HTTPException(401)
    return claims


def metrics():
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})


@asynccontextmanager
async def session(token):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    url = os.getenv("MCP_URL", "http://litellm:4000/mcp")
    auth = f"Bearer {token}"
    headers = {"Authorization": auth}
    if os.getenv("AGENT_MOCK") != "1":
        headers = {
            "Authorization": "Bearer " + env("LITELLM_KEY"),
            **{
                f"x-mcp-{server}-authorization": auth
                for server in os.getenv(
                    "MCP_SERVERS", "mcp_data,mcp_knowledge,mcp_actions"
                ).split(",")
            },
        }
    async with (
        streamablehttp_client(url, headers=headers, timeout=30) as (
            read,
            write,
            _,
        ),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        yield client


def short(name):
    return next(
        (
            t
            for t in (*DATA, *DOCS, WRITE)
            if name == t or name.endswith(("-" + t, "_" + t))
        ),
        None,
    )


async def catalog(token):
    async with session(token) as client:
        return {
            short(t.name): t for t in (await client.list_tools()).tools if short(t.name)
        }


async def invoke(token, name, args):
    async with session(token) as client:
        result = await client.call_tool(name, args)
    if result.isError:
        raise ValueError("MCP từ chối yêu cầu hoặc tham số không hợp lệ")
    if result.structuredContent is not None:
        return result.structuredContent
    import json

    return json.loads(result.content[0].text)


async def complete(messages):
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            os.getenv("LLM_URL", "http://litellm:4000/v1") + "/chat/completions",
            headers={"Authorization": "Bearer " + env("LITELLM_KEY")},
            json={"model": "llm", "messages": messages, "temperature": 0},
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
