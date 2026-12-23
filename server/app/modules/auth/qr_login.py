import hmac
import inspect
import json
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import db_get
from app.core.exceptions import AppError
from app.models.audit import AuditLog
from app.models.auth import Device, User
from app.modules.auth.schemas import TokenPairResponse
from app.modules.auth.service import issue_token_pair, upsert_device

try:
    import redis.asyncio as aioredis
    from redis.exceptions import RedisError
except ImportError:  # pragma: no cover
    aioredis = None
    RedisError = OSError  # type: ignore[misc,assignment]

QR_LOGIN_TTL_SECONDS = 120
QR_LOGIN_CONFIRM_PICKUP_SECONDS = 45
QR_LOGIN_PREFIX = "tc:qr_login:"
_MAX_MEMORY_ENTRIES = 5000

_memory_store: dict[str, tuple[float, dict[str, Any]]] = {}
_redis_clients: dict[str, Any] = {}

_LUA_ATOMIC_SCAN = """
local val = redis.call('GET', KEYS[1])
if not val then return 'EXPIRED' end
local ok, obj = pcall(cjson.decode, val)
if not ok or type(obj) ~= 'table' then return 'EXPIRED' end
local ttl = redis.call('TTL', KEYS[1])
if ttl <= 0 then
    redis.call('DEL', KEYS[1])
    return 'EXPIRED'
end
local st = obj['status']
if st == 'confirmed' then return 'ALREADY_USED' end
if st == 'cancelled' then return 'CANCELLED' end
if st == 'scanned' and obj['user_id'] ~= ARGV[1] then return 'ALREADY_SCANNED' end
obj['status'] = 'scanned'
obj['user_id'] = ARGV[1]
obj['scanned_by_name'] = ARGV[2]
obj['scanned_platform'] = ARGV[3]
obj['mobile_device_id'] = ARGV[4]
local updated = cjson.encode(obj)
redis.call('SET', KEYS[1], updated, 'EX', math.max(ttl, 1))
return 'OK:' .. updated
"""

_LUA_ATOMIC_CONFIRM = """
local val = redis.call('GET', KEYS[1])
if not val then return 'EXPIRED' end
local ok, obj = pcall(cjson.decode, val)
if not ok or type(obj) ~= 'table' then return 'EXPIRED' end
local ttl = redis.call('TTL', KEYS[1])
if ttl <= 0 then
    redis.call('DEL', KEYS[1])
    return 'EXPIRED'
end
local st = obj['status']
if st == 'cancelled' then return 'CANCELLED' end
if st == 'confirmed' then
    if obj['user_id'] == ARGV[1] then return 'ALREADY_CONFIRMED' end
    return 'FORBIDDEN'
end
if st ~= 'scanned' then return 'NOT_SCANNED' end
if obj['user_id'] ~= ARGV[1] then return 'FORBIDDEN' end
obj['status'] = 'confirmed'
obj['scanned_by_name'] = ARGV[2]
obj['scanned_platform'] = ARGV[3]
obj['mobile_device_id'] = ARGV[4]
obj['expires_at_ts'] = tonumber(ARGV[5])
local updated = cjson.encode(obj)
redis.call('SET', KEYS[1], updated, 'EX', tonumber(ARGV[6]))
return 'OK'
"""

_LUA_ATOMIC_CANCEL = """
local val = redis.call('GET', KEYS[1])
if not val then return 'EXPIRED' end
local ok, obj = pcall(cjson.decode, val)
if not ok or type(obj) ~= 'table' then return 'EXPIRED' end
if obj['status'] == 'confirmed' then return 'ALREADY_USED' end
if not obj['user_id'] or obj['user_id'] ~= ARGV[1] then return 'FORBIDDEN' end
obj['status'] = 'cancelled'
redis.call('SET', KEYS[1], cjson.encode(obj), 'EX', 20)
return 'OK'
"""

