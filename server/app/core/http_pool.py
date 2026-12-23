"""Shared httpx.AsyncClient connection pool with event-loop awareness and lifespan cleanup."""

from __future__ import annotations

import asyncio
import weakref

import httpx

_POOL_LIMITS = httpx.Limits(
    max_connections=100,
    max_keepalive_connections=20,
    keepalive_expiry=30.0,
)
_DEFAULT_TIMEOUT = httpx.Timeout(connect=15.0, read=120.0, write=30.0, pool=15.0)

_clients_by_loop: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = (
    weakref.WeakKeyDictionary()
)
_fallback_client: httpx.AsyncClient | None = None


def get_shared_http_client() -> httpx.AsyncClient:
    """Return a shared httpx.AsyncClient bound to the active event loop instance."""
    global _fallback_client
    try:
        loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None and not loop.is_closed():
        client = _clients_by_loop.get(loop)
        if client is None or client.is_closed:
            client = httpx.AsyncClient(
                limits=_POOL_LIMITS,
                timeout=_DEFAULT_TIMEOUT,
            )
            _clients_by_loop[loop] = client
        return client

    if _fallback_client is None or _fallback_client.is_closed:
        _fallback_client = httpx.AsyncClient(
            limits=_POOL_LIMITS,
            timeout=_DEFAULT_TIMEOUT,
        )
    return _fallback_client


async def close_shared_http_client() -> None:
    """Close the shared httpx.AsyncClient bound to the active event loop during app or worker shutdown."""
    global _fallback_client
    clients_to_close: list[httpx.AsyncClient] = []
    try:
        loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None and not loop.is_closed():
        client = _clients_by_loop.pop(loop, None)
        if client is not None:
            clients_to_close.append(client)

    if _fallback_client is not None:
        clients_to_close.append(_fallback_client)
        _fallback_client = None

    for client in clients_to_close:
        if not client.is_closed:
            try:
                await client.aclose()
            except Exception:
                pass
