"""Shared AI provider URL SSRF guard and safe model parameter parsers."""

from __future__ import annotations

import asyncio
import ipaddress
import math
import os
import socket
from typing import Any
from urllib.parse import urlparse

from app.core.config import get_settings
from app.core.exceptions import AppError

_BLOCKED_METADATA_HOSTS = frozenset({"metadata.google.internal", "169.254.169.254"})
_INTERNAL_SERVICE_HOSTS = frozenset(
    {
        "postgres",
        "postgresql",
        "redis",
        "minio",
        "ocr",
        "asr",
        "nginx",
        "backend",
        "worker",
        "celery",
        "api",
        "db",
        "web",
    }
)
_OLLAMA_ALLOWED_LOCAL_HOSTS = frozenset({"localhost", "host.docker.internal"})


def parse_safe_temperature(params: dict[str, Any] | None, default: float = 0.3) -> float:
    """Safely coerce provider temperature parameter into a finite [0.0, 2.0] float."""
    raw = (params or {}).get("temperature", default)
    if raw is None or isinstance(raw, bool):
        return default
    try:
        val = float(raw)
        if not math.isfinite(val):
            return default
        return max(0.0, min(2.0, val))
    except (TypeError, ValueError):
        return default


def _is_test_dns_bypass() -> bool:
    settings = get_settings()
    return settings.app_env == "test" or bool(os.environ.get("PYTEST_CURRENT_TEST"))


async def validate_provider_base_url(
    raw_url: str,
    provider_type: str,
    *,
    strict_dns: bool | None = None,
) -> str:
    """Validate AI provider base_url against SSRF, cloud metadata, internal Docker services, and DNS rebinding."""
    url = (raw_url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise AppError("VALIDATION_ERROR", "服务地址 (base_url) 必须为合法的 http/https URL", status_code=422)

    host = parsed.hostname.rstrip(".").lower()
    if host in _BLOCKED_METADATA_HOSTS:
        raise AppError("VALIDATION_ERROR", "禁止配置云元数据地址作为 AI 服务地址", status_code=422)

    # Always block internal Docker/cluster service hostnames even for Ollama
    if host in _INTERNAL_SERVICE_HOSTS:
        raise AppError("VALIDATION_ERROR", "禁止配置内部基础设施服务地址作为 AI 服务地址", status_code=422)

    try:
        ip = ipaddress.ip_address(host)
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if str(ip) in _BLOCKED_METADATA_HOSTS:
            raise AppError("VALIDATION_ERROR", "禁止配置云元数据地址作为 AI 服务地址", status_code=422)
        if (
            ip.is_link_local
            or ip.is_multicast
            or ip.is_unspecified
            or (ip.is_reserved and not (ip.is_loopback and provider_type == "ollama"))
        ):
            raise AppError("VALIDATION_ERROR", "禁止配置链路本地或保留网段地址", status_code=422)
        if ip.is_loopback:
            if provider_type != "ollama":
                raise AppError("VALIDATION_ERROR", "仅本地 Ollama 供应商允许配置回环地址", status_code=422)
            return url
        if ip.is_private:
            raise AppError("VALIDATION_ERROR", "禁止配置内网私网 IP 作为 AI 服务地址", status_code=422)
        return url
    except ValueError:
        pass

    is_ollama_local = provider_type == "ollama" and host in _OLLAMA_ALLOWED_LOCAL_HOSTS
    if host in _OLLAMA_ALLOWED_LOCAL_HOSTS and provider_type != "ollama":
        raise AppError(
            "VALIDATION_ERROR",
            "仅本地 Ollama 供应商允许配置内部服务或 localhost 地址",
            status_code=422,
        )
    if not is_ollama_local and host.endswith((".local", ".internal")):
        raise AppError(
            "VALIDATION_ERROR",
            "禁止配置内部域名作为 AI 服务地址",
            status_code=422,
        )

    enforce_dns = (not _is_test_dns_bypass()) if strict_dns is None else bool(strict_dns)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        loop = asyncio.get_running_loop()
        addr_infos = await asyncio.wait_for(
            loop.getaddrinfo(host, port, type=socket.SOCK_STREAM),
            timeout=3.0,
        )
    except (OSError, TimeoutError) as exc:
        if enforce_dns:
            raise AppError(
                "VALIDATION_ERROR",
                "无法解析 AI 服务地址域名，请检查网络或服务地址",
                status_code=400,
            ) from exc
        addr_infos = []

    if enforce_dns and not addr_infos:
        raise AppError(
            "VALIDATION_ERROR",
            "无法解析 AI 服务地址域名，请检查网络或服务地址",
            status_code=400,
        )

    for info in addr_infos:
        raw_ip = info[4][0]
        try:
            resolved_ip = ipaddress.ip_address(raw_ip)
        except ValueError:
            continue
        resolved_ip = getattr(resolved_ip, "ipv4_mapped", None) or resolved_ip
        if str(resolved_ip) in _BLOCKED_METADATA_HOSTS or (
            resolved_ip.is_link_local
            or resolved_ip.is_multicast
            or resolved_ip.is_unspecified
            or (resolved_ip.is_reserved and not (resolved_ip.is_loopback and is_ollama_local))
        ):
            raise AppError(
                "VALIDATION_ERROR",
                "禁止配置解析至云元数据、链路本地或保留网段的地址",
                status_code=422,
            )
        if resolved_ip.is_loopback:
            if not is_ollama_local:
                raise AppError(
                    "VALIDATION_ERROR",
                    "服务地址解析至回环 IP，仅本地 Ollama 供应商允许",
                    status_code=422,
                )
            continue
        if resolved_ip.is_private and not (provider_type == "ollama" and host == "host.docker.internal"):
            raise AppError(
                "VALIDATION_ERROR",
                "服务地址解析至内网或受限 IP，禁止访问内部网络",
                status_code=422,
            )
    return url