_LUA_ATOMIC_CONSUME_CONFIRMED = """
local val = redis.call('GET', KEYS[1])
if not val then return nil end
local ok, obj = pcall(cjson.decode, val)
if not ok or type(obj) ~= 'table' then return nil end
if obj['status'] == 'confirmed' and obj['poll_secret'] == ARGV[1] then
    redis.call('DEL', KEYS[1])
    return val
end
return ''
"""


async def close_qr_redis() -> None:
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


def _get_redis(redis_url: str) -> Any:
    client = _redis_clients.get(redis_url)
    if client is None and aioredis is not None:
        client = aioredis.from_url(
            redis_url,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
            max_connections=16,
            decode_responses=True,
        )
        _redis_clients[redis_url] = client
    return client


def _use_redis() -> bool:
    settings = get_settings()
    return bool(aioredis is not None and settings.redis_url and not settings.app_env.startswith("test"))


def _evict_memory() -> None:
    now = time.time()
    expired = [k for k, (exp, _) in _memory_store.items() if exp <= now]
    for k in expired:
        _memory_store.pop(k, None)


async def _save_state(ticket: str, payload: dict[str, Any], ttl_seconds: int) -> None:
    ttl = max(5, int(ttl_seconds))
    if _use_redis():
        try:
            client = _get_redis(get_settings().redis_url)
            res = client.set(f"{QR_LOGIN_PREFIX}{ticket}", json.dumps(payload), ex=ttl)
            if inspect.isawaitable(res):
                await res
            return
        except (RedisError, OSError, RuntimeError, TimeoutError):
            pass
    _evict_memory()
    if len(_memory_store) >= _MAX_MEMORY_ENTRIES and ticket not in _memory_store:
        oldest_key = next(iter(_memory_store))
        _memory_store.pop(oldest_key, None)
    _memory_store[ticket] = (time.time() + ttl, dict(payload))


async def _load_state(ticket: str) -> dict[str, Any] | None:
    if _use_redis():
        try:
            client = _get_redis(get_settings().redis_url)
            raw = client.get(f"{QR_LOGIN_PREFIX}{ticket}")
            raw_val = await raw if inspect.isawaitable(raw) else raw
            if not raw_val:
                return None
            return json.loads(raw_val)
        except (RedisError, OSError, RuntimeError, TimeoutError, json.JSONDecodeError):
            pass
    _evict_memory()
    entry = _memory_store.get(ticket)
    if not entry:
        return None
    exp, data = entry
    if exp <= time.time():
        _memory_store.pop(ticket, None)
        return None
    return dict(data)


async def _delete_state(ticket: str) -> None:
    if _use_redis():
        try:
            client = _get_redis(get_settings().redis_url)
            res = client.delete(f"{QR_LOGIN_PREFIX}{ticket}")
            if inspect.isawaitable(res):
                await res
        except (RedisError, OSError, RuntimeError, TimeoutError):
            pass
    _memory_store.pop(ticket, None)


def _remaining_seconds(payload: dict[str, Any]) -> int:
    exp_ts = float(payload.get("expires_at_ts", 0))
    return max(0, int(exp_ts - time.time()))


async def create_qr_session(
    device_identifier: str,
    device_name: str | None,
    client_ip: str,
) -> dict[str, Any]:
    ticket = secrets.token_urlsafe(24)
    poll_secret = secrets.token_urlsafe(24)
    now = datetime.now(UTC)
    expires_at = now + timedelta(seconds=QR_LOGIN_TTL_SECONDS)
    payload: dict[str, Any] = {
        "ticket": ticket,
        "poll_secret": poll_secret,
        "status": "pending",
        "web_device_identifier": device_identifier.strip() or f"web-qr-{ticket[:8]}",
        "web_device_name": (device_name or "Web Browser").strip()[:120],
        "web_ip": client_ip,
        "created_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "expires_at_ts": expires_at.timestamp(),
        "user_id": None,
        "scanned_by_name": None,
        "scanned_platform": None,
        "mobile_device_id": None,
    }
    await _save_state(ticket, payload, QR_LOGIN_TTL_SECONDS)
    return {
        "ticket": ticket,
        "poll_secret": poll_secret,
        "qr_content": f"teachercopilot://qr-login?ticket={ticket}",
        "expires_in": QR_LOGIN_TTL_SECONDS,
        "expires_at": expires_at.isoformat(),
    }


