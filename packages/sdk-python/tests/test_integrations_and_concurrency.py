import asyncio
import logging
import threading

import pytest

import erris_sdk
from erris_sdk.context import REDACTED, PiiScrubber
from erris_sdk.integrations.asgi import ErrisAsgiMiddleware
from erris_sdk.integrations.django import ErrisDjangoMiddleware
from erris_sdk.integrations.flask import init_flask
from erris_sdk.integrations.wsgi import ErrisWsgiMiddleware
from erris_sdk.transport import TransportResult


def _collect_sender(captured: list[dict]):
    lock = threading.Lock()

    def _sender(envelope: dict) -> TransportResult:
        with lock:
            captured.extend(envelope["events"])
        return TransportResult(ok=True, status=202, retryable=False)

    return _sender


def test_contextvars_isolation_across_concurrent_async_requests():
    captured: list[dict] = []
    erris_sdk.init(
        api_key="erris_live_test",
        endpoint="https://api.erris.local",
        capture_global_exceptions=False,
        sender=_collect_sender(captured),
    )
    erris_sdk.set_tag("global_env", "prod")

    async def handle_request(req_id: str, route: str):
        with erris_sdk.push_scope():
            erris_sdk.set_tag("request_id", req_id)
            erris_sdk.set_route(route)
            erris_sdk.set_user({"id": f"user-{req_id}"})
            await asyncio.sleep(0.01)
            with erris_sdk.push_scope():
                erris_sdk.set_tag("nested", "yes")
                erris_sdk.capture_message(f"msg-{req_id}")
            # Nested tag must not leak to outer scope
            erris_sdk.capture_message(f"outer-{req_id}")

    async def run_all():
        await asyncio.gather(
            handle_request("A", "/route-a"),
            handle_request("B", "/route-b"),
        )

    asyncio.run(run_all())
    erris_sdk.close(timeout=1.0)

    assert len(captured) == 4
    by_msg = {ev["exception"]["value"]: ev for ev in captured}
    assert by_msg["msg-A"]["tags"] == {
        "global_env": "prod",
        "request_id": "A",
        "nested": "yes",
    }
    assert by_msg["outer-A"]["tags"] == {"global_env": "prod", "request_id": "A"}
    assert by_msg["msg-A"]["request"]["route"] == "/route-a"
    assert by_msg["msg-B"]["tags"] == {
        "global_env": "prod",
        "request_id": "B",
        "nested": "yes",
    }
    assert by_msg["msg-B"]["extra"]["user"] == {"id": "user-B"}


def test_logging_integration_breadcrumbs_and_events():
    captured: list[dict] = []
    erris_sdk.init(
        api_key="erris_live_test",
        endpoint="https://api.erris.local",
        capture_global_exceptions=False,
        sender=_collect_sender(captured),
    )

    logger = logging.getLogger("erris.test.app")
    logger.setLevel(logging.INFO)
    handler = erris_sdk.ErrisLoggingHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s:%(message)s"))
    logger.addHandler(handler)

    try:
        logger.info("Starting job")
        logger.warning("Slow query")
        try:
            1 / 0
        except ZeroDivisionError:
            logger.exception("Division failed")
        logger.error("Plain error message")
    finally:
        logger.removeHandler(handler)

    erris_sdk.close(timeout=1.0)
    assert len(captured) == 2
    assert captured[0]["exception"]["type"] == "ZeroDivisionError"
    assert len(captured[0]["breadcrumbs"]) == 2
    assert captured[0]["breadcrumbs"][0]["message"] == "INFO:Starting job"
    assert captured[1]["exception"]["value"] == "ERROR:Plain error message"


def test_asyncio_hook_captures_background_task_exception_and_chains():
    captured: list[dict] = []
    chained: list[dict] = []
    erris_sdk.init(
        api_key="erris_live_test",
        endpoint="https://api.erris.local",
        capture_global_exceptions=False,
        sender=_collect_sender(captured),
    )

    async def runner():
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda _l, ctx: chained.append(ctx))
        erris_sdk.install_asyncio_hook(loop)

        async def boom():
            raise ValueError("bg task failed")

        task = asyncio.create_task(boom())
        await asyncio.sleep(0.02)
        del task
        import gc

        gc.collect()
        await asyncio.sleep(0.01)
        erris_sdk.uninstall_asyncio_hook(loop)

    asyncio.run(runner())
    erris_sdk.close(timeout=1.0)

    assert len(captured) == 1
    assert captured[0]["exception"]["type"] == "ValueError"
    assert len(chained) == 1


