from collections.abc import Callable, Iterable
from typing import Any

from erris_sdk import add_breadcrumb, capture_exception, push_scope, set_route

StartResponse = Callable[[str, list[tuple[str, str]], Any], Any]
WSGIApp = Callable[[dict[str, Any], StartResponse], Iterable[bytes]]


def _extract_wsgi_headers(environ: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    for key, val in environ.items():
        if key.startswith("HTTP_") and isinstance(val, str):
            header_name = key[5:].replace("_", "-").lower()
            headers[header_name] = val
    if isinstance(environ.get("CONTENT_TYPE"), str):
        headers["content-type"] = environ["CONTENT_TYPE"]
    return headers


class ErrisWsgiMiddleware:
    """Zero-dependency WSGI middleware for synchronous Python web apps."""

    def __init__(self, app: WSGIApp) -> None:
        self.app = app

    def __call__(
        self, environ: dict[str, Any], start_response: StartResponse
    ) -> Iterable[bytes]:
        method = str(environ.get("REQUEST_METHOD") or "GET")
        path = str(environ.get("PATH_INFO") or "/")
        qs = str(environ.get("QUERY_STRING") or "")
        url = f"{path}?{qs}" if qs else path
        headers = _extract_wsgi_headers(environ)

        add_breadcrumb(
            category="http",
            breadcrumb_type="http",
            message=f"{method} {path}",
            data={"method": method, "route": path},
        )

        with push_scope():
            set_route(path)
            try:
                return self.app(environ, start_response)
            except Exception as exc:
                if not getattr(exc, "__erris_captured__", False):
                    try:
                        setattr(exc, "__erris_captured__", True)
                    except Exception:
                        pass
                    capture_exception(
                        exc,
                        level="error",
                        route=path,
                        mechanism_type="wsgi",
                        handled=False,
                        request={
                            "method": method,
                            "url": url,
                            "route": path,
                            "headers": headers,
                        },
                    )
                raise
