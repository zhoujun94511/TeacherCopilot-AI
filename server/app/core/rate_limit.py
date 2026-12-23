import inspect
import ipaddress
import time
import uuid
from collections import OrderedDict, deque
from typing import Any

from fastapi import Request

from app.core.config import get_settings
from app.core.exceptions import AppError

try:
    import redis.asyncio as aioredis
    from redis.exceptions import RedisError
except ImportError:  # pragma: no cover
    aioredis = None
    RedisError = OSError  # type: ignore[misc,assignment]

# Maps rate-limit key -> (expires_at_monotonic, timestamp_deque) in LRU order
_memory_buckets: OrderedDict[str, tuple[float, deque[float]]] = OrderedDict()
_redis_clients: dict[str, Any] = {}
MAX_MEMORY_BUCKETS = 2000
_MAX_MEMORY_BUCKETS = MAX_MEMORY_BUCKETS

_LUA_INCR_EXPIRE = """
local c = redis.call('INCR', KEYS[1])
if c == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
return c
"""


def _get_redis_client(redis_url: str) -> Any:
    client = _redis_clients.get(redis_url)
    if client is None and aioredis is not None:
        client = aioredis.from_url(
            redis_url,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
            max_connections=32,
        )
        _redis_clients[redis_url] = client
    return client


def reset_memory_rate_limiter() -> None:
    _memory_buckets.clear()


def get_memory_bucket_count() -> int:
    return len(_memory_buckets)


async def close_rate_limit_redis() -> None:
    clients = list(_redis_clients.values())
    _redis_clients.clear()
    for client in clients:
        try:
            await client.aclose()
        except Exception:
            try:
                await client.close()
            except Exception:
                pass


def _evict_expired_memory_buckets(now: float) -> None:
    if len(_memory_buckets) <= _MAX_MEMORY_BUCKETS:
        return
    stale_keys = [k for k, (expires_at, dq) in _memory_buckets.items() if not dq or expires_at <= now]
    for k in stale_keys:
        _memory_buckets.pop(k, None)
    while len(_memory_buckets) > _MAX_MEMORY_BUCKETS:
        _memory_buckets.popitem(last=False)


_cached_proxy_cidrs_raw: str | None = None
_cached_proxy_networks: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = ()


def _get_trusted_proxy_networks() -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    global _cached_proxy_cidrs_raw, _cached_proxy_networks
    raw = (get_settings().trusted_proxy_cidrs or "").strip()
    if raw == _cached_proxy_cidrs_raw:
        return _cached_proxy_networks
    nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for item in raw.split(","):
        cidr = item.strip()
        if not cidr:
            continue
        try:
            nets.append(ipaddress.ip_network(cidr, strict=False))
        except ValueError:
            continue
    _cached_proxy_cidrs_raw = raw
    _cached_proxy_networks = tuple(nets)
    return _cached_proxy_networks


