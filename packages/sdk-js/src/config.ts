import type { ErrisEventV1, Platform } from "./types.js";

export const SDK_NAME = "@erris/sdk";
export const SDK_VERSION = "0.1.0";

export interface ErrisConfig {
  /** Project API key for ingestion authentication. */
  apiKey: string;
  /** Base URL of the Erris API, e.g. https://api.erris.dev */
  endpoint: string;
  /** Deployment environment, e.g. production, staging, development */
  environment?: string;
  /** Release identifier (semver or git SHA). */
  release?: string;
  /** Runtime platform override. Auto-detected when omitted. */
  platform?: Platform;
  /** Enable or disable SDK capture/transmission. Default: true. */
  enabled?: boolean;
  /** Maximum breadcrumbs retained in ring buffer. Default: 30. */
  maxBreadcrumbs?: number;
  /** Maximum events per HTTP batch. Default: 20. */
  maxBatchSize?: number;
  /** Periodic flush interval in ms. Default: 5000. */
  flushIntervalMs?: number;
  /** Maximum queued events before dropping oldest. Default: 100. */
  maxQueueEvents?: number;
  /** Maximum total queued bytes before dropping oldest. Default: 1048576 (1 MB). */
  maxQueueBytes?: number;
  /** Maximum serialized size per event in bytes. Default: 65536 (64 KB). */
  maxEventBytes?: number;
  /** HTTP request timeout in ms. Default: 5000. */
  requestTimeoutMs?: number;
  /** Maximum transport attempts (initial + retries). Default: 3. */
  maxRetryAttempts?: number;
  /** Base retry delay in ms for exponential backoff. Default: 500. */
  retryBaseDelayMs?: number;
  /** Maximum retry batches retained in memory. Default: 20. */
  maxRetryQueueBatches?: number;
  /** Maximum time to wait for final flush on shutdown in ms. Default: 2000. */
  shutdownTimeoutMs?: number;
  /** Maximum recursion depth for PII scrubber. Default: 8. */
  maxScrubDepth?: number;
  /** Additional sensitive key names to redact. */
  scrubKeys?: string[];
  /** Register global uncaught/unhandled error handlers. Default: true. */
  captureGlobalHandlers?: boolean;
  /** Optional hook to mutate or drop (return null) an event before scrubbing/queueing. */
  beforeSend?: (event: ErrisEventV1) => ErrisEventV1 | null;
  /** Optional internal debug logger (never logs secrets). */
  debug?: boolean;
}

export interface ResolvedErrisConfig {
  apiKey: string;
  endpoint: string;
  ingestUrl: string;
  environment: string;
  release?: string;
  platform: Platform;
  enabled: boolean;
  maxBreadcrumbs: number;
  maxBatchSize: number;
  flushIntervalMs: number;
  maxQueueEvents: number;
  maxQueueBytes: number;
  maxEventBytes: number;
  requestTimeoutMs: number;
  maxRetryAttempts: number;
  retryBaseDelayMs: number;
  maxRetryQueueBatches: number;
  shutdownTimeoutMs: number;
  maxScrubDepth: number;
  scrubKeys: string[];
  captureGlobalHandlers: boolean;
  beforeSend?: (event: ErrisEventV1) => ErrisEventV1 | null;
  debug: boolean;
}

export function detectPlatform(): Platform {
  if (typeof window !== "undefined" && typeof document !== "undefined") {
    return "browser";
  }
  if (
    typeof process !== "undefined" &&
    typeof process.versions !== "undefined" &&
    typeof process.versions.node === "string"
  ) {
    return "node";
  }
  return "javascript";
}

function clampPositiveInt(value: number | undefined, fallback: number, max?: number): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) {
    return fallback;
  }
  const floored = Math.floor(value);
  return max !== undefined ? Math.min(floored, max) : floored;
}

export function resolveConfig(config: ErrisConfig): ResolvedErrisConfig {
  const apiKey = typeof config.apiKey === "string" ? config.apiKey.trim() : "";
  const rawEndpoint = typeof config.endpoint === "string" ? config.endpoint.trim() : "";
  const endpoint = rawEndpoint.replace(/\/+$/, "");

  if (!apiKey) {
    throw new Error("Erris SDK: 'apiKey' is required.");
  }
  if (!endpoint) {
    throw new Error("Erris SDK: 'endpoint' is required.");
  }

  return {
    apiKey,
    endpoint,
    ingestUrl: `${endpoint}/api/v1/events`,
    environment: config.environment?.trim() || "production",
    release: config.release?.trim() || undefined,
    platform: config.platform ?? detectPlatform(),
    enabled: config.enabled ?? true,
    maxBreadcrumbs: clampPositiveInt(config.maxBreadcrumbs, 30, 100),
    maxBatchSize: clampPositiveInt(config.maxBatchSize, 20, 50),
    flushIntervalMs: clampPositiveInt(config.flushIntervalMs, 5000),
    maxQueueEvents: clampPositiveInt(config.maxQueueEvents, 100, 1000),
    maxQueueBytes: clampPositiveInt(config.maxQueueBytes, 1024 * 1024),
    maxEventBytes: clampPositiveInt(config.maxEventBytes, 65536, 262144),
    requestTimeoutMs: clampPositiveInt(config.requestTimeoutMs, 5000),
    maxRetryAttempts: clampPositiveInt(config.maxRetryAttempts, 3, 10),
    retryBaseDelayMs: clampPositiveInt(config.retryBaseDelayMs, 500),
    maxRetryQueueBatches: clampPositiveInt(config.maxRetryQueueBatches, 20, 100),
    shutdownTimeoutMs: clampPositiveInt(config.shutdownTimeoutMs, 2000),
    maxScrubDepth: clampPositiveInt(config.maxScrubDepth, 8, 20),
    scrubKeys: Array.isArray(config.scrubKeys) ? config.scrubKeys : [],
    captureGlobalHandlers: config.captureGlobalHandlers ?? true,
    beforeSend: config.beforeSend,
    debug: config.debug ?? false,
  };
}
