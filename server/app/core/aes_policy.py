"""AES transport policy store, path-pattern matching, and Redis client lifecycle."""

from __future__ import annotations

import asyncio
import fnmatch
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.core.config import get_settings

AES_HEADER = "X-TC-Encrypted"
AES_ACCEPT_HEADER = "X-TC-Accept-Encrypted"
AES_KEY_ID_HEADER = "X-TC-Key-Id"
AES_ALGORITHM = "AES-256-GCM"
AES_VERSION = "aes-256-gcm-v1"
HKDF_INFO: bytes = b"teachercopilot-aes-transport-v1"

IMMUTABLE_WHITELIST_PATHS: tuple[str, ...] = (
    "/api/v1/health",
    "/api/v1/health/ready",
    "/api/v1/security/handshake",
    "/api/v1/security/crypto-policy",
    "/api/v1/ai/conversations/*/chat/stream",
    "/api/v1/public/*",
    "/api/v1/files/*",
    "/api/v1/students/*/report-card/svg",
)

MANDATORY_ENCRYPTED_PATHS: tuple[str, ...] = (
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/refresh",
    "/api/v1/auth/password",
    "/api/v1/auth/qr/confirm",
    "/api/v1/auth/qr-login/*/confirm",
)

SESSION_KEY_TTL_SECONDS = 7200
MAX_SESSION_KEYS = 4096
MAX_POLICY_ENTRIES = 100
MAX_ENCRYPTED_BODY_BYTES = 16 * 1024 * 1024
POLICY_SYNC_TTL_SECONDS = 5.0
REDIS_POLICY_KEY = "tc:aes:policy"
REDIS_SESSION_PREFIX = "tc:aes:key:"

_AES_REDIS_CLIENT: Any = None


def get_aes_redis() -> Any:
    """Best-effort async Redis client; returns None in test/unconfigured environments."""
    global _AES_REDIS_CLIENT
    settings = get_settings()
    if not settings.redis_url or settings.app_env.startswith("test"):
        return None
    if _AES_REDIS_CLIENT is None:
        try:
            import redis.asyncio as aioredis

            _AES_REDIS_CLIENT = aioredis.from_url(
                settings.redis_url,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
            )
        except Exception:
            return None
    return _AES_REDIS_CLIENT


_get_aes_redis = get_aes_redis


async def close_aes_redis() -> None:
    """Gracefully close module-level async Redis client on shutdown."""
    global _AES_REDIS_CLIENT
    client: Any = _AES_REDIS_CLIENT
    _AES_REDIS_CLIENT = None
    if client is not None:
        try:
            await client.aclose()
        except Exception:
            try:
                await client.close()
            except Exception:
                pass


def _normalize_path(path: str) -> str:
    cleaned = (path or "/").strip()
    if not cleaned:
        return "/"
    if cleaned != "/":
        cleaned = cleaned.rstrip("/")
    return cleaned or "/"


def parse_path_list(raw: str | Sequence[str]) -> list[str]:
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    result: list[str] = []
    seen: set[str] = set()
    for entry in items:
        s = str(entry).strip()
        if not s:
            continue
        if s != "/" and not s.endswith("/*"):
            s = s.rstrip("/")
        if s not in seen:
            seen.add(s)
            result.append(s)
    return result


def matches_any_pattern(path: str, patterns: Sequence[str]) -> bool:
    """Match an HTTP request path against fnmatch patterns (normalizing trailing slashes)."""
    norm_path = _normalize_path(path)
    for raw_pat in patterns:
        pat = (raw_pat or "").strip()
        if not pat:
            continue
        norm_pat = pat if pat == "/" or pat.endswith("/*") else pat.rstrip("/")
        if norm_path == norm_pat or fnmatch.fnmatchcase(norm_path, norm_pat):
            return True
    return False


def is_mandatory_encrypted_path(path: str) -> bool:
    """Return True if path matches any mandatory auth endpoint that can never be whitelisted."""
    return matches_any_pattern(path, MANDATORY_ENCRYPTED_PATHS)


def _whitelist_pattern_matches_mandatory(pattern: str) -> bool:
    """Return True if a whitelist pattern would match any mandatory encrypted auth path."""
    if matches_any_pattern(pattern, MANDATORY_ENCRYPTED_PATHS):
        return True
    for mandatory in MANDATORY_ENCRYPTED_PATHS:
        sample = mandatory.replace("*", "sample")
        if matches_any_pattern(sample, (pattern,)):
            return True
    return False


def is_whitelisted_path(path: str, policy: AesPolicySnapshot) -> bool:
    """Return True if path bypasses AES transport encryption under the current policy."""
    if not policy.enabled:
        return True
    if is_mandatory_encrypted_path(path):
        return False
    return matches_any_pattern(path, policy.whitelist_paths)


def should_encrypt_path(path: str, policy: AesPolicySnapshot) -> bool:
    """Determine whether a request path must use AES encryption under the current policy."""
    if not policy.enabled:
        return False
    if is_mandatory_encrypted_path(path):
        return True
    if matches_any_pattern(path, policy.whitelist_paths):
        return False
    return matches_any_pattern(path, policy.encrypted_paths)


@dataclass(frozen=True)
class AesPolicySnapshot:
    enabled: bool
    enforce_required: bool
    whitelist_paths: tuple[str, ...]
    encrypted_paths: tuple[str, ...]

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "algorithm": AES_ALGORITHM,
            "version": AES_VERSION,
            "enforce_required": self.enforce_required,
            "whitelist_paths": list(self.whitelist_paths),
            "encrypted_paths": list(self.encrypted_paths),
        }

    def to_admin_dict(self) -> dict[str, Any]:
        payload = self.to_public_dict()
        payload["immutable_whitelist_paths"] = list(IMMUTABLE_WHITELIST_PATHS)
        payload["mandatory_encrypted_paths"] = list(MANDATORY_ENCRYPTED_PATHS)
        return payload


