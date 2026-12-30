"""Async engine / session factory with connection pooling."""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings


def make_engine(database_url: str | None = None, *, echo: bool = False) -> AsyncEngine:
    url = database_url or get_settings().async_database_url
    kwargs: dict = {"echo": echo, "pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        # SQLite + aiosqlite: disable pool and enable FK enforcement per connection.
        kwargs["poolclass"] = __import__("sqlalchemy.pool", fromlist=["NullPool"]).NullPool
        kwargs["connect_args"] = {"timeout": 30}
        from sqlalchemy import event

        engine = create_async_engine(url, **kwargs)

        @event.listens_for(engine.sync_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine
    kwargs.update({"pool_size": 15, "max_overflow": 30, "pool_recycle": 1800, "pool_timeout": 30})
    return create_async_engine(url, **kwargs)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


class Database:
    def __init__(self, database_url: str | None = None, *, echo: bool = False) -> None:
        self.engine = make_engine(database_url, echo=echo)
        self.session_factory = make_sessionmaker(self.engine)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    async def create_all(self) -> None:
        from app.database import Base  # noqa: F401 - ensure all models are imported

        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def dispose(self) -> None:
        await self.engine.dispose()