async def scan_qr_session(
    ticket: str,
    user: User,
    device: Device,
) -> dict[str, Any]:
    if _use_redis():
        try:
            client = _get_redis(get_settings().redis_url)
            raw = client.eval(
                _LUA_ATOMIC_SCAN,
                1,
                f"{QR_LOGIN_PREFIX}{ticket}",
                str(user.id),
                user.display_name or "",
                device.platform or "",
                str(device.id),
            )
            res = await raw if inspect.isawaitable(raw) else raw
            if isinstance(res, str):
                if res == "EXPIRED":
                    raise AppError("QR_EXPIRED", "二维码已过期，请刷新网页端二维码后重试", status_code=410)
                if res == "ALREADY_USED":
                    raise AppError("QR_ALREADY_USED", "该二维码已完成登录确认", status_code=409)
                if res == "CANCELLED":
                    raise AppError("QR_CANCELLED", "该扫码登录已取消，请刷新二维码", status_code=410)
                if res == "ALREADY_SCANNED":
                    raise AppError("QR_ALREADY_SCANNED", "该二维码已被其他设备扫描", status_code=409)
                if res.startswith("OK:"):
                    state = json.loads(res[3:])
                    rem = max(1, _remaining_seconds(state))
                    return {
                        "ticket": ticket,
                        "status": "scanned",
                        "web_device_name": state.get("web_device_name") or "Web Browser",
                        "web_ip": state.get("web_ip") or "",
                        "account_name": user.display_name,
                        "account_username": user.username,
                        "expires_in": rem,
                    }
        except AppError:
            raise
        except (RedisError, OSError, RuntimeError, TimeoutError, json.JSONDecodeError):
            pass

    state = await _load_state(ticket)
    if state is None:
        raise AppError("QR_EXPIRED", "二维码已过期，请刷新网页端二维码后重试", status_code=410)
    if _remaining_seconds(state) <= 0:
        await _delete_state(ticket)
        raise AppError("QR_EXPIRED", "二维码已过期，请刷新网页端二维码后重试", status_code=410)
    status = state.get("status")
    if status == "confirmed":
        raise AppError("QR_ALREADY_USED", "该二维码已完成登录确认", status_code=409)
    if status == "cancelled":
        raise AppError("QR_CANCELLED", "该扫码登录已取消，请刷新二维码", status_code=410)
    if status == "scanned" and state.get("user_id") != str(user.id):
        raise AppError("QR_ALREADY_SCANNED", "该二维码已被其他设备扫描", status_code=409)

    rem = _remaining_seconds(state)
    if rem <= 0:
        await _delete_state(ticket)
        raise AppError("QR_EXPIRED", "二维码已过期，请刷新网页端二维码后重试", status_code=410)

    state["status"] = "scanned"
    state["user_id"] = str(user.id)
    state["scanned_by_name"] = user.display_name
    state["scanned_platform"] = device.platform
    state["mobile_device_id"] = str(device.id)
    await _save_state(ticket, state, max(rem, 1))
    return {
        "ticket": ticket,
        "status": "scanned",
        "web_device_name": state.get("web_device_name") or "Web Browser",
        "web_ip": state.get("web_ip") or "",
        "account_name": user.display_name,
        "account_username": user.username,
        "expires_in": rem,
    }


