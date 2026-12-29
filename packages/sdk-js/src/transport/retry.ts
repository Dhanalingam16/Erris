const MAX_RETRY_AFTER_MS = 60_000;

export function isRetryableStatus(status: number): boolean {
  if (status === 429) return true;
  if (status >= 500 && status < 600) return true;
  return false;
}

export function parseRetryAfterMs(headerValue: string | null | undefined): number | undefined {
  if (!headerValue) return undefined;
  const trimmed = headerValue.trim();
  if (!trimmed) return undefined;

  const seconds = Number(trimmed);
  if (Number.isFinite(seconds) && seconds >= 0) {
    return Math.min(Math.round(seconds * 1000), MAX_RETRY_AFTER_MS);
  }

  const parsedDate = Date.parse(trimmed);
  if (!Number.isNaN(parsedDate)) {
    const delta = parsedDate - Date.now();
    if (delta > 0) {
      return Math.min(delta, MAX_RETRY_AFTER_MS);
    }
    return 0;
  }

  return undefined;
}

export function computeBackoffMs(
  attempt: number,
  baseDelayMs: number,
  retryAfterMs?: number,
  randomFn: () => number = Math.random,
): number {
  const safeAttempt = Math.max(1, attempt);
  const exponential = baseDelayMs * Math.pow(2, safeAttempt - 1);
  // Equal jitter: [exponential / 2, exponential]
  const jittered = Math.round(exponential * (0.5 + 0.5 * randomFn()));
  if (retryAfterMs !== undefined && retryAfterMs > jittered) {
    return Math.min(retryAfterMs, MAX_RETRY_AFTER_MS);
  }
  return Math.min(jittered, MAX_RETRY_AFTER_MS);
}