def test_wsgi_django_flask_and_asgi_integrations():
    captured: list[dict] = []
    erris_sdk.init(
        api_key="erris_live_test",
        endpoint="https://api.erris.local",
        capture_global_exceptions=False,
        sender=_collect_sender(captured),
    )

    # WSGI
    def bad_wsgi(environ, start_response):
        raise RuntimeError("WSGI boom")

    wsgi_app = ErrisWsgiMiddleware(bad_wsgi)
    with pytest.raises(RuntimeError, match="WSGI boom"):
        wsgi_app(
            {
                "REQUEST_METHOD": "POST",
                "PATH_INFO": "/wsgi",
                "QUERY_STRING": "token=secret",
            },
            lambda *a: None,
        )

    # Django
    django_mw = ErrisDjangoMiddleware(lambda req: "ok")

    class FakeReq:
        path = "/django"
        method = "GET"
        headers = {"Cookie": "session=abc"}

        def get_full_path(self):
            return "/django?api_key=12345"

    django_mw.process_exception(FakeReq(), KeyError("missing"))

    # Flask wrapper fallback (attaches WSGI middleware cleanly)
    class FakeFlaskApp:
        def __init__(self):
            self.wsgi_app = bad_wsgi

    fake_flask = FakeFlaskApp()
    init_flask(fake_flask)
    with pytest.raises(RuntimeError):
        fake_flask.wsgi_app(
            {"REQUEST_METHOD": "GET", "PATH_INFO": "/flask"}, lambda *a: None
        )

    # ASGI
    async def bad_asgi(scope, receive, send):
        raise ValueError("ASGI fail")

    asgi_app = ErrisAsgiMiddleware(bad_asgi)
    with pytest.raises(ValueError, match="ASGI fail"):
        asyncio.run(
            asgi_app(
                {
                    "type": "http",
                    "method": "GET",
                    "path": "/asgi",
                    "query_string": b"secret=1",
                },
                None,
                None,
            )
        )

    erris_sdk.close(timeout=1.0)
    assert len(captured) == 4
    assert captured[0]["request"]["url"] == f"/wsgi?token={REDACTED}"
    assert captured[1]["request"]["headers"]["Cookie"] == REDACTED
    assert captured[1]["request"]["url"] == f"/django?api_key={REDACTED}"
    assert captured[3]["request"]["url"] == f"/asgi?secret={REDACTED}"


def test_scrubber_custom_patterns_and_env_config(monkeypatch):
    monkeypatch.setenv("ERRIS_API_KEY", "erris_live_env_key_12345")
    monkeypatch.setenv("ERRIS_ENDPOINT", "https://api.erris.local")
    monkeypatch.setenv("ERRIS_ENVIRONMENT", "staging")
    monkeypatch.setenv("ERRIS_RELEASE", "2.0.0")

    captured: list[dict] = []
    client = erris_sdk.init(
        scrub_patterns=[r"INTERNAL-\d{4}"],
        capture_global_exceptions=False,
        sender=_collect_sender(captured),
    )
    assert client.config.environment == "staging"
    assert client.config.release == "2.0.0"

    erris_sdk.capture_message("Leaked erris_live_env_key_12345 and INTERNAL-9876")
    erris_sdk.close(timeout=1.0)

    msg = captured[0]["exception"]["value"]
    assert "erris_live_env_key_12345" not in msg
    assert "INTERNAL-9876" not in msg
    assert PiiScrubber(custom_patterns=(r"CUST-\d+",)).scrub("CUST-123") == REDACTED


def test_thread_safety_concurrent_captures():
    captured: list[dict] = []
    erris_sdk.init(
        api_key="erris_live_test",
        endpoint="https://api.erris.local",
        capture_global_exceptions=False,
        sender=_collect_sender(captured),
    )

    def worker(idx: int):
        with erris_sdk.push_scope():
            erris_sdk.set_tag("thread", str(idx))
            erris_sdk.capture_message(f"thread-{idx}")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    erris_sdk.close(timeout=2.0)
    assert len(captured) == 10
    assert {e["tags"]["thread"] for e in captured} == {str(i) for i in range(10)}
