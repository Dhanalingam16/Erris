# `erris-sdk`

Lightweight, zero-dependency Python SDK for **Erris** — Application Error Intelligence & AI-Assisted Debugging.

## Supported Python Versions
- Python **3.10**, **3.11**, **3.12**, **3.13** (zero mandatory runtime dependencies).

## Installation

```bash
pip install erris-sdk
```

## Quick Start (Standalone Python)

```python
import erris_sdk

erris_sdk.init(
    api_key="erris_live_...",
    endpoint="https://api.erris.example.com",
    environment="production",
    release="1.0.0",
)

erris_sdk.add_breadcrumb(category="auth", message="User authenticated")

try:
    1 / 0
except Exception as exc:
    erris_sdk.capture_exception(exc, route="/jobs/billing")

erris_sdk.close()
```

## FastAPI / Starlette (ASGI)

```python
from fastapi import FastAPI
import erris_sdk
from erris_sdk.integrations.asgi import ErrisAsgiMiddleware

erris_sdk.init(
    api_key="erris_live_...",
    endpoint="https://api.erris.example.com",
    platform="fastapi",
    environment="production",
    release="1.0.0",
)

app = FastAPI()
app.add_middleware(ErrisAsgiMiddleware)
```

## Flask

```python
from flask import Flask
import erris_sdk
from erris_sdk.integrations.flask import init_flask

erris_sdk.init(
    api_key="erris_live_...",
    endpoint="https://api.erris.example.com",
    platform="flask",
)

app = Flask(__name__)
init_flask(app)
```

## Django

```python
# settings.py
import erris_sdk

erris_sdk.init(
    api_key="erris_live_...",
    endpoint="https://api.erris.example.com",
    platform="django",
)

MIDDLEWARE = [
    "erris_sdk.integrations.django.ErrisDjangoMiddleware",
    # ...
]
```

## WSGI

```python
from erris_sdk.integrations.wsgi import ErrisWsgiMiddleware

application = ErrisWsgiMiddleware(your_wsgi_app)
```

## Python Logging Integration

```python
import logging
import erris_sdk

erris_sdk.init(api_key="erris_live_...", endpoint="https://api.erris.example.com")

logger = logging.getLogger("myapp")
logger.setLevel(logging.INFO)
logger.addHandler(erris_sdk.ErrisLoggingHandler())

logger.info("Application started")           # Recorded as breadcrumb
logger.warning("Payment retry initiated")    # Recorded as breadcrumb
logger.error("Payment processing failed")    # Sent as Erris event
```

## Asyncio Background Task Hook

```python
import asyncio
import erris_sdk

async def main():
    erris_sdk.init(api_key="erris_live_...", endpoint="https://api.erris.example.com")
    erris_sdk.install_asyncio_hook()
    # Unhandled background task exceptions are captured and chained to the previous handler
    await asyncio.sleep(0.1)
    erris_sdk.uninstall_asyncio_hook()
```

## Breadcrumbs, Tags, Extra & Request-Local Context

Use `push_scope()` (powered by `contextvars`) to isolate tags, extra data, routes, and user context per request or async task:

```python
import erris_sdk

erris_sdk.set_tag("service", "checkout-api")

with erris_sdk.push_scope():
    erris_sdk.set_route("/api/orders")
    erris_sdk.set_user({"id": "usr_123"})
    erris_sdk.set_tag("tenant", "acme")
    erris_sdk.capture_message("Order validation warning", level="warning")
```

## Environment & Release Configuration

`init()` also reads `ERRIS_API_KEY`, `ERRIS_ENDPOINT`, `ERRIS_ENVIRONMENT`, and `ERRIS_RELEASE` from environment variables when omitted.

## Privacy & PII Scrubbing

Events are scrubbed recursively **before** entering the transport queue:
- Redacts sensitive keys (`password`, `authorization`, `cookie`, `token`, `secret`, `session_id`, `cvv`, `ssn`, etc.)
- Redacts emails, Bearer tokens, JWTs, `erris_live_`/`erris_test_` keys, Luhn-valid credit cards, and sensitive URL query parameters (`?token=...`, `&api_key=...`)
- Supports `scrub_keys=[...]` and `scrub_patterns=[...]` for custom rules
- Enforces cycle detection (`[Circular]`), `max_scrub_depth=8`, and string truncation

> **Limitation:** Automated regex/key-name scrubbing reduces accidental PII leakage but cannot guarantee 100% detection for arbitrary unstructured text. Always use `before_send` to strip domain-specific sensitive fields.

## Flush, Shutdown & Delivery Guarantees

- Events are buffered in a bounded FIFO queue (`max_queue_events=100`, `max_queue_bytes=1MB`, `max_batch_size=20`, `flush_interval_seconds=5.0`) and sent on a background daemon thread so host request threads never block.
- Retries transient failures (`429` with `Retry-After`, `5xx`, network errors) up to `max_retry_attempts=3` with jittered exponential backoff; never retries `400`, `401`, `403`, or `413`.
- Delivery is **best-effort, at-most-once per queue slot** (oldest events are dropped under backpressure; `get_stats()` exposes `enqueued`, `sent`, `dropped`, `retried`, `failed`).
- Call `erris_sdk.flush(timeout=2.0)` or `erris_sdk.close(timeout=2.0)` before process exit (`atexit` also performs a bounded final flush).

## Troubleshooting

- **Events not appearing?** Check `erris_sdk.get_stats()` and verify `endpoint`, `api_key`, and that `flush()` / `close()` ran before short-lived script exit.
- **401 / 403 errors?** Confirm your project key is active and not revoked in Project Settings.
