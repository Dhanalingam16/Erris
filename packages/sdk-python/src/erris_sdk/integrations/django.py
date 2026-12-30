from collections.abc import Callable
from typing import Any

from erris_sdk import add_breadcrumb, capture_exception, push_scope, set_route


class ErrisDjangoMiddleware:
    """Django-compatible middleware capturing unhandled view exceptions with request-local scope."""

    def __init__(self, get_response: Callable[[Any], Any]) -> None:
        self.get_response = get_response

    def __call__(self, request: Any) -> Any:
        path = str(getattr(request, "path", "/") or "/")
        method = str(getattr(request, "method", "GET") or "GET")

        add_breadcrumb(
            category="http",
            breadcrumb_type="http",
            message=f"{method} {path}",
            data={"method": method, "route": path},
        )

        with push_scope():
            set_route(path)
            return self.get_response(request)

    def process_exception(self, request: Any, exception: BaseException) -> None:
        if getattr(exception, "__erris_captured__", False):
            return None
        try:
            setattr(exception, "__erris_captured__", True)
        except Exception:
            pass

        path = str(getattr(request, "path", "/") or "/")
        method = str(getattr(request, "method", "GET") or "GET")
        full_url = path
        if hasattr(request, "get_full_path"):
            try:
                full_url = str(request.get_full_path())
            except Exception:
                pass
        raw_headers = getattr(request, "headers", None)
        headers = dict(raw_headers) if raw_headers is not None else {}

        capture_exception(
            exception,
            level="error",
            route=path,
            mechanism_type="django",
            handled=False,
            request={
                "method": method,
                "url": full_url,
                "route": path,
                "headers": headers,
            },
        )
        return None
