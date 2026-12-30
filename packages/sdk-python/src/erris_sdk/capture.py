import os
import platform
import sys
import traceback
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from erris_sdk.config import SDK_NAME, SDK_VERSION, ErrisConfig


def _is_in_app(filename: str | None) -> bool:
    if not filename:
        return False
    normalized = filename.replace("\\", "/")
    if (
        "site-packages" in normalized
        or "dist-packages" in normalized
        or normalized.startswith("<")
        or "/lib/python" in normalized
    ):
        return False
    return True


def extract_frames(exc: BaseException, max_frames: int = 50) -> list[dict[str, Any]]:
    tb = exc.__traceback__
    if tb is None:
        return []
    summary = traceback.extract_tb(tb)
    frames: list[dict[str, Any]] = []
    # Keep most recent frames first (matching JS SDK stack frame order)
    for frame in reversed(summary[-max_frames:]):
        frames.append(
            {
                "filename": frame.filename,
                "function": frame.name or "<module>",
                "lineno": frame.lineno,
                "colno": getattr(frame, "colno", None),
                "in_app": _is_in_app(frame.filename),
            }
        )
    return frames


def normalize_exception(
    exc: BaseException | Any,
    *,
    mechanism_type: str = "generic",
    handled: bool = True,
) -> dict[str, Any]:
    if isinstance(exc, BaseException):
        return {
            "type": type(exc).__name__ or "Exception",
            "value": str(exc) or type(exc).__name__,
            "mechanism": {"type": mechanism_type, "handled": handled},
            "stacktrace": {"frames": extract_frames(exc)},
        }
    return {
        "type": "NonErrorException",
        "value": str(exc),
        "mechanism": {"type": mechanism_type, "handled": handled},
        "stacktrace": {"frames": []},
    }


def collect_runtime_contexts() -> dict[str, Any]:
    return {
        "runtime": {
            "name": "python",
            "version": platform.python_version(),
        },
        "os": {
            "name": os.name,
            "version": platform.platform(),
        },
    }


def build_exception_event(
    exc: BaseException | Any,
    *,
    config: ErrisConfig,
    breadcrumbs: list[dict[str, Any]],
    base_tags: dict[str, str],
    base_extra: dict[str, Any],
    base_route: str | None = None,
    level: str = "error",
    route: str | None = None,
    tags: dict[str, str] | None = None,
    extra: dict[str, Any] | None = None,
    request: dict[str, Any] | None = None,
    mechanism_type: str = "generic",
    handled: bool = True,
) -> dict[str, Any]:
    effective_route = route or base_route
    req_ctx = dict(request) if request else None
    if effective_route:
        if req_ctx is None:
            req_ctx = {"route": effective_route}
        elif not req_ctx.get("route"):
            req_ctx["route"] = effective_route

    event: dict[str, Any] = {
        "schema_version": "1.0",
        "event_id": str(uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level if level in {"fatal", "error", "warning", "info"} else "error",
        "platform": config.platform,
        "environment": config.environment,
        "exception": normalize_exception(
            exc, mechanism_type=mechanism_type, handled=handled
        ),
        "breadcrumbs": breadcrumbs,
        "contexts": collect_runtime_contexts(),
        "tags": {**base_tags, **(tags or {})},
        "extra": {**base_extra, **(extra or {})},
        "sdk": {"name": SDK_NAME, "version": SDK_VERSION},
    }
    if config.release:
        event["release"] = config.release
    if req_ctx:
        event["request"] = req_ctx
    return event


def build_message_event(
    message: str,
    *,
    config: ErrisConfig,
    breadcrumbs: list[dict[str, Any]],
    base_tags: dict[str, str],
    base_extra: dict[str, Any],
    base_route: str | None = None,
    level: str = "info",
    route: str | None = None,
    tags: dict[str, str] | None = None,
    extra: dict[str, Any] | None = None,
    request: dict[str, Any] | None = None,
) -> dict[str, Any]:
    effective_route = route or base_route
    req_ctx = dict(request) if request else None
    if effective_route:
        if req_ctx is None:
            req_ctx = {"route": effective_route}
        elif not req_ctx.get("route"):
            req_ctx["route"] = effective_route

    event: dict[str, Any] = {
        "schema_version": "1.0",
        "event_id": str(uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level if level in {"fatal", "error", "warning", "info"} else "info",
        "platform": config.platform,
        "environment": config.environment,
        "exception": {
            "type": "Message",
            "value": message,
            "mechanism": {"type": "manual", "handled": True},
            "stacktrace": {"frames": []},
        },
        "breadcrumbs": breadcrumbs,
        "contexts": collect_runtime_contexts(),
        "tags": {**base_tags, **(tags or {})},
        "extra": {**base_extra, **(extra or {})},
        "sdk": {"name": SDK_NAME, "version": SDK_VERSION},
    }
    if config.release:
        event["release"] = config.release
    if req_ctx:
        event["request"] = req_ctx
    return event


def resolve_current_exception(exc: BaseException | None) -> BaseException | None:
    if exc is not None:
        return exc
    _, current_exc, _ = sys.exc_info()
    return current_exc
