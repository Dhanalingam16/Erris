import json
import random
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from erris_sdk.config import SDK_NAME, SDK_VERSION, ErrisConfig

_MAX_RETRY_AFTER_SECONDS = 60.0


@dataclass(frozen=True, slots=True)
class TransportResult:
    ok: bool
    status: int | None = None
    retryable: bool = False
    retry_after_seconds: float | None = None
    error: str | None = None


def is_retryable_status(status: int) -> bool:
    return status == 429 or 500 <= status < 600


def parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    trimmed = header_value.strip()
    if not trimmed:
        return None
    try:
        secs = float(trimmed)
        if secs >= 0:
            return min(secs, _MAX_RETRY_AFTER_SECONDS)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(trimmed)
        delta = (
            dt.astimezone(timezone.utc) - datetime.now(timezone.utc)
        ).total_seconds()
        return max(0.0, min(delta, _MAX_RETRY_AFTER_SECONDS))
    except (TypeError, ValueError):
        return None


def compute_backoff_seconds(
    attempt: int,
    base_delay: float,
    retry_after: float | None = None,
) -> float:
    safe_attempt = max(1, attempt)
    exponential = base_delay * (2 ** (safe_attempt - 1))
    jittered = exponential * (0.5 + 0.5 * random.random())
    if retry_after is not None and retry_after > jittered:
        return min(retry_after, _MAX_RETRY_AFTER_SECONDS)
    return min(jittered, _MAX_RETRY_AFTER_SECONDS)


class EventQueue:
    """Thread-safe, byte- and count-bounded FIFO event queue."""

    def __init__(self, max_events: int, max_bytes: int, max_event_bytes: int) -> None:
        self._max_events = max(1, max_events)
        self._max_bytes = max(1024, max_bytes)
        self._max_event_bytes = max(1024, max_event_bytes)
        self._items: deque[tuple[dict[str, Any], int]] = deque()
        self._current_bytes = 0
        self._dropped = 0
        self._enqueued = 0
        self._lock = threading.Lock()

    def enqueue(self, event: dict[str, Any]) -> bool:
        try:
            serialized = json.dumps(event, separators=(",", ":"), default=str).encode(
                "utf-8"
            )
        except Exception:
            with self._lock:
                self._dropped += 1
            return False

        candidate = event
        size = len(serialized)

        if size > self._max_event_bytes:
            candidate = {
                **event,
                "extra": {"__erris_trimmed__": True},
                "breadcrumbs": list(event.get("breadcrumbs") or [])[-5:],
            }
            try:
                serialized = json.dumps(
                    candidate, separators=(",", ":"), default=str
                ).encode("utf-8")
                size = len(serialized)
            except Exception:
                with self._lock:
                    self._dropped += 1
                return False
            if size > self._max_event_bytes:
                with self._lock:
                    self._dropped += 1
                return False

        if size > self._max_bytes:
            with self._lock:
                self._dropped += 1
            return False

        with self._lock:
            while len(self._items) >= self._max_events or (
                self._items and self._current_bytes + size > self._max_bytes
            ):
                _, evicted_size = self._items.popleft()
                self._current_bytes = max(0, self._current_bytes - evicted_size)
                self._dropped += 1

            self._items.append((candidate, size))
            self._current_bytes += size
            self._enqueued += 1
        return True

    def drain(self, max_batch_size: int) -> list[dict[str, Any]]:
        with self._lock:
            count = min(max(1, max_batch_size), len(self._items))
            batch: list[dict[str, Any]] = []
            for _ in range(count):
                ev, size = self._items.popleft()
                self._current_bytes = max(0, self._current_bytes - size)
                batch.append(ev)
            return batch

    def size(self) -> int:
        with self._lock:
            return len(self._items)

    def dropped(self) -> int:
        with self._lock:
            return self._dropped

    def enqueued(self) -> int:
        with self._lock:
            return self._enqueued

    def record_dropped(self, count: int = 1) -> None:
        with self._lock:
            self._dropped += count


