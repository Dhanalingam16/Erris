import re
import threading
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

REDACTED = "[REDACTED]"
CIRCULAR_REF = "[Circular]"
MAX_DEPTH_MARKER = "[MaxDepth]"

DEFAULT_DENYLIST_KEYS = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "secret",
        "token",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "id_token",
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "x-erris-key",
        "private_key",
        "client_secret",
        "credit_card",
        "card_number",
        "cvv",
        "cvc",
        "ssn",
        "pin",
        "session_id",
        "sessionid",
    }
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_JWT_RE = re.compile(
    r"\beyJ[A-Za-z0-9_-]{4,}\.eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\b"
)
_ERRIS_KEY_RE = re.compile(r"\berris_(?:live|test)_[A-Za-z0-9_-]{8,}\b")
_QUERY_SECRET_RE = re.compile(
    r"([?&](?:token|api_key|apikey|access_token|refresh_token|password|passwd|secret|code|session_id)=)([^&\s#]+)",
    re.IGNORECASE,
)
_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")


def _luhn_check(digits: str) -> bool:
    total = 0
    double = False
    for ch in reversed(digits):
        d = ord(ch) - 48
        if d < 0 or d > 9:
            return False
        if double:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        double = not double
    return total % 10 == 0


def scrub_string(
    value: str,
    max_length: int = 4096,
    custom_patterns: tuple[re.Pattern[str], ...] = (),
) -> str:
    out = _BEARER_RE.sub(f"Bearer {REDACTED}", value)
    out = _JWT_RE.sub(REDACTED, out)
    out = _ERRIS_KEY_RE.sub(REDACTED, out)
    out = _QUERY_SECRET_RE.sub(rf"\1{REDACTED}", out)
    out = _EMAIL_RE.sub(REDACTED, out)

    for pattern in custom_patterns:
        out = pattern.sub(REDACTED, out)

    def _replace_card(match: re.Match[str]) -> str:
        digits = re.sub(r"[^0-9]", "", match.group(0))
        if 13 <= len(digits) <= 19 and _luhn_check(digits):
            return REDACTED
        return match.group(0)

    out = _CARD_RE.sub(_replace_card, out)
    if len(out) > max_length:
        out = f"{out[:max_length]}...[Truncated]"
    return out


class PiiScrubber:
    """Recursive, cycle-safe, depth-bounded PII sanitizer."""

    def __init__(
        self,
        max_depth: int = 8,
        max_string_length: int = 4096,
        extra_deny_keys: tuple[str, ...] = (),
        custom_patterns: tuple[str, ...] = (),
    ) -> None:
        self._max_depth = max(1, max_depth)
        self._max_string_length = max(64, max_string_length)
        self._deny_keys = frozenset(
            {
                k.lower().strip()
                for k in (*DEFAULT_DENYLIST_KEYS, *extra_deny_keys)
                if k.strip()
            }
        )
        self._custom_patterns = tuple(re.compile(p) for p in custom_patterns if p)

    def _is_denied_key(self, key: str) -> bool:
        normalized = key.lower().strip()
        if normalized in self._deny_keys:
            return True
        return any(denied in normalized for denied in self._deny_keys)

    def scrub(self, value: Any) -> Any:
        return self._visit(value, depth=0, seen=set())

    def _visit(self, value: Any, depth: int, seen: set[int]) -> Any:
        if value is None or isinstance(value, (bool, int, float)):
            return value
        if isinstance(value, str):
            return scrub_string(value, self._max_string_length, self._custom_patterns)
        if isinstance(value, datetime):
            return value.isoformat()
        if depth >= self._max_depth:
            return MAX_DEPTH_MARKER

        obj_id = id(value)
        if obj_id in seen:
            return CIRCULAR_REF

        if isinstance(value, dict):
            seen.add(obj_id)
            try:
                out: dict[str, Any] = {}
                for idx, (k, v) in enumerate(value.items()):
                    if idx >= 100:
                        out["__erris_truncated_keys__"] = len(value) - 100
                        break
                    key_str = str(k)
                    if self._is_denied_key(key_str):
                        out[key_str] = REDACTED
                    else:
                        out[key_str] = self._visit(v, depth + 1, seen)
                return out
            finally:
                seen.discard(obj_id)

        if isinstance(value, (list, tuple, set)):
            seen.add(obj_id)
            try:
                seq = list(value)
                out_list = [self._visit(item, depth + 1, seen) for item in seq[:100]]
                if len(seq) > 100:
                    out_list.append(f"[+{len(seq) - 100} items]")
                return out_list
            finally:
                seen.discard(obj_id)

        if isinstance(value, BaseException):
            return {
                "name": type(value).__name__,
                "message": scrub_string(
                    str(value), self._max_string_length, self._custom_patterns
                ),
            }

        return scrub_string(str(value), self._max_string_length, self._custom_patterns)


class BreadcrumbBuffer:
    """Thread-safe fixed-size ring buffer for diagnostic breadcrumbs."""

    def __init__(self, capacity: int = 30) -> None:
        self._capacity = max(1, capacity)
        self._buffer: deque[dict[str, Any]] = deque(maxlen=self._capacity)
        self._lock = threading.Lock()

    def add(
        self,
        *,
        category: str,
        message: str | None = None,
        breadcrumb_type: str = "manual",
        level: str = "info",
        data: dict[str, Any] | None = None,
        timestamp: str | None = None,
    ) -> None:
        valid_type = (
            breadcrumb_type
            if breadcrumb_type
            in {"http", "navigation", "manual", "lifecycle", "default"}
            else "default"
        )
        valid_level = (
            level if level in {"fatal", "error", "warning", "info"} else "info"
        )
        crumb: dict[str, Any] = {
            "timestamp": timestamp or datetime.now(timezone.utc).isoformat(),
            "category": category or "default",
            "type": valid_type,
            "level": valid_level,
        }
        if message is not None:
            crumb["message"] = message
        if data is not None:
            crumb["data"] = data

        with self._lock:
            self._buffer.append(crumb)

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._buffer)

    def clear(self) -> None:
        with self._lock:
            self._buffer.clear()


_scope_var: ContextVar[dict[str, Any] | None] = ContextVar("erris_scope", default=None)


def get_active_scope() -> dict[str, Any] | None:
    return _scope_var.get()


@contextmanager
def push_scope() -> Iterator[dict[str, Any]]:
    """Create an isolated, nestable request/task-local diagnostic scope."""
    parent = _scope_var.get()
    if parent is not None:
        child: dict[str, Any] = {
            "tags": dict(parent.get("tags") or {}),
            "extra": dict(parent.get("extra") or {}),
            "route": parent.get("route"),
            "user": dict(parent["user"]) if parent.get("user") else None,
        }
    else:
        child = {"tags": {}, "extra": {}, "route": None, "user": None}

    token = _scope_var.set(child)
    try:
        yield child
    finally:
        _scope_var.reset(token)
