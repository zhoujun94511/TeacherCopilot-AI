from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(_ROOT_ENV), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_debug: bool = True
    app_name: str = "TeacherCopilot-AI"
    api_prefix: str = "/api/v1"
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080,http://127.0.0.1:8080"
    allow_lan_origins: bool = True
    serve_web_dist: bool = False
    web_dist_dir: str = ""

    database_url: str = "sqlite+aiosqlite:///./dev_teacher_copilot.db"
    db_pool_size: int = 20
    db_max_overflow: int = 30
    db_pool_timeout: int = 10
    db_command_timeout: int = 30
    db_idle_in_transaction_timeout_ms: int = 15000
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    minio_endpoint: str = "localhost:9000"
    minio_root_user: str = "tc_minio_admin"
    minio_root_password: str = "dev_only_minio_secret"
    minio_bucket: str = "teacher-copilot-private"
    minio_secure: bool = False
    storage_backend: str = "auto"
    celery_dispatch_enabled: bool = False

    jwt_secret_key: str = "dev-only-secret-key-change-in-production-32bytes"
    app_encryption_key: str = ""
    app_encryption_fallback_keys: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30
    platform_admin_usernames: str = "admin"
    # Public self-registration; keep off unless every person who can reach the server may create an account.
    allow_registration: bool = False
    # Student data minimisation & retention (0 = keep until manually purged).
    ai_send_student_identity: bool = False
    student_purge_after_days: int = 0
    ai_conversation_retention_days: int = 0
    trusted_proxy_cidrs: str = "127.0.0.1/32,::1/128,172.16.0.0/12"

    aes_transport_enabled: bool = True
    aes_transport_enforce_required: bool = False
    aes_transport_key: str = ""
    aes_transport_whitelist_paths: str = (
        "/api/v1/health,/api/v1/health/ready,/api/v1/security/handshake,"
        "/api/v1/security/crypto-policy,/api/v1/public/*,/api/v1/files/*,"
        "/api/v1/ai/asr/*,/api/v1/ai/conversations/*/chat/stream,"
        "/api/v1/classes/*/students/import,/api/v1/docs,/api/v1/openapi.json"
    )
    aes_transport_encrypted_paths: str = (
        "/api/v1/auth/login,/api/v1/auth/register,/api/v1/auth/refresh,"
        "/api/v1/auth/password,/api/v1/auth/logout,/api/v1/auth/qr-login/*,"
        "/api/v1/auth/qr-login/*/confirm,"
        "/api/v1/ai/providers,/api/v1/ai/providers/*,/api/v1/students/*/guardians,"
        "/api/v1/students/*/profile,/api/v1/guardians/*"
    )

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def platform_admin_set(self) -> frozenset[str]:
        return frozenset(u.strip().lower() for u in self.platform_admin_usernames.split(",") if u.strip())


_RELAXED_ENVS = ("development", "test")
_INSECURE_MARKERS = ("CHANGE_ME", "dev-only")


def validate_runtime_security(settings: Settings) -> None:
    """Refuse to start outside development/test with default, placeholder or missing secrets."""
    if settings.app_env.strip().lower().startswith(_RELAXED_ENVS):
        return
    problems: list[str] = []
    for env_name, value in (
        ("JWT_SECRET_KEY", settings.jwt_secret_key),
        ("APP_ENCRYPTION_KEY", settings.app_encryption_key),
    ):
        clean = value.strip()
        if len(clean) < 32 or any(marker in clean for marker in _INSECURE_MARKERS):
            problems.append(f"{env_name} 缺失、过短（<32）或仍为默认占位符")
    if problems:
        raise RuntimeError(
            "不安全的生产配置，拒绝启动: " + "; ".join(problems)
            + "。旧部署若曾未设置 APP_ENCRYPTION_KEY，请把原 JWT_SECRET_KEY 填入 APP_ENCRYPTION_FALLBACK_KEYS。"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
