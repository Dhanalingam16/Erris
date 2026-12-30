import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

SDK_NAME = "erris-python"
SDK_VERSION = "0.1.0"


def _clamp_int(value: int, fallback: int, maximum: int | None = None) -> int:
    if value <= 0:
        return fallback
    return min(value, maximum) if maximum is not None else value


@dataclass(frozen=True, slots=True)
class ErrisConfig:
    api_key: str
    endpoint: str
    ingest_url: str
    environment: str = "production"
    release: str | None = None
    platform: str = "python"
    enabled: bool = True
    max_breadcrumbs: int = 30
    max_batch_size: int = 20
    flush_interval_seconds: float = 5.0
    max_queue_events: int = 100
    max_queue_bytes: int = 1_048_576
    max_event_bytes: int = 65_536
    request_timeout_seconds: float = 5.0
    max_retry_attempts: int = 3
    retry_base_delay_seconds: float = 0.5
    max_retry_batches: int = 20
    shutdown_timeout_seconds: float = 2.0
    max_scrub_depth: int = 8
    scrub_keys: tuple[str, ...] = ()
    scrub_patterns: tuple[str, ...] = ()
    capture_global_exceptions: bool = True
    before_send: Callable[[dict[str, Any]], dict[str, Any] | None] | None = None
    extra_headers: dict[str, str] = field(default_factory=dict)


def resolve_config(
    *,
    api_key: str | None = None,
    endpoint: str | None = None,
    environment: str | None = None,
    release: str | None = None,
    platform: str = "python",
    enabled: bool = True,
    max_breadcrumbs: int = 30,
    max_batch_size: int = 20,
    flush_interval_seconds: float = 5.0,
    max_queue_events: int = 100,
    max_queue_bytes: int = 1_048_576,
    max_event_bytes: int = 65_536,
    request_timeout_seconds: float = 5.0,
    max_retry_attempts: int = 3,
    retry_base_delay_seconds: float = 0.5,
    max_retry_batches: int = 20,
    shutdown_timeout_seconds: float = 2.0,
    max_scrub_depth: int = 8,
    scrub_keys: list[str] | tuple[str, ...] = (),
    scrub_patterns: list[str] | tuple[str, ...] = (),
    capture_global_exceptions: bool = True,
    before_send: Callable[[dict[str, Any]], dict[str, Any] | None] | None = None,
) -> ErrisConfig:
    raw_key = api_key if api_key is not None else os.environ.get("ERRIS_API_KEY", "")
    raw_endpoint = (
        endpoint if endpoint is not None else os.environ.get("ERRIS_ENDPOINT", "")
    )
    cleaned_key = raw_key.strip() if isinstance(raw_key, str) else ""
    cleaned_endpoint = (
        raw_endpoint.strip().rstrip("/") if isinstance(raw_endpoint, str) else ""
    )

    if not cleaned_key:
        raise ValueError("Erris SDK: 'api_key' is required.")
    if not cleaned_endpoint:
        raise ValueError("Erris SDK: 'endpoint' is required.")

    raw_env = (
        environment
        if environment is not None
        else os.environ.get("ERRIS_ENVIRONMENT", "production")
    )
    raw_rel = release if release is not None else os.environ.get("ERRIS_RELEASE")

    return ErrisConfig(
        api_key=cleaned_key,
        endpoint=cleaned_endpoint,
        ingest_url=f"{cleaned_endpoint}/api/v1/events",
        environment=(raw_env or "production").strip() or "production",
        release=raw_rel.strip()
        if isinstance(raw_rel, str) and raw_rel.strip()
        else None,
        platform=platform.strip() or "python",
        enabled=enabled,
        max_breadcrumbs=_clamp_int(max_breadcrumbs, 30, 100),
        max_batch_size=_clamp_int(max_batch_size, 20, 20),
        flush_interval_seconds=max(0.05, float(flush_interval_seconds)),
        max_queue_events=_clamp_int(max_queue_events, 100, 1000),
        max_queue_bytes=max(4096, int(max_queue_bytes)),
        max_event_bytes=_clamp_int(max_event_bytes, 65_536, 262_144),
        request_timeout_seconds=max(0.1, float(request_timeout_seconds)),
        max_retry_attempts=_clamp_int(max_retry_attempts, 3, 10),
        retry_base_delay_seconds=max(0.01, float(retry_base_delay_seconds)),
        max_retry_batches=_clamp_int(max_retry_batches, 20, 100),
        shutdown_timeout_seconds=max(0.1, float(shutdown_timeout_seconds)),
        max_scrub_depth=_clamp_int(max_scrub_depth, 8, 20),
        scrub_keys=tuple(scrub_keys),
        scrub_patterns=tuple(scrub_patterns),
        capture_global_exceptions=capture_global_exceptions,
        before_send=before_send,
    )
