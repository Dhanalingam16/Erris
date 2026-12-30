import logging
import threading

_LEVEL_MAP = {
    logging.CRITICAL: "fatal",
    logging.ERROR: "error",
    logging.WARNING: "warning",
    logging.INFO: "info",
    logging.DEBUG: "info",
}

_guard = threading.local()


class ErrisLoggingHandler(logging.Handler):
    """Python logging.Handler that forwards ERROR/CRITICAL as events and INFO/WARNING as breadcrumbs."""

    def __init__(
        self,
        level: int = logging.INFO,
        *,
        event_level: int = logging.ERROR,
        breadcrumb_level: int = logging.INFO,
    ) -> None:
        super().__init__(level=level)
        self._event_level = event_level
        self._breadcrumb_level = breadcrumb_level

    def emit(self, record: logging.LogRecord) -> None:
        # Prevent recursive logging if Erris internals or urllib emit logs
        if getattr(_guard, "active", False):
            return
        if record.name.startswith("erris_sdk"):
            return

        _guard.active = True
        try:
            import erris_sdk

            erris_level = _LEVEL_MAP.get(record.levelno, "info")
            formatted = self.format(record) if self.formatter else record.getMessage()

            if record.levelno >= self._event_level:
                exc = (
                    record.exc_info[1]
                    if record.exc_info and record.exc_info[1] is not None
                    else None
                )
                if exc is not None:
                    if getattr(exc, "__erris_captured__", False):
                        return
                    try:
                        setattr(exc, "__erris_captured__", True)
                    except Exception:
                        pass
                    erris_sdk.capture_exception(
                        exc,
                        level=erris_level,
                        tags={"logger": record.name},
                        extra={
                            "log_message": formatted,
                            "module": record.module,
                            "lineno": record.lineno,
                        },
                        mechanism_type="logging",
                        handled=True,
                    )
                else:
                    erris_sdk.capture_message(
                        formatted,
                        level=erris_level,
                        tags={"logger": record.name},
                        extra={
                            "module": record.module,
                            "lineno": record.lineno,
                        },
                    )
            elif record.levelno >= self._breadcrumb_level:
                erris_sdk.add_breadcrumb(
                    category=record.name or "logging",
                    message=formatted,
                    breadcrumb_type="default",
                    level=erris_level,
                    data={"lineno": record.lineno},
                )
        except Exception:
            pass
        finally:
            _guard.active = False
