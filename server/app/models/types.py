"""Column types shared by ORM models."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.core.crypto import decrypt_secret, encrypt_field


class EncryptedText(TypeDecorator):
    """Text stored AES-GCM encrypted at rest; rows written before the migration read back unchanged.

    Ciphertext is randomised, so these columns cannot be filtered or ordered in SQL.
    """

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None or value == "":
            return value
        return encrypt_field(str(value))

    def process_result_value(self, value: Any, dialect: Any) -> str | None:
        if value is None or value == "":
            return value
        return decrypt_secret(value)
