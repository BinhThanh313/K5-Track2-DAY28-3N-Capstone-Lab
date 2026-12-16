"""Pool Postgres async dùng chung (vai trò agent_app: đọc CRM/ERP/serving, chỉ INSERT erp.credit_requests)."""

from __future__ import annotations

import os
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from .errors import upstream

_pool: AsyncConnectionPool | None = None


def dsn() -> str:
    return (
        f"host={os.environ.get('PGHOST', 'postgres')} port={os.environ.get('PGPORT', '5432')} "
        f"dbname={os.environ.get('PGDATABASE', 'capstone')} user={os.environ.get('PGUSER', 'agent_app')} "
        f"password={os.environ['PGPASSWORD']} application_name={os.environ.get('SERVICE_NAME', 'mcp')}"
    )


async def pool() -> AsyncConnectionPool:
    global _pool
    if _pool is None:
        _pool = AsyncConnectionPool(dsn(), min_size=1, max_size=4, open=False, kwargs={"row_factory": dict_row})
        await _pool.open(wait=False)
    return _pool


async def fetch(sql: str, params: dict[str, Any] | tuple = ()) -> list[dict[str, Any]]:
    try:
        p = await pool()
        async with p.connection() as conn:
            cur = await conn.execute(sql, params)
            return await cur.fetchall()
    except Exception as e:  # noqa: BLE001
        raise upstream(f"Postgres lỗi: {type(e).__name__}") from e
