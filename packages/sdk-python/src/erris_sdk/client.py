import atexit
import sys
import threading
from types import TracebackType
from typing import Any, Callable

from erris_sdk.capture import (
    build_exception_event,
    build_message_event,
    resolve_current_exception,
)
from erris_sdk.config import ErrisConfig, resolve_config
from erris_sdk.context import BreadcrumbBuffer, PiiScrubber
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
        )
        self._worker = BatchWorker(config, sender=sender)
        self._lock = threading.Lock()
        self._tags: dict[str, str] = {}
        self._extra: dict[str, Any] = {}
        self._route: str | None = None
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
            with self._lock:
                base_tags = dict(self._tags)
                base_extra = dict(self._extra)
                base_route = self._route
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
            with self._lock:
                base_tags = dict(self._tags)
                base_extra = dict(self._extra)
                base_route = self._route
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

        # Scrub PII BEFORE queue insertion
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
        with self._lock:
            self._tags[str(key)] = str(value)

    def set_extra(self, key: str, value: Any) -> None:
        with self._lock:
            self._extra[str(key)] = value

    def set_route(self, route: str | None) -> None:
        with self._lock:
            self._route = route

    def flush(self, timeout: float | None = None) -> None:
        try:
            self._worker.flush(timeout=timeout)
        except Exception:
            pass

    def close(self, timeout: float | None = None) -> None:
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
    api_key: str,
    endpoint: str,
    sender: Callable[[dict[str, Any]], TransportResult] | None = None,
    **kwargs: Any,
) -> ErrisClient:
    cfg = resolve_config(api_key=api_key, endpoint=endpoint, **kwargs)
    return ErrisClient(cfg, sender=sender)
