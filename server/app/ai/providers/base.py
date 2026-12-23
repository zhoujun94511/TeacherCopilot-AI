import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.ai.prompt_isolation import validate_and_sanitize_messages
from app.core.http_pool import get_shared_http_client


@dataclass(frozen=True)
class ProviderConfig:
    provider_type: str  # anthropic | qwen | gemini | deepseek | openai | ollama | openai_compatible | dify
    base_url: str
    api_key: str
    model_name: str
    temperature: float = 0.1
    max_tokens: int = 0
    stream: bool = True
    thinking_mode: str = "default"  # default | limited | suppress
    reasoning_limit: int = 15000
    idle_timeout_sec: float = 150.0


@dataclass(frozen=True)
class ProviderPreset:
    key: str
    label: str
    protocol: str  # openai_compatible | anthropic_messages | gemini_generate_content
    default_base_url: str
    default_model: str
    recommended_models: list[str]
    requires_api_key: bool
    supports_vision: bool
    supports_thinking_control: bool
    hint: str
    badge_color: str = field(default="#165DFF")
    label_en: str = ""
    hint_en: str = ""

    def to_dict(self, locale: str = "zh-CN") -> dict[str, Any]:
        is_en = locale == "en-US"
        return {
            "key": self.key,
            "label": (self.label_en or self.label) if is_en else self.label,
            "protocol": self.protocol,
            "default_base_url": self.default_base_url,
            "default_model": self.default_model,
            "recommended_models": self.recommended_models,
            "requires_api_key": self.requires_api_key,
            "supports_vision": self.supports_vision,
            "supports_thinking_control": self.supports_thinking_control,
            "hint": (self.hint_en or self.hint) if is_en else self.hint,
            "badge_color": self.badge_color,
        }


class BaseLLMProvider(ABC):
    """Protocol-specific adapter contract for all third-party & local LLM vendors."""

    @abstractmethod
    def build_request(
        self,
        config: ProviderConfig,
        messages: list[dict[str, Any]],
        *,
        already_sanitized: bool = False,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        """Return (url, headers, json_body) ready for HTTP execution."""

    @staticmethod
    @abstractmethod
    def extract_text(response_json: dict[str, Any]) -> str:
        """Extract assistant text content from vendor-specific response JSON."""

    async def chat_completion(
        self,
        config: ProviderConfig,
        messages: list[dict[str, Any]],
    ) -> str:
        safe_messages = await asyncio.to_thread(validate_and_sanitize_messages, messages)
        url, headers, body = self.build_request(config, safe_messages, already_sanitized=True)
        timeout = httpx.Timeout(connect=15.0, read=config.idle_timeout_sec, write=30.0, pool=15.0)
        client = get_shared_http_client()
        resp = await client.post(url, headers=headers, json=body, timeout=timeout)
        resp.raise_for_status()
        return self.extract_text(resp.json())

    async def stream_chat_completion(
        self,
        config: ProviderConfig,
        messages: list[dict[str, Any]],
    ) -> AsyncIterator[str]:
        """Default streaming fallback for non-streaming vendors: chunk completed reply."""
        full_reply = await self.chat_completion(config, messages)
        step = 24
        for i in range(0, len(full_reply), step):
            yield full_reply[i : i + step]
