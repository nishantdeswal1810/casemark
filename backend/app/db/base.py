from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings


class Base(DeclarativeBase):
    pass


engine = create_async_engine(
    settings.database_url,
    echo=False,
    future=True,
    # SQLite-friendly defaults: long busy timeout so concurrent draft/edit writes don't
    # immediately raise "database is locked" while another worker is mid-transaction.
    connect_args={"timeout": 30} if settings.database_url.startswith("sqlite") else {},
)


@event.listens_for(engine.sync_engine, "connect")
def _set_sqlite_pragmas(dbapi_conn, _record):
    """Enable WAL + busy_timeout on every new SQLite connection.

    WAL allows concurrent readers + a single writer without blocking each other, and the
    busy_timeout pragma asks SQLite to wait (rather than fail immediately) when a write
    lock is held briefly by another connection — both make `--reload` and the BackgroundTasks
    queue tolerant of overlapping requests.
    """
    if not settings.database_url.startswith("sqlite"):
        return
    cur = dbapi_conn.cursor()
    try:
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=30000")  # 30s
        cur.execute("PRAGMA foreign_keys=ON")
    finally:
        cur.close()


SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def init_db() -> None:
    """Create tables on startup — simpler than running alembic on first boot for a local-only app."""
    from . import models  # noqa: F401  register models

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
