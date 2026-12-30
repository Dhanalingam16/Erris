import asyncio
from collections.abc import Callable
from typing import Any

from erris_sdk.client import (
    ErrisClient,
    build_client,
    uninstall_asyncio_hook,
)
from erris_sdk.client import install_asyncio_hook as _install_asyncio_hook
from erris_sdk.config import SDK_NAME, SDK_VERSION, ErrisConfig
from erris_sdk.context import (
    CIRCULAR_REF,
    MAX_DEPTH_MARKER,
    REDACTED,
    PiiScrubber,
    push_scope,
)
from erris_sdk.integrations.logging import ErrisLoggingHandler
from erris_sdk.transport import TransportResult

_default_client: ErrisClient | None = None


def init(
    *,
    api_key: str | None = None,
    endpoint: str | None = None,
    sender: Callable[[dict[str, Any]], TransportResult] | None = None,
    **kwargs: Any,
) -> ErrisClient:
    global _default_client
    if _default_client is not None:
        _default_client.close()
    _default_client = build_client(
        api_key=api_key, endpoint=endpoint, sender=sender, **kwargs
    )
    return _default_client


def get_client() -> ErrisClient | None:
    return _default_client


def capture_exception(exc: BaseException | None = None, **kwargs: Any) -> str | None:
    if _default_client is None:
        return None
    return _default_client.capture_exception(exc, **kwargs)


def capture_message(message: str, **kwargs: Any) -> str | None:
    if _default_client is None:
        return None
    return _default_client.capture_message(message, **kwargs)


def add_breadcrumb(**kwargs: Any) -> None:
    if _default_client is not None:
        _default_client.add_breadcrumb(**kwargs)


def set_tag(key: str, value: str) -> None:
    if _default_client is not None:
        _default_client.set_tag(key, value)


def set_extra(key: str, value: Any) -> None:
    if _default_client is not None:
        _default_client.set_extra(key, value)


def set_route(route: str | None) -> None:
    if _default_client is not None:
        _default_client.set_route(route)


def set_user(user: dict[str, Any] | None) -> None:
    if _default_client is not None:
        _default_client.set_user(user)


def install_asyncio_hook(loop: asyncio.AbstractEventLoop | None = None) -> None:
    _install_asyncio_hook(loop=loop, client_getter=get_client)


def flush(timeout: float | None = None) -> None:
    if _default_client is not None:
        _default_client.flush(timeout=timeout)


def close(timeout: float | None = None) -> None:
    global _default_client
    if _default_client is not None:
        client = _default_client
        _default_client = None
        client.close(timeout=timeout)


def get_stats() -> dict[str, int] | None:
    if _default_client is None:
        return None
    return _default_client.get_stats()


__all__ = [
    "CIRCULAR_REF",
    "ErrisClient",
    "ErrisConfig",
    "ErrisLoggingHandler",
    "MAX_DEPTH_MARKER",
    "PiiScrubber",
    "REDACTED",
    "SDK_NAME",
    "SDK_VERSION",
    "TransportResult",
    "add_breadcrumb",
    "capture_exception",
    "capture_message",
    "close",
    "flush",
    "get_client",
    "get_stats",
    "init",
    "install_asyncio_hook",
    "push_scope",
    "set_extra",
    "set_route",
    "set_tag",
    "set_user",
    "uninstall_asyncio_hook",
]
