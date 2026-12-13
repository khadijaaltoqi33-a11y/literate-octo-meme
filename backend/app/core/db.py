"""Database engine/session.

The API connects as `dafter_app` (no BYPASSRLS, not table owner) so PostgreSQL Row-Level Security applies.
Tenant context is stored in `session.info["tenant"]` and applied with SET LOCAL (set_config(..., true))
at the beginning of *every* transaction, so it can never leak to another request through the pool.
"""

from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine, _sessionmaker
    if _engine is None:
        _engine = create_async_engine(get_settings().dsn("app"), pool_pre_ping=True, pool_size=10)
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    get_engine()
    assert _sessionmaker is not None
    return _sessionmaker


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine, _sessionmaker = None, None


@event.listens_for(AsyncSession.sync_session_class, "after_begin")
def _apply_tenant(session, transaction, connection) -> None:  # noqa: ARG001
    tenant = session.info.get("tenant") or {}
    connection.execute(
        text("SELECT set_config('app.user_id', :u, true), set_config('app.business_id', :b, true)"),
        {"u": str(tenant.get("user_id") or ""), "b": str(tenant.get("business_id") or "")},
    )


def set_tenant(session: AsyncSession, *, user_id: UUID | None = None, business_id: UUID | None = None) -> None:
    """Set tenant context. Takes effect from the next transaction; call before querying."""
    session.info["tenant"] = {"user_id": user_id, "business_id": business_id}


async def apply_tenant_now(session: AsyncSession) -> None:
    """Re-apply the tenant context inside the current transaction (after set_tenant mid-transaction)."""
    t = session.info.get("tenant") or {}
    await session.execute(
        text("SELECT set_config('app.user_id', :u, true), set_config('app.business_id', :b, true)"),
        {"u": str(t.get("user_id") or ""), "b": str(t.get("business_id") or "")},
    )


async def get_db() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
