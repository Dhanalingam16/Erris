from typing import Any, Awaitable, Callable

from erris_sdk import add_breadcrumb, capture_exception

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


class ErrisAsgiMiddleware:
    """Zero-dependency ASGI middleware for FastAPI, Starlette, and ASGI apps."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method") or "GET")
        path = str(scope.get("path") or "/")
        headers: dict[str, str] = {}
        for raw_k, raw_v in scope.get("headers") or []:
            try:
                headers[raw_k.decode("latin-1")] = raw_v.decode("latin-1")
            except Exception:
                pass

        add_breadcrumb(
            category="http",
            breadcrumb_type="http",
            message=f"{method} {path}",
            data={"method": method, "route": path},
        )

        try:
            await self.app(scope, receive, send)
        except Exception as exc:
            capture_exception(
                exc,
                level="error",
                route=path,
                mechanism_type="asgi",
                handled=False,
                request={
                    "method": method,
                    "url": path,
                    "route": path,
                    "headers": headers,
                },
            )
            raise
