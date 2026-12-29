import re
from typing import Any

REDACTED = "[REDACTED]"
MAX_DEPTH_MARKER = "[MaxDepth]"

DENYLIST_KEYS = frozenset(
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
    }
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{4,}\.eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\b")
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


def scrub_string(value: str, max_length: int = 4096) -> str:
    out = _BEARER_RE.sub(f"Bearer {REDACTED}", value)
    out = _JWT_RE.sub(REDACTED, out)
    out = _EMAIL_RE.sub(REDACTED, out)

    def _replace_card(match: re.Match[str]) -> str:
        digits = re.sub(r"[^0-9]", "", match.group(0))
        if 13 <= len(digits) <= 19 and _luhn_check(digits):
            return REDACTED
        return match.group(0)

    out = _CARD_RE.sub(_replace_card, out)
    if len(out) > max_length:
        out = f"{out[:max_length]}...[Truncated]"
    return out


def _is_denied_key(key: str) -> bool:
    normalized = key.lower().strip()
    if normalized in DENYLIST_KEYS:
        return True
    return any(denied in normalized for denied in DENYLIST_KEYS)


def sanitize_value(value: Any, depth: int = 0, max_depth: int = 10) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return scrub_string(value)
    if depth >= max_depth:
        return MAX_DEPTH_MARKER
    if isinstance(value, list):
        return [sanitize_value(item, depth + 1, max_depth) for item in value[:100]]
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for idx, (k, v) in enumerate(value.items()):
            if idx >= 100:
                result["__erris_truncated_keys__"] = len(value) - 100
                break
            key_str = str(k)
            if _is_denied_key(key_str):
                result[key_str] = REDACTED
            else:
                result[key_str] = sanitize_value(v, depth + 1, max_depth)
        return result
    return scrub_string(str(value))


def sanitize_event_dict(event: dict[str, Any]) -> dict[str, Any]:
    return sanitize_value(event, depth=0, max_depth=10)
