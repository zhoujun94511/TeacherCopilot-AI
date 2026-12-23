import asyncio
import inspect
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.ai.prompt_isolation import validate_and_sanitize_messages
from app.ai.providers.base import BaseLLMProvider, ProviderConfig
from app.core.http_pool import get_shared_http_client


class AnthropicProvider(BaseLLMProvider):
    """Native Anthropic Messages API adapter (/v1/messages) for Claude 5.5 series."""

    ANTHROPIC_VERSION = "2023-06-01"

    @staticmethod
    def normalize_messages_url(base_url: str) -> str:
        u = base_url.strip().rstrip("/")
        if u.endswith("/messages"):
            return u
        if u.endswith("/v1"):
            return f"{u}/messages"
        return f"{u}/v1/messages"

    def build_request(
        self,
        config: ProviderConfig,
        messages: list[dict[str, Any]],
        *,
        already_sanitized: bool = False,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        url = self.normalize_messages_url(config.base_url)
        headers = {
            "Content-Type": "application/json",
            "x-api-key": config.api_key,
            "anthropic-version": self.ANTHROPIC_VERSION,
        }
        safe_messages = messages if already_sanitized else validate_and_sanitize_messages(messages)
        system_parts: list[str] = []
        converted: list[dict[str, Any]] = []
        for msg in safe_messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role == "system":
                system_parts.append(str(content))
            else:
                if isinstance(content, list):
                    blocks: list[dict[str, Any]] = []
                    for part in content:
                        if not isinstance(part, dict):
                            continue
                        if part.get("type") == "image_url":
                            url_str = str((part.get("image_url") or {}).get("url", ""))
                            if url_str.startswith("data:") and ";base64," in url_str:
                                header_part, b64_data = url_str.split(";base64,", 1)
                                media_type = header_part[5:] or "image/jpeg"
                                blocks.append(
                                    {
                                        "type": "image",
                                        "source": {
                                            "type": "base64",
                                            "media_type": media_type,
                                            "data": b64_data,
                                        },
                                    }
                                )
                        elif part.get("type") == "text":
                            blocks.append({"type": "text", "text": str(part.get("text", ""))})
                    converted.append({"role": "assistant" if role == "assistant" else "user", "content": blocks or ""})
                else:
                    converted.append({"role": "assistant" if role == "assistant" else "user", "content": content})

        model = config.model_name.strip() or "claude-sonnet-5-5"
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": config.max_tokens if config.max_tokens > 0 else 4096,
            "messages": converted or [{"role": "user", "content": ""}],
        }
        # Claude 5.x rejects temperature / top_p / top_k sampling parameters.
        if not model.startswith(("claude-opus-5", "claude-sonnet-5", "claude-haiku-5", "claude-fable-5")):
            body["temperature"] = config.temperature
        if system_parts:
            body["system"] = "\n\n".join(system_parts)
        return url, headers, body

    async def stream_chat_completion(
        self,
        config: ProviderConfig,
        messages: list[dict[str, Any]],
    ) -> AsyncIterator[str]:
        if not config.stream or not inspect.isfunction(getattr(type(self), "chat_completion", None)):
            async for piece in super().stream_chat_completion(config, messages):
                yield piece
            return
        safe_messages = await asyncio.to_thread(validate_and_sanitize_messages, messages)
        url, headers, body = self.build_request(config, safe_messages, already_sanitized=True)
        body["stream"] = True
        timeout = httpx.Timeout(connect=15.0, read=config.idle_timeout_sec, write=30.0, pool=15.0)
        client = get_shared_http_client()
        async with client.stream("POST", url, headers=headers, json=body, timeout=timeout) as resp:
            resp.raise_for_status()
            ctype = (resp.headers.get("content-type") or "").lower()
            if "application/json" in ctype and "text/event-stream" not in ctype:
                raw = await resp.aread()
                full_text = self.extract_text(json.loads(raw.decode("utf-8")))
                if full_text:
                    yield full_text
                return
            async for raw_line in resp.aiter_lines():
                line = raw_line.strip()
                if not line or line.startswith(":") or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if not data_str or data_str == "[DONE]":
                    break
                try:
                    evt = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                if not isinstance(evt, dict):
                    continue
                evt_type = evt.get("type")
                if evt_type == "error" or evt.get("error"):
                    err = evt.get("error") or evt
                    msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                    raise ValueError(f"AI provider error: {msg}")
                if evt_type == "message_stop":
                    break
                if evt_type == "content_block_delta":
                    delta = evt.get("delta")
                    if isinstance(delta, dict) and delta.get("type") == "text_delta":
                        piece = delta.get("text")
                        if isinstance(piece, str) and piece:
                            yield piece

    @staticmethod
    def extract_text(response_json: dict[str, Any]) -> str:
        blocks = response_json.get("content") or []
        texts = [str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
        return "".join(texts)
