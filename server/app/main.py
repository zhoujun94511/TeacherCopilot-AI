import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.asr_adapter import release_local_whisper_model
from app.core.aes_transport import AesTransportMiddleware, close_aes_redis, get_aes_policy_store
from app.core.config import get_settings, validate_runtime_security
from app.core.database import get_db
from app.core.exceptions import AppError, app_error_handler, ok_response
from app.core.http_pool import close_shared_http_client
from app.core.i18n import get_request_locale, reset_request_locale, set_request_locale
from app.core.rate_limit import close_rate_limit_redis
from app.modules.ai.router import router as ai_router
from app.modules.attendance.router import router as attendance_router
from app.modules.auth.qr_login import close_qr_redis
from app.modules.auth.router import router as auth_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.evaluation.router import router as evaluation_router
from app.modules.file_notification.router import router as file_notification_router
from app.modules.grade.router import router as grade_router
from app.modules.homework.router import router as homework_router
from app.modules.leave.router import router as leave_router
from app.modules.points.router import router as points_router
from app.modules.security.router import router as security_router
from app.modules.student.report_card_router import close_report_card_redis
from app.modules.student.router import router as student_router
from app.modules.sync.router import router as sync_router
from app.modules.teaching.router import router as teaching_router
from app.modules.workspace.router import router as workspace_router

LAN_ORIGIN_REGEX = (
    r"^https?://("
    r"localhost|127\.0\.0\.1|"
    r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
    r"172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}|"
    r"192\.168\.\d{1,3}\.\d{1,3}"
    r")(:\d+)?$"
)


_HEALTH_REDIS_CLIENT: Any = None


def _get_health_redis(redis_url: str) -> Any:
    global _HEALTH_REDIS_CLIENT
    if _HEALTH_REDIS_CLIENT is None:
        import redis.asyncio as aioredis

        _HEALTH_REDIS_CLIENT = aioredis.from_url(redis_url, socket_connect_timeout=1.5, socket_timeout=1.5)
    return _HEALTH_REDIS_CLIENT


async def _close_health_redis() -> None:
    global _HEALTH_REDIS_CLIENT
    client: Any = _HEALTH_REDIS_CLIENT
    _HEALTH_REDIS_CLIENT = None
    if client is not None:
        try:
            await client.aclose()
        except Exception:
            try:
                await client.close()
            except Exception:
                pass


logger = logging.getLogger(__name__)


@asynccontextmanager
async def _app_lifespan(_application: FastAPI):
    try:
        await get_aes_policy_store().sync_from_redis()
    except Exception:
        pass
    try:
        yield
    finally:
        await _close_health_redis()
        await close_aes_redis()
        await close_rate_limit_redis()
        await close_qr_redis()
        await close_report_card_redis()
        await close_shared_http_client()
        release_local_whisper_model()