async def confirm_qr_session(
    ticket: str,
    user: User,
    device: Device,
) -> dict[str, Any]:
    new_exp_ts = time.time() + QR_LOGIN_CONFIRM_PICKUP_SECONDS
    if _use_redis():
        try:
            client = _get_redis(get_settings().redis_url)
            raw = client.eval(
                _LUA_ATOMIC_CONFIRM,
                1,
                f"{QR_LOGIN_PREFIX}{ticket}",
                str(user.id),
                user.display_name or "",
                device.platform or "",
                str(device.id),
                str(new_exp_ts),
                str(QR_LOGIN_CONFIRM_PICKUP_SECONDS),
            )
            res = await raw if inspect.isawaitable(raw) else raw
            if isinstance(res, str):
                if res == "EXPIRED":
                    raise AppError("QR_EXPIRED", "二维码已过期，请刷新网页端二维码后重试", status_code=410)
                if res == "CANCELLED":
                    raise AppError("QR_CANCELLED", "该扫码登录已取消，请刷新二维码", status_code=410)
                if res == "NOT_SCANNED":
                    raise AppError("QR_NOT_SCANNED", "请先扫描二维码后再确认登录", status_code=409)
                if res == "FORBIDDEN":
                    raise AppError("QR_FORBIDDEN", "无权确认其他设备扫描的二维码", status_code=403)
                if res in ("OK", "ALREADY_CONFIRMED"):
                    return {"ticket": ticket, "status": "confirmed"}
        except AppError:
            raise
        except (RedisError, OSError, RuntimeError, TimeoutError):
            pass

    state = await _load_state(ticket)
    if state is None:
        raise AppError("QR_EXPIRED", "二维码已过期，请刷新网页端二维码后重试", status_code=410)
    if _remaining_seconds(state) <= 0:
        await _delete_state(ticket)
        raise AppError("QR_EXPIRED", "二维码已过期，请刷新网页端二维码后重试", status_code=410)
    status = state.get("status")
    if status == "cancelled":
        raise AppError("QR_CANCELLED", "该扫码登录已取消，请刷新二维码", status_code=410)
    if status == "confirmed":
        if state.get("user_id") != str(user.id):
            raise AppError("QR_FORBIDDEN", "无权确认其他设备扫描的二维码", status_code=403)
        return {"ticket": ticket, "status": "confirmed"}
    if status != "scanned":
        raise AppError("QR_NOT_SCANNED", "请先扫描二维码后再确认登录", status_code=409)
    if state.get("user_id") != str(user.id):
        raise AppError("QR_FORBIDDEN", "无权确认其他设备扫描的二维码", status_code=403)

    state["status"] = "confirmed"
    state["user_id"] = str(user.id)
    state["scanned_by_name"] = user.display_name
    state["scanned_platform"] = device.platform
    state["mobile_device_id"] = str(device.id)
    state["expires_at_ts"] = new_exp_ts
    await _save_state(ticket, state, QR_LOGIN_CONFIRM_PICKUP_SECONDS)
    return {"ticket": ticket, "status": "confirmed"}


async def cancel_qr_session(
    ticket: str,
    user: User,
) -> dict[str, Any]:
    if _use_redis():
        try:
            client = _get_redis(get_settings().redis_url)
            raw = client.eval(
                _LUA_ATOMIC_CANCEL,
                1,
                f"{QR_LOGIN_PREFIX}{ticket}",
                str(user.id),
            )
            res = await raw if inspect.isawaitable(raw) else raw
            if isinstance(res, str):
                if res == "EXPIRED":
                    return {"ticket": ticket, "status": "expired"}
                if res == "ALREADY_USED":
                    raise AppError("QR_ALREADY_USED", "该二维码已完成登录确认", status_code=409)
                if res == "FORBIDDEN":
                    raise AppError("QR_FORBIDDEN", "无权取消其他设备扫描的二维码", status_code=403)
                if res == "OK":
                    return {"ticket": ticket, "status": "cancelled"}
        except AppError:
            raise
        except (RedisError, OSError, RuntimeError, TimeoutError):
            pass

    state = await _load_state(ticket)
    if state is None:
        return {"ticket": ticket, "status": "expired"}
    if state.get("status") == "confirmed":
        raise AppError("QR_ALREADY_USED", "该二维码已完成登录确认", status_code=409)
    if not state.get("user_id") or state.get("user_id") != str(user.id):
        raise AppError("QR_FORBIDDEN", "无权取消其他设备扫描的二维码", status_code=403)
    state["status"] = "cancelled"
    await _save_state(ticket, state, 20)
    return {"ticket": ticket, "status": "cancelled"}