def _merge_immutable_whitelist(paths: Sequence[str]) -> tuple[str, ...]:
    safe_paths = [p for p in parse_path_list(paths) if not _whitelist_pattern_matches_mandatory(p)]
    merged = parse_path_list(list(IMMUTABLE_WHITELIST_PATHS) + safe_paths)
    return tuple(merged)


def _merge_mandatory_encrypted(paths: Sequence[str]) -> tuple[str, ...]:
    merged = parse_path_list(list(MANDATORY_ENCRYPTED_PATHS) + list(paths))
    return tuple(merged)


def _validate_policy_paths(paths: Sequence[str], label: str) -> list[str]:
    if len(paths) > MAX_POLICY_ENTRIES:
        raise ValueError(f"{label} 最多允许配置 {MAX_POLICY_ENTRIES} 条路径")
    cleaned = parse_path_list(paths)
    if len(cleaned) > MAX_POLICY_ENTRIES:
        raise ValueError(f"{label} 最多允许配置 {MAX_POLICY_ENTRIES} 条路径")
    for p in cleaned:
        if not p.startswith("/") or len(p) > 200 or any(ch.isspace() for ch in p):
            raise ValueError(f"{label} 包含非法路径模式: {p!r}（必须以 / 开头且不含空白字符）")
    return cleaned


class AesPolicyStore:
    """Runtime AES transport whitelist & enforcement policy manager with TTL Redis sync."""

    def __init__(self) -> None:
        self._policy = self._build_from_settings()
        self._last_sync_ts: float = 0.0
        self._sync_lock_pair: tuple[asyncio.AbstractEventLoop, asyncio.Lock] | None = None

    def _get_sync_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._sync_lock_pair is None or self._sync_lock_pair[0] is not loop:
            self._sync_lock_pair = (loop, asyncio.Lock())
        return self._sync_lock_pair[1]

    @staticmethod
    def _build_from_settings() -> AesPolicySnapshot:
        settings = get_settings()
        wl = _merge_immutable_whitelist(parse_path_list(settings.aes_transport_whitelist_paths))
        enc = _merge_mandatory_encrypted(parse_path_list(settings.aes_transport_encrypted_paths))
        return AesPolicySnapshot(
            enabled=bool(settings.aes_transport_enabled),
            enforce_required=bool(settings.aes_transport_enforce_required),
            whitelist_paths=wl,
            encrypted_paths=enc,
        )

    def reset_from_settings(self) -> AesPolicySnapshot:
        self._policy = self._build_from_settings()
        self._last_sync_ts = 0.0
        return self._policy

    def get_policy(self) -> AesPolicySnapshot:
        return self._policy

    async def get_policy_async(self) -> AesPolicySnapshot:
        """Return cached policy, refreshing from Redis at most once every POLICY_SYNC_TTL_SECONDS."""
        redis_client = _get_aes_redis()
        if redis_client is None:
            return self._policy
        now = time.monotonic()
        if now - self._last_sync_ts < POLICY_SYNC_TTL_SECONDS:
            return self._policy
        async with self._get_sync_lock():
            now = time.monotonic()
            if now - self._last_sync_ts < POLICY_SYNC_TTL_SECONDS:
                return self._policy
            await self.sync_from_redis()
            self._last_sync_ts = time.monotonic()
            return self._policy

    async def sync_from_redis(self) -> AesPolicySnapshot:
        redis_client = _get_aes_redis()
        if redis_client is None:
            return self._policy
        try:
            raw = await redis_client.get(REDIS_POLICY_KEY)
            if not raw:
                return self._policy
            data = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else str(raw))
            if isinstance(data, dict):
                wl = _merge_immutable_whitelist(data.get("whitelist_paths") or [])
                enc = _merge_mandatory_encrypted(data.get("encrypted_paths") or [])
                self._policy = AesPolicySnapshot(
                    enabled=bool(data.get("enabled", self._policy.enabled)),
                    enforce_required=bool(data.get("enforce_required", self._policy.enforce_required)),
                    whitelist_paths=wl,
                    encrypted_paths=enc,
                )
        except Exception:
            pass
        self._last_sync_ts = time.monotonic()
        return self._policy

    async def update_policy(
        self,
        *,
        whitelist_paths: Sequence[str],
        encrypted_paths: Sequence[str] | None = None,
        enforce_required: bool | None = None,
        enabled: bool | None = None,
    ) -> AesPolicySnapshot:
        validated_wl = _validate_policy_paths(whitelist_paths, "whitelist_paths")
        for p in validated_wl:
            if _whitelist_pattern_matches_mandatory(p):
                raise ValueError(f"whitelist_paths 禁止包含强制加密的认证接口路径: {p!r}")
        validated_enc = (
            _validate_policy_paths(encrypted_paths, "encrypted_paths")
            if encrypted_paths is not None
            else list(self._policy.encrypted_paths)
        )
        new_policy = AesPolicySnapshot(
            enabled=self._policy.enabled if enabled is None else bool(enabled),
            enforce_required=self._policy.enforce_required if enforce_required is None else bool(enforce_required),
            whitelist_paths=_merge_immutable_whitelist(validated_wl),
            encrypted_paths=_merge_mandatory_encrypted(validated_enc),
        )
        self._policy = new_policy
        self._last_sync_ts = time.monotonic()

        redis_client = _get_aes_redis()
        if redis_client is not None:
            try:
                await redis_client.set(
                    REDIS_POLICY_KEY,
                    json.dumps(new_policy.to_public_dict(), ensure_ascii=False),
                )
            except Exception:
                pass
        return new_policy
