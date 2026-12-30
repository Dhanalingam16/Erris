import asyncio
import atexit
import sys
import threading
from collections.abc import Callable
from types import TracebackType
from typing import Any

from erris_sdk.capture import (
    build_exception_event,
    build_message_event,
    resolve_current_exception,
)
from erris_sdk.config import ErrisConfig, resolve_config
from erris_sdk.context import BreadcrumbBuffer, PiiScrubber, get_active_scope
from erris_sdk.transport import BatchWorker, TransportResult


class ErrisClient:
    def __init__(
        self,
        config: ErrisConfig,
        *,
        sender: Callable[[dict[str, Any]], TransportResult] | None = None,
    ) -> None:
        self.config = config
        self._breadcrumbs = BreadcrumbBuffer(config.max_breadcrumbs)
        self._scrubber = PiiScrubber(
            max_depth=config.max_scrub_depth,
            extra_deny_keys=config.scrub_keys,
            custom_patterns=config.scrub_patterns,
        )
        self._worker = BatchWorker(config, sender=sender)
        self._lock = threading.Lock()
        self._tags: dict[str, str] = {}
        self._extra: dict[str, Any] = {}
        self._route: str | None = None
        self._user: dict[str, Any] | None = None
        self._closed = False

        self._prev_excepthook: Any = None
        self._hook_installed = False

        if config.enabled:
            if config.capture_global_exceptions:
                self._install_excepthook()
            atexit.register(self.close)

    def _install_excepthook(self) -> None:
        if self._hook_installed:
            return
        self._prev_excepthook = sys.excepthook

        def _erris_excepthook(
            exc_type: type[BaseException],
            exc_value: BaseException,
            exc_tb: TracebackType | None,
        ) -> None:
            try:
                self.capture_exception(
                    exc_value,
                    level="fatal",
                    mechanism_type="excepthook",
                    handled=False,
                )
                self.flush(self.config.shutdown_timeout_seconds)
            except Exception:
                pass
            if self._prev_excepthook is not None:
                self._prev_excepthook(exc_type, exc_value, exc_tb)

        sys.excepthook = _erris_excepthook
        self._hook_installed = True

    def _uninstall_excepthook(self) -> None:
        if self._hook_installed and self._prev_excepthook is not None:
            sys.excepthook = self._prev_excepthook
            self._hook_installed = False

    def _snapshot_context(self) -> tuple[dict[str, str], dict[str, Any], str | None]:
        with self._lock:
            tags = dict(self._tags)
            extra = dict(self._extra)
            route = self._route
            user = dict(self._user) if self._user else None

        scope = get_active_scope()
        if scope is not None:
            tags.update(scope.get("tags") or {})
            extra.update(scope.get("extra") or {})
            if scope.get("route") is not None:
                route = scope["route"]
            if scope.get("user") is not None:
                user = dict(scope["user"])

        if user is not None:
            extra["user"] = user
        return tags, extra, route

    def capture_exception(
        self,
        exc: BaseException | None = None,
        *,
        level: str = "error",
        route: str | None = None,
        tags: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
        request: dict[str, Any] | None = None,
        mechanism_type: str = "generic",
        handled: bool = True,
    ) -> str | None:
        if not self.config.enabled or self._closed:
            return None
        try:
            resolved = resolve_current_exception(exc)
            if resolved is None:
                return None
            base_tags, base_extra, base_route = self._snapshot_context()
            event = build_exception_event(
                resolved,
                config=self.config,
                breadcrumbs=self._breadcrumbs.snapshot(),
                base_tags=base_tags,
                base_extra=base_extra,
                base_route=base_route,
                level=level,
                route=route,
                tags=tags,
                extra=extra,
                request=request,
                mechanism_type=mechanism_type,
                handled=handled,
            )
            return self._process_and_enqueue(event)
        except Exception:
            return None

    def capture_message(
        self,
        message: str,
        *,
        level: str = "info",
        route: str | None = None,
        tags: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
        request: dict[str, Any] | None = None,
    ) -> str | None:
        if not self.config.enabled or self._closed:
            return None
        try:
            base_tags, base_extra, base_route = self._snapshot_context()
            event = build_message_event(
                message,
                config=self.config,
                breadcrumbs=self._breadcrumbs.snapshot(),
                base_tags=base_tags,
                base_extra=base_extra,
                base_route=base_route,
                level=level,
                route=route,
                tags=tags,
                extra=extra,
                request=request,
            )
            return self._process_and_enqueue(event)
        except Exception:
            return None

    def _process_and_enqueue(self, event: dict[str, Any]) -> str | None:
        candidate: dict[str, Any] | None = event
        if self.config.before_send is not None:
            try:
                candidate = self.config.before_send(event)
            except Exception:
                return None
            if candidate is None:
                return None

        scrubbed = self._scrubber.scrub(candidate)
        queued = self._worker.enqueue(scrubbed)
        return str(scrubbed["event_id"]) if queued else None

    def add_breadcrumb(
        self,
        *,
        category: str = "default",
        message: str | None = None,
        breadcrumb_type: str = "manual",
        level: str = "info",
        data: dict[str, Any] | None = None,
    ) -> None:
        try:
            scrubbed_data = self._scrubber.scrub(data) if data is not None else None
            self._breadcrumbs.add(
                category=category,
                message=message,
                breadcrumb_type=breadcrumb_type,
                level=level,
                data=scrubbed_data,
            )
        except Exception:
            pass

    def set_tag(self, key: str, value: str) -> None:
        scope = get_active_scope()
        if scope is not None:
            scope["tags"][str(key)] = str(value)
            return
        with self._lock:
            self._tags[str(key)] = str(value)

    def set_extra(self, key: str, value: Any) -> None:
        scope = get_active_scope()
        if scope is not None:
            scope["extra"][str(key)] = value
            return
        with self._lock:
            self._extra[str(key)] = value

    def set_route(self, route: str | None) -> None:
        scope = get_active_scope()
        if scope is not None:
            scope["route"] = route
            return
        with self._lock:
            self._route = route

    def set_user(self, user: dict[str, Any] | None) -> None:
        scope = get_active_scope()
        if scope is not None:
            scope["user"] = dict(user) if user else None
            return
        with self._lock:
            self._user = dict(user) if user else None

    def flush(self, timeout: float | None = None) -> None:
        if self._closed:
            return
        try:
            self._worker.flush(timeout=timeout)
        except Exception:
            pass

    def close(self, timeout: float | None = None) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._uninstall_excepthook()
        try:
            self._worker.shutdown(timeout=timeout)
        except Exception:
            pass

    def get_stats(self) -> dict[str, int]:
        return self._worker.stats()


