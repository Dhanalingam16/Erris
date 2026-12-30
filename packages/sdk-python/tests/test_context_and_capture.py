from erris_sdk.capture import normalize_exception
from erris_sdk.context import (
    CIRCULAR_REF,
    MAX_DEPTH_MARKER,
    REDACTED,
    BreadcrumbBuffer,
    PiiScrubber,
)


def test_breadcrumb_ring_buffer_bounds():
    buf = BreadcrumbBuffer(capacity=30)
    for i in range(45):
        buf.add(category="log", message=f"msg-{i}")
    snap = buf.snapshot()
    assert len(snap) == 30
    assert snap[0]["message"] == "msg-15"
    assert snap[-1]["message"] == "msg-44"


def test_pii_scrubber_redacts_secrets_and_handles_cycles():
    scrubber = PiiScrubber(max_depth=3)
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"

    payload: dict = {
        "password": "secret-password",
        "Authorization": "Bearer super-secret-token",
        "note": f"Email alice@example.com with {jwt} and card 4532 0151 1283 0366",
        "safe_id": "1234567890123456",  # fails Luhn
        "deep": {"a": {"b": {"c": "too-deep"}}},
    }
    payload["self"] = payload

    cleaned = scrubber.scrub(payload)
    assert cleaned["password"] == REDACTED
    assert cleaned["Authorization"] == REDACTED
    assert "alice@example.com" not in cleaned["note"]
    assert jwt not in cleaned["note"]
    assert "4532 0151 1283 0366" not in cleaned["note"]
    assert cleaned["safe_id"] == "1234567890123456"
    assert cleaned["self"] == CIRCULAR_REF
    assert cleaned["deep"]["a"]["b"] == MAX_DEPTH_MARKER
    # Host object is never mutated
    assert payload["password"] == "secret-password"


def test_normalize_exception_extracts_frames():
    def inner():
        raise ValueError("bad order id 42")

    try:
        inner()
    except ValueError as exc:
        normalized = normalize_exception(exc)

    assert normalized["type"] == "ValueError"
    assert normalized["value"] == "bad order id 42"
    frames = normalized["stacktrace"]["frames"]
    assert len(frames) >= 2
    assert frames[0]["function"] == "inner"
    assert frames[0]["in_app"] is True
