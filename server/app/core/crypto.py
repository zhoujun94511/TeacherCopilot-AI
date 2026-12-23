"""Authenticated symmetric encryption helpers for stored secrets (e.g. AI provider API keys)."""

from __future__ import annotations

import base64
import hashlib
import os
from typing import Final

from app.core.config import get_settings

_GCM_PREFIX: Final[str] = "enc:v1:"
_FERNET_PREFIX: Final[str] = "enc:fernet:v1:"
_NONCE_LEN: Final[int] = 12
_TAG_LEN: Final[int] = 16


def _derive_key_bytes() -> bytes:
    settings = get_settings()
    material = (settings.app_encryption_key or "").strip() or settings.jwt_secret_key
    return hashlib.sha256(material.encode("utf-8")).digest()


def _iter_decryption_keys() -> list[bytes]:
    settings = get_settings()
    primary = _derive_key_bytes()
    keys: list[bytes] = [primary]
    seen = {primary}
    raw_fallbacks = getattr(settings, "app_encryption_fallback_keys", "") or ""
    for item in raw_fallbacks.split(","):
        mat = item.strip()
        if not mat:
            continue
        derived = hashlib.sha256(mat.encode("utf-8")).digest()
        if derived not in seen:
            seen.add(derived)
            keys.append(derived)
    return keys


def encrypt_secret(plaintext: str | None) -> str:
    """Encrypt a non-empty secret string; returns prefixed ciphertext or empty string."""
    raw = (plaintext or "").strip()
    if not raw:
        return ""
    if raw.startswith((_GCM_PREFIX, _FERNET_PREFIX)):
        return raw
    return encrypt_field(raw)


def encrypt_field(raw: str) -> str:
    """Encrypt unconditionally (user text that merely looks like ciphertext is still encrypted)."""
    key = _derive_key_bytes()
    try:
        from Crypto.Cipher import AES

        nonce = os.urandom(_NONCE_LEN)
        cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
        ciphertext, tag = cipher.encrypt_and_digest(raw.encode("utf-8"))
        token = base64.urlsafe_b64encode(nonce + tag + ciphertext).decode("ascii")
        return f"{_GCM_PREFIX}{token}"
    except ImportError:
        from cryptography.fernet import Fernet

        fernet_key = base64.urlsafe_b64encode(key)
        token = Fernet(fernet_key).encrypt(raw.encode("utf-8")).decode("ascii")
        return f"{_FERNET_PREFIX}{token}"


def decrypt_secret(value: str | None) -> str:
    """Decrypt a stored secret using primary or fallback keys; passes through legacy unprefixed plaintext."""
    if not value:
        return ""
    stored = value.strip()
    if not stored:
        return ""

    if stored.startswith(_GCM_PREFIX):
        from Crypto.Cipher import AES

        payload = base64.urlsafe_b64decode(stored[len(_GCM_PREFIX) :].encode("ascii"))
        if len(payload) < _NONCE_LEN + _TAG_LEN:
            raise ValueError("Corrupted encrypted secret payload")
        nonce = payload[:_NONCE_LEN]
        tag = payload[_NONCE_LEN : _NONCE_LEN + _TAG_LEN]
        ciphertext = payload[_NONCE_LEN + _TAG_LEN :]
        last_exc: Exception | None = None
        for key in _iter_decryption_keys():
            try:
                cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
                return cipher.decrypt_and_verify(ciphertext, tag).decode("utf-8").strip()
            except Exception as exc:
                last_exc = exc
        raise ValueError("Failed to decrypt stored secret with primary or fallback keys") from last_exc

    if stored.startswith(_FERNET_PREFIX):
        from cryptography.fernet import Fernet

        token_bytes = stored[len(_FERNET_PREFIX) :].encode("ascii")
        last_exc = None
        for key in _iter_decryption_keys():
            try:
                fernet_key = base64.urlsafe_b64encode(key)
                return Fernet(fernet_key).decrypt(token_bytes).decode("utf-8").strip()
            except Exception as exc:
                last_exc = exc
        raise ValueError("Failed to decrypt Fernet secret with primary or fallback keys") from last_exc

    # Legacy plaintext row compatibility
    return stored
