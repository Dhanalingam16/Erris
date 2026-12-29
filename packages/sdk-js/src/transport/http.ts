import { SDK_NAME, SDK_VERSION } from "../config.js";
import type { EventBatchEnvelope } from "../types.js";
import { isRetryableStatus, parseRetryAfterMs } from "./retry.js";

export interface TransportResult {
  ok: boolean;
  status?: number;
  retryable: boolean;
  retryAfterMs?: number;
  error?: string;
}

export interface HttpTransportOptions {
  ingestUrl: string;
  apiKey: string;
  timeoutMs: number;
  fetchImpl?: typeof fetch;
}

export class HttpTransport {
  private readonly ingestUrl: string;
  private readonly apiKey: string;
  private readonly timeoutMs: number;
  private readonly fetchImpl: typeof fetch | undefined;

  constructor(options: HttpTransportOptions) {
    this.ingestUrl = options.ingestUrl;
    this.apiKey = options.apiKey;
    this.timeoutMs = options.timeoutMs;
    this.fetchImpl = options.fetchImpl ?? (typeof globalThis.fetch === "function" ? globalThis.fetch.bind(globalThis) : undefined);
  }

  async send(envelope: EventBatchEnvelope, keepalive = false): Promise<TransportResult> {
    if (!this.fetchImpl) {
      return {
        ok: false,
        retryable: false,
        error: "fetch is not available in this runtime",
      };
    }

    const controller = typeof AbortController !== "undefined" ? new AbortController() : undefined;
    let timeoutId: ReturnType<typeof setTimeout> | undefined;

    if (controller) {
      timeoutId = setTimeout(() => controller.abort(), this.timeoutMs);
      if (
        typeof timeoutId === "object" &&
        timeoutId !== null &&
        "unref" in timeoutId &&
        typeof (timeoutId as { unref?: () => void }).unref === "function"
      ) {
        (timeoutId as { unref: () => void }).unref();
      }
    }

    try {
      const response = await this.fetchImpl(this.ingestUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Erris-Key": this.apiKey,
          "X-Erris-SDK": `${SDK_NAME}/${SDK_VERSION}`,
        },
        body: JSON.stringify(envelope),
        signal: controller?.signal,
        ...(keepalive ? { keepalive: true } : {}),
      });

      if (response.ok) {
        return {
          ok: true,
          status: response.status,
          retryable: false,
        };
      }

      const retryAfterMs = parseRetryAfterMs(response.headers?.get?.("Retry-After"));
      return {
        ok: false,
        status: response.status,
        retryable: isRetryableStatus(response.status),
        retryAfterMs,
        error: `HTTP ${response.status}`,
      };
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      return {
        ok: false,
        retryable: true,
        error: message,
      };
    } finally {
      if (timeoutId !== undefined) {
        clearTimeout(timeoutId);
      }
    }
  }

  sendBeacon(envelope: EventBatchEnvelope): boolean {
    if (typeof navigator === "undefined" || typeof navigator.sendBeacon !== "function") {
      return false;
    }
    try {
      const url = `${this.ingestUrl}?key=${encodeURIComponent(this.apiKey)}`;
      const blob = new Blob([JSON.stringify(envelope)], { type: "application/json" });
      return navigator.sendBeacon(url, blob);
    } catch {
      return false;
    }
  }
}