def build_client(
    *,
    api_key: str | None = None,
    endpoint: str | None = None,
    sender: Callable[[dict[str, Any]], TransportResult] | None = None,
    **kwargs: Any,
) -> ErrisClient:
    cfg = resolve_config(api_key=api_key, endpoint=endpoint, **kwargs)
    return ErrisClient(cfg, sender=sender)


_loop_handlers: dict[int, tuple[asyncio.AbstractEventLoop, Any]] = {}


def install_asyncio_hook(
    loop: asyncio.AbstractEventLoop | None = None,
    client_getter: Callable[[], ErrisClient | None] | None = None,
) -> None:
    """Attach an exception handler to an asyncio loop while preserving the previous handler."""
    target_loop = loop or asyncio.get_running_loop()
    loop_id = id(target_loop)
    if loop_id in _loop_handlers:
        return

    previous_handler = target_loop.get_exception_handler()
    _loop_handlers[loop_id] = (target_loop, previous_handler)

    def _erris_loop_handler(
        ev_loop: asyncio.AbstractEventLoop,
        context: dict[str, Any],
    ) -> None:
        try:
            exc = context.get("exception")
            active_client = client_getter() if client_getter else None
            if active_client is not None:
                if isinstance(exc, BaseException):
                    active_client.capture_exception(
                        exc,
                        level="error",
                        mechanism_type="asyncio",
                        handled=False,
                        extra={"asyncio_message": context.get("message", "")},
                    )
                elif context.get("message"):
                    active_client.capture_message(
                        str(context["message"]),
                        level="error",
                    )
        except Exception:
            pass

        if previous_handler is not None:
            previous_handler(ev_loop, context)
        else:
            ev_loop.default_exception_handler(context)

    target_loop.set_exception_handler(_erris_loop_handler)


def uninstall_asyncio_hook(loop: asyncio.AbstractEventLoop | None = None) -> None:
    """Restore the previous exception handler on the given (or running) asyncio loop."""
    target_loop = loop or asyncio.get_running_loop()
    entry = _loop_handlers.pop(id(target_loop), None)
    if entry is not None:
        _, previous_handler = entry
        target_loop.set_exception_handler(previous_handler)
