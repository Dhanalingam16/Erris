from typing import Any

from erris_sdk import capture_exception
from erris_sdk.integrations.wsgi import ErrisWsgiMiddleware


def init_flask(app: Any) -> None:
    """Attach Erris error capture to a Flask application without requiring Flask at install time."""
    app.wsgi_app = ErrisWsgiMiddleware(app.wsgi_app)

    try:
        from flask import got_request_exception, request  # type: ignore[import-not-found]
    except ImportError:
        return

    def _on_flask_exception(
        sender: Any, exception: BaseException, **extra: Any
    ) -> None:
        if getattr(exception, "__erris_captured__", False):
            return
        try:
            setattr(exception, "__erris_captured__", True)
        except Exception:
            pass
        route = getattr(request, "path", None)
        method = getattr(request, "method", None)
        url = getattr(request, "url", None)
        headers = dict(getattr(request, "headers", {}) or {})
        capture_exception(
            exception,
            level="error",
            route=route,
            mechanism_type="flask",
            handled=False,
            request={
                "method": method,
                "url": url,
                "route": route,
                "headers": headers,
            },
        )

    got_request_exception.connect(_on_flask_exception, app, weak=False)
