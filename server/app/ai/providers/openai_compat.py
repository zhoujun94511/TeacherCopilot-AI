import asyncio
import inspect
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.ai.prompt_isolation import validate_and_sanitize_messages
from app.ai.providers.base import BaseLLMProvider, ProviderConfig
from app.core.http_pool import get_shared_http_client


class OpenAICompatibleProvider(BaseLLMProvider):
    """Adapter for OpenAI GPT-5, DeepSeek V4.1-Flash (deepseek-flash), Qwen (qwen-flash), and Ollama."""

    @staticmethod
    def normalize_chat_url(base_url: str) -> str:
        u = base_url.strip().rstrip("/")
        if u.endswith("/chat/completions"):
            return u
        return f"{u}/chat/completions"

    def build_request(
        self,
        config: ProviderConfig,
        messages: list[dict[str, Any]],
        *,
        already_sanitized: bool = False,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        url = self.normalize_chat_url(config.base_url)
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if config.api_key:
            headers["Authorization"] = f"Bearer {config.api_key}"

        model = config.model_name.strip()
        is_gpt5 = "gpt-5" in model.lower()
        safe_messages = messages if already_sanitized else validate_and_sanitize_messages(messages)

        body: dict[str, Any] = {
            "model": model,
            "messages": safe_messages,
            "stream": False,
        }
        if is_gpt5:
            # GPT-5 requires max_completion_tokens + verbosity + reasoning_effort (no legacy max_tokens/temperature).
            body["max_completion_tokens"] = config.max_tokens if config.max_tokens > 0 else 4096
            body["verbosity"] = "low"
            body["reasoning_effort"] = "low"
        else:
            body["temperature"] = config.temperature
            if config.max_tokens > 0:
                body["max_tokens"] = config.max_tokens

        if config.thinking_mode == "suppress" and config.provider_type in ("qwen", "deepseek", "ollama"):
            body["enable_thinking"] = False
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
                if not line or line.startswith(":"):
                    continue
                if not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if not data_str or data_str == "[DONE]":
                    break
                try:
                    chunk_obj = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                if not isinstance(chunk_obj, dict):
                    continue
                if chunk_obj.get("error"):
                    err = chunk_obj["error"]
                    msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                    raise ValueError(f"AI provider error: {msg}")
                choices = chunk_obj.get("choices")
                if not isinstance(choices, list) or not choices:
                    continue
                first = choices[0]
                if not isinstance(first, dict):
                    continue
                delta = first.get("delta")
                if isinstance(delta, dict):
                    content = delta.get("content")
                    if isinstance(content, str) and content:
                        yield content
                    elif isinstance(content, list):
                        text_piece = "".join(
                            str(p.get("text", ""))
                            for p in content
                            if isinstance(p, dict) and p.get("text")
                        )
                        if text_piece:
                            yield text_piece

    @staticmethod
    def extract_text(response_json: dict[str, Any]) -> str:
        if not isinstance(response_json, dict):
            raise ValueError("AI provider returned non-object response")
        if response_json.get("error"):
            err = response_json["error"]
            msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
            raise ValueError(f"AI provider error: {msg}")
        choices = response_json.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ValueError("AI provider response missing non-empty choices")
        first = choices[0]
        if not isinstance(first, dict):
            raise ValueError("AI provider response choice is malformed")
        message = first.get("message")
        if not isinstance(message, dict):
            raise ValueError("AI provider response missing message object")
        content = message.get("content")
        if content is None:
            return ""
        if isinstance(content, list):
            parts = [
                str(p.get("text", ""))
                for p in content
                if isinstance(p, dict) and p.get("text") is not None
            ]
            return "".join(parts)
        return str(content)
