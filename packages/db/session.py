"""Engine dan sesi async dengan konteks tenant transaction-local.

Konteks tenant selalu dipasang dengan parameter true pada set_config agar
hanya hidup selama satu transaksi dan tidak bocor antar tenant saat memakai
connection pooling seperti PgBouncer.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

SET_TENANT_SQL = text(
    "SELECT set_config('app.current_tenant', :tid, true)"
)


def normalize_database_url(url: str) -> str:
    """Terima URL postgres biasa dan ubah ke driver asyncpg."""
    if url.startswith("postgresql+asyncpg://"):
        return url
    if url.startswith("postgresql://"):
        return "postgresql+asyncpg://" + url.removeprefix("postgresql://")
    if url.startswith("postgres://"):
        return "postgresql+asyncpg://" + url.removeprefix("postgres://")
    return url


def build_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(
        normalize_database_url(database_url),
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=10,
    )


@asynccontextmanager
async def tenant_session(
    engine: AsyncEngine, tenant_id: uuid.UUID | str
) -> AsyncIterator[AsyncSession]:
    """Sesi dalam satu transaksi dengan RLS terikat tenant ini saja."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        async with session.begin():
            await session.execute(SET_TENANT_SQL, {"tid": str(tenant_id)})
            yield session


@asynccontextmanager
async def plain_session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Sesi tanpa konteks tenant, hanya untuk fungsi lookup SECURITY DEFINER."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        async with session.begin():
            yield session
