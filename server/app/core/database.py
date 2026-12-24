from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_engine = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        is_sqlite = settings.database_url.lower().startswith("sqlite")
        engine_kwargs: dict[str, Any] = {
            "echo": False,
            "future": True,
            "pool_pre_ping": True,
            "pool_recycle": 1800,
        }
        if not is_sqlite:
            engine_kwargs.update(
                pool_size=settings.db_pool_size,
                max_overflow=settings.db_max_overflow,
                pool_timeout=settings.db_pool_timeout,
                connect_args={
                    "command_timeout": settings.db_command_timeout,
                    "server_settings": {
                        "idle_in_transaction_session_timeout": str(settings.db_idle_in_transaction_timeout_ms),
                    },
                },
            )
        _engine = create_async_engine(settings.database_url, **engine_kwargs)
        if is_sqlite:
            event.listen(_engine.sync_engine, "connect", _configure_sqlite_pragmas)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    factory = _session_factory
    assert factory is not None
    return factory


def reset_engine() -> None:
    global _engine, _session_factory
    _engine = None
    _session_factory = None


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    session_factory = get_session_factory()
    async with session_factory() as session:
        yield session


async def db_get(db: AsyncSession, model: Any, pk: Any) -> Any:
    """AsyncSession.get wrapper avoiding PyCharm type[Model]/Mapped[T] descriptor mis-inference."""
    return await db.get(model, pk)


async def db_scalar_one_or_none(db: AsyncSession, stmt: Any) -> Any:
    """Execute a statement and return a single scalar or None without Any|None IDE false-positives."""
    return (await db.execute(stmt)).scalar_one_or_none()
