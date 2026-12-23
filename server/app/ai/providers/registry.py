import re

from app.ai.providers.anthropic import AnthropicProvider
from app.ai.providers.base import BaseLLMProvider, ProviderPreset
from app.ai.providers.dify_provider import DifyProvider
from app.ai.providers.gemini import GeminiProvider
from app.ai.providers.openai_compat import OpenAICompatibleProvider

PROVIDER_PRESETS: list[ProviderPreset] = [
    ProviderPreset(
        key="anthropic",
        label="Anthropic Claude",
        protocol="anthropic_messages",
        default_base_url="https://api.anthropic.com/v1",
        default_model="claude-sonnet-5-5",
        recommended_models=["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"],
        requires_api_key=True,
        supports_vision=True,
        supports_thinking_control=True,
        hint="原生 Anthropic /v1/messages 协议，Claude 5.5 系列不传 temperature/top_p/top_k",
        badge_color="#D97706",
        label_en="Anthropic Claude",
        hint_en="Native Anthropic /v1/messages protocol (Claude 5.5 series omits temperature/top_p/top_k)",
    ),
    ProviderPreset(
        key="qwen",
        label="通义千问 Qwen",
        protocol="openai_compatible",
        default_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        default_model="qwen-flash",
        recommended_models=["qwen-flash", "qwen-plus", "qwen-max", "qwen-vl-max"],
        requires_api_key=True,
        supports_vision=True,
        supports_thinking_control=True,
        hint="阿里云百炼 OpenAI 兼容接口（qwen-flash / qwen-vl-max），中文 OCR 与中小学试卷手写识别友好",
        badge_color="#6366F1",
        label_en="Alibaba Qwen",
        hint_en="DashScope OpenAI-compatible API (qwen-flash / qwen-vl-max), strong CJK handwriting OCR",
    ),
    ProviderPreset(
        key="gemini",
        label="Google Gemini",
        protocol="gemini_generate_content",
        default_base_url="https://generativelanguage.googleapis.com/v1beta",
        default_model="gemini-3.8-flash",
        recommended_models=["gemini-3.8-flash"],
        requires_api_key=True,
        supports_vision=True,
        supports_thinking_control=True,
        hint="原生 Google Gemini v1beta generateContent 协议（gemini-3.8-flash）",
        badge_color="#0EA5E9",
        label_en="Google Gemini",
        hint_en="Native Google Gemini v1beta generateContent API (gemini-3.8-flash)",
    ),
    ProviderPreset(
        key="deepseek",
        label="DeepSeek",
        protocol="openai_compatible",
        default_base_url="https://api.deepseek.com/v1",
        default_model="deepseek-flash",
        recommended_models=["deepseek-flash"],
        requires_api_key=True,
        supports_vision=True,
        supports_thinking_control=True,
        hint="DeepSeek V4.1-Flash（deepseek-flash），走 /v1/chat/completions 且默认不开启思考模式",
        badge_color="#2563EB",
        label_en="DeepSeek",
        hint_en="DeepSeek V4.1-Flash (deepseek-flash) via /v1/chat/completions with thinking off by default",
    ),
    ProviderPreset(
        key="openai",
        label="OpenAI",
        protocol="openai_compatible",
        default_base_url="https://api.openai.com/v1",
        default_model="gpt-5",
        recommended_models=["gpt-5"],
        requires_api_key=True,
        supports_vision=True,
        supports_thinking_control=True,
        hint="OpenAI GPT-5，使用 max_completion_tokens + verbosity + reasoning_effort 参数规范",
        badge_color="#10B981",
        label_en="OpenAI",
        hint_en="OpenAI GPT-5 with max_completion_tokens, verbosity, and reasoning_effort parameters",
    ),
    ProviderPreset(
        key="ollama",
        label="本地 Ollama",
        protocol="openai_compatible",
        default_base_url="http://127.0.0.1:11434/v1",
        default_model="qwen2.5vl",
        recommended_models=["qwen2.5vl", "qwen3:8b", "phi:2.7b", "gemma:2b"],
        requires_api_key=False,
        supports_vision=True,
        supports_thinking_control=True,
        hint="本地部署数据不出校/不出内网；Docker 内访问宿主机请用 http://host.docker.internal:11434/v1",
        badge_color="#475569",
        label_en="Local Ollama",
        hint_en="On-premise local inference; from Docker use http://host.docker.internal:11434/v1",
    ),
]

PRESET_BY_KEY: dict[str, ProviderPreset] = {p.key: p for p in PROVIDER_PRESETS}


def infer_vendor_from_model(model_or_provider: str | None) -> str:
    """Infer canonical vendor key from model name or provider slug."""
    raw = (model_or_provider or "").strip().lower().replace("_", "-")
    if not raw:
        return "openai_compatible"
    if raw in PRESET_BY_KEY:
        return raw
    if "claude" in raw or "anthropic" in raw:
        return "anthropic"
    if "qwen" in raw or "tongyi" in raw or "通义" in raw:
        return "qwen"
    if "gemini" in raw:
        return "gemini"
    if "deepseek" in raw or "deep-seek" in raw:
        return "deepseek"
    if re.search(r"\bgpt[-_]?\d|chatgpt|^o[1349](-|$)", raw) or "openai" in raw:
        return "openai"
    if any(k in raw for k in ("ollama", "llama", "mistral", "phi-")):
        return "ollama"
    return "openai_compatible"


def get_provider_adapter(provider_type: str) -> BaseLLMProvider:
    key = (provider_type or "").strip().lower()
    if key == "anthropic":
        return AnthropicProvider()
    if key == "gemini":
        return GeminiProvider()
    if key == "dify":
        return DifyProvider()
    return OpenAICompatibleProvider()


def provider_supports_vision(provider: object) -> bool:
    """Determine whether an AIProvider row/object supports image vision inputs (handles dict & list capabilities)."""
    p_type = str(getattr(provider, "provider_type", "") or "").strip().lower()
    if p_type == "dify":
        return False
    caps = getattr(provider, "capabilities", None)
    if isinstance(caps, dict):
        for key in ("vision", "multimodal", "image"):
            if key in caps:
                return bool(caps[key])
        return True
    if isinstance(caps, list) and len(caps) > 0:
        return any(str(c).strip().lower() in ("vision", "multimodal", "image") for c in caps)
    return True