def is_trusted_proxy(host: str) -> bool:
    try:
        addr = ipaddress.ip_address((host or "").strip())
    except ValueError:
        return False
    return any(addr in net for net in _get_trusted_proxy_networks())


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client is not None else "unknown"
    fwd = request.headers.get("X-Forwarded-For")
    if fwd and is_trusted_proxy(peer):
        parts = [p.strip() for p in fwd.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return peer


async def _consume_key_limit(
    key: str,
    limit: int,
    window_seconds: int,
    *,
    error_code: str = "RATE_LIMITED",
    error_message: str | None = None,
) -> int:
    """Increment and enforce sliding/fixed window limit for an arbitrary key."""
    settings = get_settings()
    msg = error_message or f"请求过于频繁，请在 {window_seconds} 秒后重试"

    if aioredis is not None and settings.redis_url and not settings.app_env.startswith("test"):
        try:
            client = _get_redis_client(settings.redis_url)
            raw_count: Any = client.eval(_LUA_INCR_EXPIRE, 1, key, window_seconds)
            count = int(await raw_count if inspect.isawaitable(raw_count) else raw_count)
            if count > limit:
                raise AppError(error_code, msg, status_code=429)
            return count
        except AppError:
            raise
        except (RedisError, OSError, RuntimeError, TimeoutError):
            # Graceful fallback to local per-key LRU sliding window when Redis is temporarily unreachable
            pass

    now = time.monotonic()
    _evict_expired_memory_buckets(now)
    entry = _memory_buckets.get(key)
    if entry is not None:
        _, bucket = entry
        _memory_buckets.move_to_end(key)
    else:
        bucket = deque()

    cutoff = now - window_seconds
    while bucket and bucket[0] <= cutoff:
        bucket.popleft()
    if len(bucket) >= limit:
        _memory_buckets[key] = (now + window_seconds, bucket)
        raise AppError(error_code, msg, status_code=429)
    bucket.append(now)
    _memory_buckets[key] = (now + window_seconds, bucket)
    return len(bucket)


async def _peek_key_count(key: str, window_seconds: int) -> int:
    """Read current hit count for a key without incrementing."""
    settings = get_settings()
    if aioredis is not None and settings.redis_url and not settings.app_env.startswith("test"):
        try:
            client = _get_redis_client(settings.redis_url)
            raw = client.get(key)
            val = await raw if inspect.isawaitable(raw) else raw
            return int(val) if val is not None else 0
        except (RedisError, OSError, RuntimeError, TimeoutError, ValueError):
            pass

    now = time.monotonic()
    entry = _memory_buckets.get(key)
    if entry is None:
        return 0
    _, bucket = entry
    cutoff = now - window_seconds
    while bucket and bucket[0] <= cutoff:
        bucket.popleft()
    if not bucket:
        _memory_buckets.pop(key, None)
        return 0
    _memory_buckets.move_to_end(key)
    return len(bucket)


async def enforce_rate_limit(
    request: Request,
    scope: str,
    limit: int,
    window_seconds: int = 60,
    subject: str | None = None,
) -> None:
    """Sliding-window rate limiter backed by Redis with per-key expiry + LRU in-memory fallback."""
    ip = client_ip(request)
    key = f"tc:rl:{scope}:{ip}:{subject or '-'}"
    await _consume_key_limit(key, limit, window_seconds)


async def enforce_actor_rate_limit(
    request: Request,
    scope: str,
    *,
    user_id: uuid.UUID | str | None = None,
    workspace_id: uuid.UUID | str | None = None,
    user_limit: int,
    workspace_limit: int | None = None,
    window_seconds: int = 60,
) -> None:
    """Enforce user-scoped and optional workspace-scoped rate limits for expensive authenticated endpoints."""
    if user_id is not None:
        await _consume_key_limit(f"tc:rl:u:{scope}:{user_id}", user_limit, window_seconds)
    else:
        await enforce_rate_limit(request, scope=scope, limit=user_limit, window_seconds=window_seconds)
    if workspace_id is not None and workspace_limit is not None:
        await _consume_key_limit(f"tc:rl:ws:{scope}:{workspace_id}", workspace_limit, window_seconds)


async def check_subject_lockout(
    scope: str,
    subject: str,
    *,
    max_failures: int = 10,
    window_seconds: int = 900,
    error_message: str | None = None,
) -> None:
    """Reject requests if a subject (e.g. share token) has exceeded consecutive failure lockout threshold."""
    key = f"tc:rl:fail:{scope}:{subject}"
    count = await _peek_key_count(key, window_seconds)
    if count >= max_failures:
        raise AppError(
            "RATE_LIMITED",
            error_message or f"尝试失败次数过多，已临时锁定 {window_seconds // 60} 分钟",
            status_code=429,
        )


async def record_subject_failure(
    scope: str,
    subject: str,
    *,
    max_failures: int = 10,
    window_seconds: int = 900,
) -> int:
    """Record a failed attempt for a subject (never raises on reaching threshold; caller returns domain error)."""
    key = f"tc:rl:fail:{scope}:{subject}"
    try:
        return await _consume_key_limit(key, max_failures + 1, window_seconds)
    except AppError:
        return max_failures + 1
