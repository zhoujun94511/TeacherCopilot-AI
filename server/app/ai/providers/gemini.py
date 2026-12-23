import asyncio
import inspect
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.ai.prompt_isolation import validate_and_sanitize_messages
from app.ai.providers.base import BaseLLMProvider, ProviderConfig
from app.core.http_pool import get_shared_http_client


class GeminiProvider(BaseLLMProvider):
    """Native Google Gemini GenerateContent v1beta API adapter (gemini-3.8-flash)."""

    @staticmethod
    def build_endpoint(base_url: str, model_name: str) -> str:
        u = base_url.strip().rstrip("/")
        if ":generateContent" in u:
            return u
        model = (model_name.strip() or "gemini-3.8-flash").removeprefix("models/")
        return f"{u}/models/{model}:generateContent"

    def build_request(
        self,
        config: ProviderConfig,
        messages: list[dict[str, Any]],
        *,
        already_sanitized: bool = False,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        url = self.build_endpoint(config.base_url, config.model_name)
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": config.api_key,
        }
        safe_messages = messages if already_sanitized else validate_and_sanitize_messages(messages)
        system_texts: list[str] = []
        contents: list[dict[str, Any]] = []
        for msg in safe_messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role == "system":
                system_texts.append(str(content))
            else:
                parts: list[dict[str, Any]] = []
                if isinstance(content, list):
                    for part in content:
                        if isinstance(part, dict) and part.get("type") == "image_url":
                            url_str = str((part.get("image_url") or {}).get("url", ""))
                            if url_str.startswith("data:") and ";base64," in url_str:
                                header_part, b64_data = url_str.split(";base64,", 1)
                                mime_type = header_part[5:] or "image/jpeg"
                                parts.append({"inlineData": {"mimeType": mime_type, "data": b64_data}})
                        elif isinstance(part, dict) and part.get("type") == "text":
                            parts.append({"text": str(part.get("text", ""))})
                else:
                    parts.append({"text": str(content)})
                contents.append(
                    {
                        "role": "model" if role == "assistant" else "user",
                        "parts": parts or [{"text": ""}],
                    }
                )

        gen_cfg: dict[str, Any] = {"temperature": config.temperature}
        if config.max_tokens > 0:
            gen_cfg["maxOutputTokens"] = config.max_tokens

        body: dict[str, Any] = {
            "contents": contents or [{"role": "user", "parts": [{"text": ""}]}],
            "generationConfig": gen_cfg,
        }
        if system_texts:
            body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_texts)}]}
        return url, headers, body

    @staticmethod
    def build_stream_endpoint(base_url: str, model_name: str) -> str:
        endpoint = GeminiProvider.build_endpoint(base_url, model_name)
        if ":streamGenerateContent" not in endpoint:
            endpoint = endpoint.replace(":generateContent", ":streamGenerateContent", 1)
        if "alt=sse" not in endpoint:
            sep = "&" if "?" in endpoint else "?"
            endpoint = f"{endpoint}{sep}alt=sse"
        return endpoint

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
        _, headers, body = self.build_request(config, safe_messages, already_sanitized=True)
        url = self.build_stream_endpoint(config.base_url, config.model_name)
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
                    chunk_obj = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                if not isinstance(chunk_obj, dict):
                    continue
                if chunk_obj.get("error"):
                    err = chunk_obj["error"]
                    msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                    raise ValueError(f"AI provider error: {msg}")
                piece = self.extract_text(chunk_obj)
                if piece:
                    yield piece

    @staticmethod
    def extract_text(response_json: dict[str, Any]) -> str:
        candidates = response_json.get("candidates") or []
        if not candidates:
            return ""
        parts = (candidates[0].get("content") or {}).get("parts") or []
        return "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict) and "text" in p)
