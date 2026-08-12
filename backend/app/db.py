"""Async Postgres connection pool.

Every pooled connection is configured with the pgvector type adapter and has
Apache AGE loaded with `ag_catalog` on the search path, so both semantic-vector
queries and openCypher graph queries work on any connection from the pool.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

import psycopg
from pgvector.psycopg import register_vector_async
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from .config import settings

_pool: AsyncConnectionPool | None = None


async def _configure(conn: psycopg.AsyncConnection) -> None:
    await register_vector_async(conn)
    async with conn.cursor() as cur:
        await cur.execute("LOAD 'age';")
        await cur.execute('SET search_path = ag_catalog, "$user", public;')
    await conn.commit()


async def get_pool() -> AsyncConnectionPool:
    global _pool
    if _pool is None:
        _pool = AsyncConnectionPool(
            settings.database_url,
            min_size=1,
            max_size=10,
            kwargs={"row_factory": dict_row, "autocommit": False},
            configure=_configure,
            # Verify a pooled connection before handing it out. Without this, a
            # connection the server dropped while idle (a DB restart, or a setup
            # script run between requests) surfaces as a one-off request failure.
            check=AsyncConnectionPool.check_connection,
            open=False,
        )
        await _pool.open(wait=True)
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


@asynccontextmanager
async def connection() -> AsyncIterator[psycopg.AsyncConnection]:
    """Yield a pooled connection inside a transaction (commit on success)."""
    pool = await get_pool()
    async with pool.connection() as conn:
        yield conn