def create_app() -> FastAPI:
    settings = get_settings()
    validate_runtime_security(settings)
    application = FastAPI(
        title="TeacherCopilot-AI API",
        version="0.1.0",
        openapi_url=f"{settings.api_prefix}/openapi.json",
        docs_url=f"{settings.api_prefix}/docs",
        lifespan=_app_lifespan,
    )

    get_aes_policy_store().reset_from_settings()

    @application.middleware("http")
    async def attach_request_id(request: Request, call_next):
        request_id = request.headers.get("X-Request-Id") or f"req_{uuid.uuid4().hex[:16]}"
        request.state.request_id = request_id
        locale_token = set_request_locale(request.headers.get("Accept-Language"))
        try:
            response = await call_next(request)
            response.headers["X-Request-Id"] = request_id
            response.headers["Content-Language"] = get_request_locale()
            return response
        finally:
            reset_request_locale(locale_token)

    application.add_middleware(cast(Any, AesTransportMiddleware))
    application.add_middleware(
        cast(Any, CORSMiddleware),
        allow_origins=settings.cors_origins,
        allow_origin_regex=LAN_ORIGIN_REGEX if settings.allow_lan_origins else None,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "X-TC-Encrypted",
            "X-TC-Key-Id",
            "X-Request-Id",
            "Content-Disposition",
            "Content-Language",
        ],
    )

    application.add_exception_handler(AppError, cast(Any, app_error_handler))

    @application.get(f"{settings.api_prefix}/health", tags=["health"])
    async def health(request: Request):
        return ok_response(
            {"status": "ok", "service": settings.app_name, "version": "0.1.0"},
            "healthy",
            getattr(request.state, "request_id", ""),
        )

    @application.get(f"{settings.api_prefix}/health/ready", tags=["health"])
    async def health_ready(request: Request, db: AsyncSession = Depends(get_db)):
        checks: dict[str, str] = {"database": "ok", "redis": "skipped"}
        try:
            await db.execute(text("SELECT 1"))
        except Exception as exc:
            logger.exception("Database readiness check failed")
            raise AppError("DB_UNAVAILABLE", "数据库连接异常", status_code=503) from exc

        if settings.redis_url and not settings.app_env.startswith("test"):
            redis_error_cls: type[BaseException] | None = None
            try:
                from redis.exceptions import RedisError

                redis_error_cls = RedisError
            except ImportError:
                checks["redis"] = "degraded"
            if redis_error_cls is not None:
                try:
                    redis_client = _get_health_redis(settings.redis_url)
                    await redis_client.ping()
                    checks["redis"] = "ok"
                except (redis_error_cls, OSError, RuntimeError, TimeoutError):
                    checks["redis"] = "degraded"

        return ok_response(
            {"status": "ready", "checks": checks, "version": "0.1.0"},
            "ready",
            getattr(request.state, "request_id", ""),
        )

    application.include_router(auth_router, prefix=settings.api_prefix)
    application.include_router(workspace_router, prefix=settings.api_prefix)
    application.include_router(student_router, prefix=settings.api_prefix)
    application.include_router(attendance_router, prefix=settings.api_prefix)
    application.include_router(leave_router, prefix=settings.api_prefix)
    application.include_router(points_router, prefix=settings.api_prefix)
    application.include_router(grade_router, prefix=settings.api_prefix)
    application.include_router(homework_router, prefix=settings.api_prefix)
    application.include_router(evaluation_router, prefix=settings.api_prefix)
    application.include_router(teaching_router, prefix=settings.api_prefix)
    application.include_router(dashboard_router, prefix=settings.api_prefix)
    application.include_router(sync_router, prefix=settings.api_prefix)
    application.include_router(ai_router, prefix=settings.api_prefix)
    application.include_router(file_notification_router, prefix=settings.api_prefix)
    application.include_router(security_router, prefix=settings.api_prefix)

    # Optional single-port SPA static serving for cross-platform `python run.py --mode prod` LAN deployment
    if settings.serve_web_dist:
        dist_path = (
            Path(settings.web_dist_dir)
            if settings.web_dist_dir
            else Path(__file__).resolve().parents[3] / "apps" / "web" / "dist"
        )
        if dist_path.is_dir():
            assets_dir = dist_path / "assets"
            if assets_dir.is_dir():
                application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web_assets")

            api_prefix_clean = settings.api_prefix.strip("/")

            @application.get("/{full_path:path}", include_in_schema=False)
            async def serve_spa(full_path: str):
                normalized = full_path.lstrip("/")
                if (
                    normalized == "api"
                    or normalized.startswith("api/")
                    or (api_prefix_clean and (normalized == api_prefix_clean or normalized.startswith(f"{api_prefix_clean}/")))
                ):
                    raise AppError("RESOURCE_NOT_FOUND", "API 接口不存在", status_code=404)
                candidate = (dist_path / full_path).resolve()
                if full_path and dist_path.resolve() in candidate.parents and candidate.is_file():
                    return FileResponse(str(candidate))
                index_file = dist_path / "index.html"
                if index_file.is_file():
                    return FileResponse(str(index_file))
                raise AppError("RESOURCE_NOT_FOUND", "前端构建产物未找到，请先执行 npm run build", status_code=404)

    return application


app = create_app()
