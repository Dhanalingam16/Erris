# `erris-sdk`

Lightweight, zero-dependency Python SDK for **Erris** — Application Error Intelligence & AI-Assisted Debugging.

## Installation

```bash
pip install erris-sdk
```

## Quick Start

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
    erris_sdk.capture_exception(exc, route="/api/orders")

erris_sdk.close()
```

## FastAPI / ASGI Integration

```python
from fastapi import FastAPI
import erris_sdk
from erris_sdk.asgi import ErrisAsgiMiddleware

erris_sdk.init(
    api_key="erris_live_...",
    endpoint="https://api.erris.example.com",
    platform="fastapi",
)

app = FastAPI()
app.add_middleware(ErrisAsgiMiddleware)
```
