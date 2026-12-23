"""AES-256-GCM transport encryption/decryption middleware with ECDH P-256 handshake and API whitelist."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import re
import time
import uuid
from collections import OrderedDict
from typing import Any

from Crypto.Cipher import AES
from Crypto.PublicKey import ECC

from app.core.aes_policy import (
    AES_ACCEPT_HEADER,
    AES_ALGORITHM,
    AES_HEADER,
    AES_KEY_ID_HEADER,
    AES_VERSION,
    HKDF_INFO,
    IMMUTABLE_WHITELIST_PATHS,
    MANDATORY_ENCRYPTED_PATHS,
    MAX_ENCRYPTED_BODY_BYTES,
    MAX_POLICY_ENTRIES,
    MAX_SESSION_KEYS,
    REDIS_POLICY_KEY,
    REDIS_SESSION_PREFIX,
    SESSION_KEY_TTL_SECONDS,
    AesPolicySnapshot,
    AesPolicyStore,
    close_aes_redis,
    get_aes_redis,
    is_mandatory_encrypted_path,
    is_whitelisted_path,
    matches_any_pattern,
    parse_path_list,
    should_encrypt_path,
)
from app.core.config import get_settings

__all__ = [
    "AES_ACCEPT_HEADER",
    "AES_ALGORITHM",
    "AES_HEADER",
    "AES_KEY_ID_HEADER",
    "AES_VERSION",
    "HKDF_INFO",
    "IMMUTABLE_WHITELIST_PATHS",
    "MANDATORY_ENCRYPTED_PATHS",
    "MAX_ENCRYPTED_BODY_BYTES",
    "MAX_POLICY_ENTRIES",
    "MAX_SESSION_KEYS",
    "REDIS_POLICY_KEY",
    "REDIS_SESSION_PREFIX",
    "SESSION_KEY_TTL_SECONDS",
    "AesPolicySnapshot",
    "AesPolicyStore",
    "AesSessionKeyStore",
    "AesTransportMiddleware",
    "close_aes_redis",
    "decrypt_json_envelope",
    "encrypt_json_envelope",
    "get_aes_policy_store",
    "get_aes_session_key_store",
    "hkdf_sha256",
    "is_mandatory_encrypted_path",
    "is_whitelisted_path",
    "matches_any_pattern",
    "parse_path_list",
    "should_encrypt_path",
]

_KEY_ID_RE = re.compile(r"^k_[0-9a-f]{20}$")
_CRYPTO_THREAD_THRESHOLD_BYTES = 64 * 1024
logger = logging.getLogger(__name__)


def hkdf_sha256(
    ikm: bytes,
    *,
    salt: bytes,
    info: bytes = HKDF_INFO,
    length: int = 32,
) -> bytes:
    """RFC 5869 2-step HKDF-SHA256 key derivation."""
    effective_salt = salt if salt else (b"\x00" * 32)
    prk = hmac.new(effective_salt, ikm, hashlib.sha256).digest()
    okm = bytearray()
    prev = b""
    counter = 1
    while len(okm) < length:
        prev = hmac.new(prk, prev + info + bytes([counter]), hashlib.sha256).digest()
        okm.extend(prev)
        counter += 1
    return bytes(okm[:length])


def encrypt_json_envelope(plaintext_bytes: bytes, key: bytes) -> bytes:
    """Encrypt raw bytes into an AES-256-GCM JSON envelope."""
    if len(key) != 32:
        raise ValueError("AES-256-GCM 密钥必须为 32 字节")
    iv = os.urandom(12)
    cipher = AES.new(key, AES.MODE_GCM, nonce=iv)
    ciphertext, tag = cipher.encrypt_and_digest(plaintext_bytes)
    envelope = {
        "alg": AES_ALGORITHM,
        "v": AES_VERSION,
        "iv": base64.b64encode(iv).decode("ascii"),
        "ct": base64.b64encode(ciphertext + tag).decode("ascii"),
    }
    return json.dumps(envelope, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def decrypt_json_envelope(envelope_bytes: bytes, key: bytes) -> bytes:
    """Decrypt and authenticate an AES-256-GCM JSON envelope."""
    if len(key) != 32:
        raise ValueError("AES-256-GCM 密钥必须为 32 字节")
    try:
        parsed = json.loads(envelope_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("加密信封不是合法 JSON") from exc

    if not isinstance(parsed, dict):
        raise ValueError("加密信封必须为 JSON 对象")
    if parsed.get("v") != AES_VERSION:
        raise ValueError(f"不支持的加密协议版本: {parsed.get('v')}")

    iv_b64 = parsed.get("iv")
    ct_b64 = parsed.get("ct")
    if not isinstance(iv_b64, str) or not isinstance(ct_b64, str):
        raise ValueError("加密信封缺少 iv 或 ct 字段")

    try:
        iv = base64.b64decode(iv_b64, validate=True)
        raw_ct = base64.b64decode(ct_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("加密信封 Base64 解码失败") from exc

    if len(iv) != 12 or len(raw_ct) < 16:
        raise ValueError("加密信封长度无效")

    ciphertext, tag = raw_ct[:-16], raw_ct[-16:]
    cipher = AES.new(key, AES.MODE_GCM, nonce=iv)
    try:
        return cipher.decrypt_and_verify(ciphertext, tag)
    except ValueError as exc:
        raise ValueError("AES-256-GCM 认证标签校验失败") from exc


def _compute_ecdh_sync(client_pub_key_b64: str) -> tuple[bytes, bytes, bytes]:
    """Run CPU-bound P-256 key generation & ECDH agreement off the event loop."""
    try:
        raw_pub = base64.b64decode((client_pub_key_b64 or "").strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("client_pub_key 不是合法的 Base64 编码") from exc

    if len(raw_pub) != 65 or raw_pub[0] != 0x04:
        raise ValueError("client_pub_key 必须为 65 字节未压缩 P-256 公钥 (0x04 || X || Y)")

    px = int.from_bytes(raw_pub[1:33], "big")
    py = int.from_bytes(raw_pub[33:65], "big")
    try:
        client_pub = ECC.construct(curve="P-256", point_x=px, point_y=py)
    except (ValueError, TypeError) as exc:
        raise ValueError("client_pub_key 不是有效的 P-256 曲线点") from exc

    server_key = ECC.generate(curve="P-256")
    shared_point = client_pub.pointQ * server_key.d
    z_secret = int(shared_point.x).to_bytes(32, "big")
    salt = os.urandom(32)
    session_key = hkdf_sha256(z_secret, salt=salt, info=HKDF_INFO, length=32)

    server_pub_bytes = (
        b"\x04"
        + int(server_key.pointQ.x).to_bytes(32, "big")
        + int(server_key.pointQ.y).to_bytes(32, "big")
    )
    return session_key, server_pub_bytes, salt


class AesSessionKeyStore:
    """Bounded in-memory LRU + optional Redis session key store with ECDH P-256 & compat handshake."""

    def __init__(self) -> None:
        self._keys: OrderedDict[str, tuple[bytes, float]] = OrderedDict()

    def clear(self) -> None:
        self._keys.clear()

    def _prune(self, now: float) -> None:
        if len(self._keys) < MAX_SESSION_KEYS:
            return
        expired = [k for k, (_, exp) in self._keys.items() if exp <= now]
        for k in expired:
            self._keys.pop(k, None)
        while len(self._keys) >= MAX_SESSION_KEYS:
            self._keys.popitem(last=False)

    @staticmethod
    def get_static_key() -> bytes | None:
        """Static fallback key is only allowed in development when enforce_required is False and explicitly configured."""
        settings = get_settings()
        policy = _POLICY_STORE.get_policy()
        if settings.app_env != "development" or policy.enforce_required:
            return None
        material = (settings.aes_transport_key or "").strip()
        if not material:
            return None
        return hashlib.sha256(material.encode("utf-8")).digest()

    async def _store_key(self, key_id: str, key_bytes: bytes, ttl: int = SESSION_KEY_TTL_SECONDS) -> None:
        now = time.time()
        self._prune(now)
        self._keys[key_id] = (key_bytes, now + ttl)
        self._keys.move_to_end(key_id)

        redis_client = get_aes_redis()
        if redis_client is not None:
            try:
                await redis_client.setex(
                    f"{REDIS_SESSION_PREFIX}{key_id}",
                    ttl,
                    base64.b64encode(key_bytes).decode("ascii"),
                )
            except Exception as exc:
                logger.warning("Failed to persist AES session key %s to Redis: %s", key_id, exc)

    async def create_ecdh_session(self, client_pub_key_b64: str) -> dict[str, Any]:
        """Perform ECDH P-256 key agreement + RFC 5869 HKDF-SHA256 derivation off the event loop."""
        session_key, server_pub_bytes, salt = await asyncio.to_thread(_compute_ecdh_sync, client_pub_key_b64)
        key_id = f"k_{uuid.uuid4().hex[:20]}"
        await self._store_key(key_id, session_key, SESSION_KEY_TTL_SECONDS)

        return {
            "key_id": key_id,
            "mode": "ecdh",
            "algorithm": AES_ALGORITHM,
            "version": AES_VERSION,
            "server_pub_key": base64.b64encode(server_pub_bytes).decode("ascii"),
            "hkdf_salt": base64.b64encode(salt).decode("ascii"),
            "hkdf_info": HKDF_INFO.decode("ascii"),
            "expires_in": SESSION_KEY_TTL_SECONDS,
        }

    async def create_compat_session(self) -> dict[str, Any]:
        """Generate a random 256-bit session key for HTTP-LAN compat fallback clients."""
        session_key = os.urandom(32)
        key_id = f"k_{uuid.uuid4().hex[:20]}"
        await self._store_key(key_id, session_key, SESSION_KEY_TTL_SECONDS)
        return {
            "key_id": key_id,
            "mode": "compat",
            "algorithm": AES_ALGORITHM,
            "version": AES_VERSION,
            "session_key": base64.b64encode(session_key).decode("ascii"),
            "expires_in": SESSION_KEY_TTL_SECONDS,
        }

    async def resolve_key(self, key_id: str | None) -> tuple[bytes | None, str]:
        cleaned = (key_id or "").strip()
        if not cleaned or cleaned.lower() == "static":
            return self.get_static_key(), "static"

        if not _KEY_ID_RE.match(cleaned):
            return None, cleaned

        now = time.time()
        entry = self._keys.get(cleaned)
        if entry is not None:
            key_bytes, exp = entry
            if exp > now:
                self._keys.move_to_end(cleaned)
                return key_bytes, cleaned
            self._keys.pop(cleaned, None)

        redis_client = get_aes_redis()
        if redis_client is not None:
            redis_key = f"{REDIS_SESSION_PREFIX}{cleaned}"
            try:
                ttl_val: Any = None
                if hasattr(redis_client, "pipeline"):
                    pipe = redis_client.pipeline()
                    pipe.get(redis_key)
                    pipe.ttl(redis_key)
                    raw, ttl_val = await pipe.execute()
                else:
                    raw = await redis_client.get(redis_key)
                    if hasattr(redis_client, "ttl"):
                        ttl_val = await redis_client.ttl(redis_key)
                if raw:
                    decoded = base64.b64decode(raw)
                    if len(decoded) == 32:
                        if isinstance(ttl_val, int) and ttl_val > 0:
                            local_ttl = min(ttl_val, 300)
                        elif isinstance(ttl_val, int) and ttl_val == -2:
                            return None, cleaned
                        else:
                            local_ttl = 300
                        self._prune(now)
                        self._keys[cleaned] = (decoded, now + local_ttl)
                        self._keys.move_to_end(cleaned)
                        return decoded, cleaned
            except Exception as exc:
                logger.warning("Failed to read AES session key %s from Redis: %s", cleaned, exc)
        return None, cleaned


_POLICY_STORE = AesPolicyStore()
_SESSION_KEY_STORE = AesSessionKeyStore()


def get_aes_policy_store() -> AesPolicyStore:
    return _POLICY_STORE


def get_aes_session_key_store() -> AesSessionKeyStore:
    return _SESSION_KEY_STORE


async def _send_json_error(
    send: Any,
    status_code: int,
    code: str,
    message: str,
    request_id: str,
    accept_language: str | None = None,
) -> None:
    from app.core.i18n import reset_request_locale, resolve_locale, set_request_locale, translate_message

    locale = resolve_locale(accept_language)
    tok = set_request_locale(accept_language)
    try:
        localized_msg = translate_message(code, message)
    finally:
        reset_request_locale(tok)

    payload = json.dumps(
        {
            "code": code,
            "message": localized_msg,
            "data": None,
            "request_id": request_id,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(payload)).encode("ascii")),
                (b"content-language", locale.encode("ascii")),
                (b"x-request-id", request_id.encode("latin-1")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": payload, "more_body": False})


class AesTransportMiddleware:
    """Pure ASGI middleware implementing selective AES-256-GCM transport encryption with API whitelist."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        if method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        policy = await _POLICY_STORE.get_policy_async()
        path = str(scope.get("path", "/"))
        if not policy.enabled or is_whitelisted_path(path, policy):
            await self.app(scope, receive, send)
            return

        raw_headers: list[tuple[bytes, bytes]] = list(scope.get("headers") or [])
        header_map = {k.lower(): v for k, v in raw_headers}

        enc_hdr = header_map.get(b"x-tc-encrypted", b"").decode("latin-1").strip()
        accept_hdr = header_map.get(b"x-tc-accept-encrypted", b"").decode("latin-1").strip()
        key_id_hdr = header_map.get(b"x-tc-key-id", b"").decode("latin-1").strip()
        content_type = header_map.get(b"content-type", b"").decode("latin-1").lower().strip()
        accept_lang = header_map.get(b"accept-language", b"").decode("latin-1").strip() or None
        request_id = (
            header_map.get(b"x-request-id", b"").decode("latin-1").strip()
            or f"req_{uuid.uuid4().hex[:16]}"
        )

        req_was_encrypted = enc_hdr == AES_VERSION
        wants_enc_resp = req_was_encrypted or accept_hdr == AES_VERSION

        session_key: bytes | None = None
        resolved_key_id = "static"
        if req_was_encrypted or wants_enc_resp:
            session_key, resolved_key_id = await _SESSION_KEY_STORE.resolve_key(key_id_hdr or None)
            if session_key is None:
                await _send_json_error(
                    send,
                    428,
                    "AES_KEY_EXPIRED",
                    "AES 会话密钥已过期，请重新握手",
                    request_id,
                    accept_lang,
                )
                return

        downstream_scope = scope
        downstream_receive = receive

        if req_was_encrypted:
            assert session_key is not None
            chunks: list[bytes] = []
            total_size = 0
            while True:
                msg = await receive()
                if msg.get("type") != "http.request":
                    break
                chunk = msg.get("body", b"")
                if chunk:
                    total_size += len(chunk)
                    if total_size > MAX_ENCRYPTED_BODY_BYTES:
                        await _send_json_error(
                            send,
                            413,
                            "PAYLOAD_TOO_LARGE",
                            "加密请求体超过最大限制",
                            request_id,
                            accept_lang,
                        )
                        return
                    chunks.append(chunk)
                if not msg.get("more_body", False):
                    break

            raw_body = b"".join(chunks)
            if raw_body:
                try:
                    if len(raw_body) > _CRYPTO_THREAD_THRESHOLD_BYTES:
                        plaintext = await asyncio.to_thread(decrypt_json_envelope, raw_body, session_key)
                    else:
                        plaintext = decrypt_json_envelope(raw_body, session_key)
                except ValueError:
                    await _send_json_error(
                        send,
                        400,
                        "AES_DECRYPT_FAILED",
                        "AES-256-GCM 请求解密或完整性校验失败",
                        request_id,
                        accept_lang,
                    )
                    return
            else:
                plaintext = b""

            updated_headers = [
                (k, v)
                for k, v in raw_headers
                if k.lower() != b"content-length"
            ]
            updated_headers.append((b"content-length", str(len(plaintext)).encode("ascii")))
            if plaintext and b"content-type" not in header_map:
                updated_headers.append((b"content-type", b"application/json"))

            downstream_scope = {**scope, "headers": updated_headers}
            delivered = False

            async def _replay_receive() -> dict[str, Any]:
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": plaintext, "more_body": False}
                return await receive()

            downstream_receive = _replay_receive

        elif (
            policy.enforce_required
            and should_encrypt_path(path, policy)
            and (
                (method in ("POST", "PUT", "PATCH") and not content_type.startswith("multipart/"))
                or (method in ("GET", "DELETE") and not wants_enc_resp)
            )
        ):
            await _send_json_error(
                send,
                400,
                "AES_ENCRYPTION_REQUIRED",
                "该敏感接口要求使用 AES-256-GCM 加密传输",
                request_id,
                accept_lang,
            )
            return

        if not wants_enc_resp or session_key is None:
            await self.app(downstream_scope, downstream_receive, send)
            return

        # Intercept JSON responses to wrap into AES-256-GCM envelope; stream non-JSON & oversized untouched.
        start_message: dict[str, Any] | None = None
        should_encrypt_resp = False
        body_chunks: list[bytes] = []
        buffered_bytes = 0

        async def _encrypting_send(message: dict[str, Any]) -> None:
            nonlocal start_message, should_encrypt_resp, buffered_bytes
            msg_type = message.get("type")
            if msg_type == "http.response.start":
                status_code = int(message.get("status", 200))
                resp_headers = list(message.get("headers") or [])
                ctype = ""
                for hdr_k, hdr_v in resp_headers:
                    if hdr_k.lower() == b"content-type":
                        ctype = hdr_v.decode("latin-1").lower()
                        break
                should_encrypt_resp = (
                    method != "HEAD"
                    and status_code >= 200
                    and status_code not in (204, 304, 428)
                    and ctype.startswith("application/json")
                )
                if should_encrypt_resp:
                    start_message = message
                    return
                await send(message)
                return

            if msg_type == "http.response.body" and should_encrypt_resp:
                resp_chunk = message.get("body", b"") or b""
                more_body = bool(message.get("more_body", False))
                buffered_bytes += len(resp_chunk)
                if buffered_bytes > MAX_ENCRYPTED_BODY_BYTES:
                    # Exceeded safe buffering ceiling: flush plaintext without unbounded memory growth
                    should_encrypt_resp = False
                    assert start_message is not None
                    await send(start_message)
                    for prev in body_chunks:
                        if prev:
                            await send({"type": "http.response.body", "body": prev, "more_body": True})
                    body_chunks.clear()
                    await send({"type": "http.response.body", "body": resp_chunk, "more_body": more_body})
                    return

                body_chunks.append(resp_chunk)
                if more_body:
                    return
                assert start_message is not None
                assert session_key is not None
                raw_resp = b"".join(body_chunks)
                body_chunks.clear()
                if len(raw_resp) > _CRYPTO_THREAD_THRESHOLD_BYTES:
                    encrypted_body = await asyncio.to_thread(encrypt_json_envelope, raw_resp, session_key)
                else:
                    encrypted_body = encrypt_json_envelope(raw_resp, session_key)
                filtered_headers = [
                    (hk, hv)
                    for hk, hv in (start_message.get("headers") or [])
                    if hk.lower() not in (b"content-length", b"x-tc-encrypted", b"x-tc-key-id")
                ]
                filtered_headers.extend(
                    [
                        (b"content-length", str(len(encrypted_body)).encode("ascii")),
                        (b"x-tc-encrypted", AES_VERSION.encode("ascii")),
                        (b"x-tc-key-id", resolved_key_id.encode("latin-1")),
                    ]
                )
                await send({**start_message, "headers": filtered_headers})
                await send(
                    {
                        "type": "http.response.body",
                        "body": encrypted_body,
                        "more_body": False,
                    }
                )
                return

            await send(message)

        await self.app(downstream_scope, downstream_receive, _encrypting_send)