async def _atomic_consume_confirmed(ticket: str, poll_secret: str) -> dict[str, Any] | None:
    """Atomically pop a confirmed QR ticket only if poll_secret matches, preventing double-consumption."""
    if _use_redis():
        try:
            client = _get_redis(get_settings().redis_url)
            res = client.eval(_LUA_ATOMIC_CONSUME_CONFIRMED, 1, f"{QR_LOGIN_PREFIX}{ticket}", poll_secret)
            raw = await res if inspect.isawaitable(res) else res
            if raw and isinstance(raw, str):
                return json.loads(raw)
            return None
        except (RedisError, OSError, RuntimeError, TimeoutError, json.JSONDecodeError):
            pass
    entry = _memory_store.get(ticket)
    if not entry:
        return None
    exp, data = entry
    if exp <= time.time():
        _memory_store.pop(ticket, None)
        return None
    expected = str(data.get("poll_secret") or "")
    if data.get("status") == "confirmed" and poll_secret and hmac.compare_digest(expected, poll_secret):
        _memory_store.pop(ticket, None)
        return dict(data)
    return None


async def poll_qr_session(
    db: AsyncSession,
    ticket: str,
    poll_secret: str,
    request_id: str,
) -> dict[str, Any]:
    state = await _load_state(ticket)
    if state is None:
        return {"status": "expired", "expires_in": 0}

    expected_secret = str(state.get("poll_secret") or "")
    if not poll_secret or not hmac.compare_digest(expected_secret, poll_secret):
        raise AppError("QR_INVALID_SECRET", "扫码轮询凭据无效", status_code=403)

    status = state.get("status")
    if status == "cancelled":
        await _delete_state(ticket)
        return {"status": "cancelled", "expires_in": 0}

    rem = _remaining_seconds(state)
    if rem <= 0 and status != "confirmed":
        await _delete_state(ticket)
        return {"status": "expired", "expires_in": 0}

    if status == "pending":
        return {"status": "pending", "expires_in": rem}

    if status == "scanned":
        return {
            "status": "scanned",
            "scanned_by_name": state.get("scanned_by_name"),
            "scanned_platform": state.get("scanned_platform"),
            "expires_in": rem,
        }

    if status == "confirmed":
        # Atomic single-use consumption: only one concurrent poller can claim this ticket
        consumed = await _atomic_consume_confirmed(ticket, poll_secret)
        if consumed is None:
            return {"status": "expired", "expires_in": 0}
        state = consumed
        user_id_raw = state.get("user_id")
        if not user_id_raw:
            return {"status": "expired", "expires_in": 0}
        user = await db_get(db, User, uuid.UUID(str(user_id_raw)))
        if user is None or not user.is_active:
            raise AppError("AUTH_USER_DISABLED", "账号不可用，无法完成扫码登录", status_code=403)

        web_device = await upsert_device(
            db,
            user.id,
            device_identifier=str(state.get("web_device_identifier") or "web-browser"),
            platform="web",
            device_name=str(state.get("web_device_name") or "Web Browser"),
        )
        token_pair: TokenPairResponse
        token_pair, _ = await issue_token_pair(db, user, web_device)
        first_ws_id = token_pair.workspaces[0].id if token_pair.workspaces else None
        db.add(
            AuditLog(
                workspace_id=first_ws_id,
                actor_id=user.id,
                device_id=web_device.id,
                action="auth.qr_login",
                entity_type="device",
                entity_id=str(web_device.id),
                details={
                    "approved_from_platform": state.get("scanned_platform"),
                    "approved_from_device_id": state.get("mobile_device_id"),
                },
                request_id=request_id,
            )
        )
        await db.commit()
        return {
            "status": "confirmed",
            "expires_in": 0,
            "token_pair": token_pair.model_dump(mode="json"),
        }

    return {"status": "expired", "expires_in": 0}
