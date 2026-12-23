import os
import tempfile
from collections.abc import AsyncGenerator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event

from app.core.config import get_settings
from app.core.database import get_engine, reset_engine
from app.core.rate_limit import reset_memory_rate_limiter
from app.main import create_app
from app.models import Base


@pytest_asyncio.fixture()
async def client() -> AsyncGenerator[AsyncClient, None]:
    fd, db_path = tempfile.mkstemp(suffix=".sqlite3")
    os.close(fd)
    storage_dir = tempfile.mkdtemp(prefix="tc_test_storage_")
    os.environ["APP_ENV"] = "test"
    os.environ["ALLOW_REGISTRATION"] = "true"
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path}"
    os.environ["STORAGE_BACKEND"] = "local"
    os.environ["LOCAL_STORAGE_DIR"] = storage_dir
    os.environ["PADDLE_OCR_ENDPOINT"] = ""
    os.environ["ASR_ENDPOINT"] = ""
    os.environ["REDIS_URL"] = ""
    os.environ["CELERY_DISPATCH_ENABLED"] = "false"
    get_settings.cache_clear()
    reset_memory_rate_limiter()
    reset_engine()

    engine = get_engine()

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_sqlite_fks(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    await engine.dispose()
    reset_engine()
    get_settings.cache_clear()
    if os.path.exists(db_path):
        os.remove(db_path)
    import shutil
    shutil.rmtree(storage_dir, ignore_errors=True)
