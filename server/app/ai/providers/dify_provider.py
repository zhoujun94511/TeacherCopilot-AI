import asyncio
import inspect
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.ai.prompt_isolation import validate_and_sanitize_messages
from app.ai.providers.base import BaseLLMProvider, ProviderConfig
from app.core.http_pool import get_shared_http_client


class DifyProvider(BaseLLMProvider):
    """Optional Dify Workflow / Chat App adapter (decoupled from core business DB)."""

    def build_request(
        self,
        config: ProviderConfig,
        messages: list[dict[str, Any]],
        *,
        already_sanitized: bool = False,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        base = config.base_url.rstrip("/")
        url = f"{base}/chat-messages" if not base.endswith("/chat-messages") else base
        headers = {
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json",
        }
        safe_messages = messages if already_sanitized else validate_and_sanitize_messages(messages)
        system_parts: list[str] = []
        history_lines: list[str] = []
        latest_user = ""
        last_user_idx = -1
        for idx, msg in enumerate(safe_messages):
            raw = msg.get("content", "")
            if isinstance(raw, list):
                if any(isinstance(p, dict) and p.get("type") == "image_url" for p in raw):
                    raise ValueError(
                        "Dify 供应商暂不支持图片视觉批改，请切换至支持多模态视觉的供应商（如 Qwen / GPT / Gemini / Claude）"
                    )
            if msg.get("role") == "user":
                last_user_idx = idx

        for idx, msg in enumerate(safe_messages):
            role = msg.get("role", "")
            raw = msg.get("content", "")
            if isinstance(raw, list):
                text = "\n".join(
                    str(p.get("text", ""))
                    for p in raw
                    if isinstance(p, dict) and p.get("type") == "text" and p.get("text")
                )
            else:
                text = str(raw or "")
            if not text.strip():
                continue
            if role == "system":
                system_parts.append(text.strip())
            elif idx == last_user_idx:
                latest_user = text.strip()
            elif role in ("user", "assistant"):
                label = "教师" if role == "user" else "助手"
                history_lines.append(f"{label}: {text.strip()}")

        system_text = "\n\n".join(system_parts)
        inputs: dict[str, Any] = {"model": config.model_name}
        if system_text:
            inputs["system_prompt"] = system_text

        query_sections: list[str] = []
        if system_text:
            query_sections.append(f"[系统设定与班级上下文]\n{system_text}")
        if history_lines:
            query_sections.append("[历史对话]\n" + "\n".join(history_lines[-10:]))
        query_sections.append(latest_user or "请协助处理教学任务")

        body: dict[str, Any] = {
            "inputs": inputs,
            "query": "\n\n".join(query_sections),
            "response_mode": "blocking",
            "user": "teacher-copilot-user",
        }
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
        body["response_mode"] = "streaming"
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
                evt_name = evt.get("event")
                if evt_name == "error" or evt.get("error"):
                    msg = str(evt.get("message") or evt.get("error") or "Dify stream error")
                    raise ValueError(f"AI provider error: {msg}")
                if evt_name == "message_end":
                    break
                if evt_name in ("message", "agent_message"):
                    piece = evt.get("answer")
                    if isinstance(piece, str) and piece:
                        yield piece

    @staticmethod
    def extract_text(response_json: dict[str, Any]) -> str:
        if "answer" in response_json and isinstance(response_json["answer"], str):
            return response_json["answer"]
        data = response_json.get("data")
        if isinstance(data, dict):
            outputs = data.get("outputs")
            if isinstance(outputs, dict):
                for key in ("text", "answer", "result"):
                    if isinstance(outputs.get(key), str):
                        return outputs[key]
        return ""
