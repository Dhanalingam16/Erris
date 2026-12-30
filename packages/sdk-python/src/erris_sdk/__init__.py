from typing import Any, Callable

from erris_sdk.client import ErrisClient, build_client
from erris_sdk.config import ErrisConfig, SDK_NAME, SDK_VERSION
from erris_sdk.context import CIRCULAR_REF, MAX_DEPTH_MARKER, REDACTED, PiiScrubber
from erris_sdk.transport import TransportResult

_default_client: ErrisClient | None = None


def init(
    *,
    api_key: str,
    endpoint: str,
    sender: Callable[[dict[str, Any]], TransportResult] | None = None,
    **kwargs: Any,
) -> ErrisClient:
    global _default_client
    if _default_client is not None:
        _default_client.close()
    _default_client = build_client(api_key=api_key, endpoint=endpoint, sender=sender, **kwargs)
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
    "set_extra",
    "set_route",
    "set_tag",
]