class HttpTransport:
    def __init__(self, config: ErrisConfig) -> None:
        self._ingest_url = config.ingest_url
        self._api_key = config.api_key
        self._timeout = config.request_timeout_seconds

    def send(self, envelope: dict[str, Any]) -> TransportResult:
        try:
            body = json.dumps(envelope, separators=(",", ":"), default=str).encode(
                "utf-8"
            )
        except Exception as exc:
            return TransportResult(ok=False, retryable=False, error=str(exc))

        req = urllib.request.Request(
            self._ingest_url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Erris-Key": self._api_key,
                "X-Erris-SDK": f"{SDK_NAME}/{SDK_VERSION}",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                status = getattr(resp, "status", 202)
                return TransportResult(
                    ok=200 <= status < 300, status=status, retryable=False
                )
        except urllib.error.HTTPError as exc:
            retry_after = parse_retry_after(
                exc.headers.get("Retry-After") if exc.headers else None
            )
            return TransportResult(
                ok=False,
                status=exc.code,
                retryable=is_retryable_status(exc.code),
                retry_after_seconds=retry_after,
                error=f"HTTP {exc.code}",
            )
        except Exception as exc:
            return TransportResult(ok=False, retryable=True, error=str(exc))


class BatchWorker:
    """Background daemon worker that batches, flushes, and retries events without blocking the host."""

    def __init__(
        self,
        config: ErrisConfig,
        sender: Callable[[dict[str, Any]], TransportResult] | None = None,
    ) -> None:
        self._config = config
        self._queue = EventQueue(
            max_events=config.max_queue_events,
            max_bytes=config.max_queue_bytes,
            max_event_bytes=config.max_event_bytes,
        )
        self._transport = HttpTransport(config)
        self._sender = sender or self._transport.send
        self._retry_queue: deque[tuple[dict[str, Any], int, float]] = deque()

        self._cond = threading.Condition()
        self._flush_done = threading.Event()
        self._closed = False
        self._sent = 0
        self._retried = 0
        self._failed = 0

        self._thread = threading.Thread(
            target=self._run_loop,
            name="erris-sdk-worker",
            daemon=True,
        )
        self._thread.start()

    def enqueue(self, event: dict[str, Any]) -> bool:
        if self._closed:
            self._queue.record_dropped(1)
            return False
        added = self._queue.enqueue(event)
        if added and self._queue.size() >= self._config.max_batch_size:
            with self._cond:
                self._cond.notify_all()
        return added

    def flush(self, timeout: float | None = None) -> None:
        self._flush_done.clear()
        with self._cond:
            self._cond.notify_all()
        self._flush_done.wait(
            timeout=timeout
            if timeout is not None
            else self._config.shutdown_timeout_seconds
        )

    def shutdown(self, timeout: float | None = None) -> None:
        effective_timeout = (
            timeout if timeout is not None else self._config.shutdown_timeout_seconds
        )
        self.flush(timeout=effective_timeout)
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        self._thread.join(timeout=effective_timeout)

    def stats(self) -> dict[str, int]:
        return {
            "enqueued": self._queue.enqueued(),
            "sent": self._sent,
            "dropped": self._queue.dropped(),
            "retried": self._retried,
            "failed": self._failed,
            "queued": self._queue.size(),
        }

    def _run_loop(self) -> None:
        while True:
            try:
                with self._cond:
                    if (
                        not self._closed
                        and self._queue.size() < self._config.max_batch_size
                    ):
                        wait_for = self._next_wait_seconds()
                        self._cond.wait(timeout=wait_for)
                    should_stop = self._closed and self._queue.size() == 0

                self._drain_and_send()
                self._flush_done.set()

                if should_stop:
                    break
            except Exception:
                self._flush_done.set()
                if self._closed:
                    break

    def _next_wait_seconds(self) -> float:
        wait = self._config.flush_interval_seconds
        if self._retry_queue:
            next_due = min(item[2] for item in self._retry_queue)
            wait = min(wait, max(0.01, next_due - time.monotonic()))
        return wait

    def _drain_and_send(self) -> None:
        self._process_due_retries()
        while self._queue.size() > 0:
            batch = self._queue.drain(self._config.max_batch_size)
            if not batch:
                break
            envelope = {
                "sent_at": datetime.now(timezone.utc).isoformat(),
                "sdk": {"name": SDK_NAME, "version": SDK_VERSION},
                "events": batch,
            }
            self._send_envelope(envelope, attempt=1)

    def _send_envelope(self, envelope: dict[str, Any], attempt: int) -> None:
        result = self._sender(envelope)
        event_count = len(envelope.get("events") or [])
        if result.ok:
            self._sent += event_count
            return

        if result.retryable and attempt < self._config.max_retry_attempts:
            self._retried += event_count
            while len(self._retry_queue) >= self._config.max_retry_batches:
                evicted_env, _, _ = self._retry_queue.popleft()
                self._queue.record_dropped(len(evicted_env.get("events") or []))
            delay = compute_backoff_seconds(
                attempt,
                self._config.retry_base_delay_seconds,
                result.retry_after_seconds,
            )
            self._retry_queue.append((envelope, attempt + 1, time.monotonic() + delay))
            return

        self._failed += event_count

    def _process_due_retries(self) -> None:
        if not self._retry_queue:
            return
        now = time.monotonic()
        due: list[tuple[dict[str, Any], int]] = []
        remaining: deque[tuple[dict[str, Any], int, float]] = deque()
        while self._retry_queue:
            env, attempt, due_at = self._retry_queue.popleft()
            if due_at <= now:
                due.append((env, attempt))
            else:
                remaining.append((env, attempt, due_at))
        self._retry_queue = remaining

        for env, attempt in due:
            self._send_envelope(env, attempt=attempt)
