import { ErrisClient, type ErrisClientDependencies } from "./client.js";
import type { ErrisConfig } from "./config.js";
import type { BreadcrumbInput } from "./context/breadcrumbs.js";
import type { CaptureContext, ErrisStats, EventLevel } from "./types.js";

export { ErrisClient } from "./client.js";
export type { ErrisClientDependencies } from "./client.js";
export type { ErrisConfig, ResolvedErrisConfig } from "./config.js";
export { SDK_NAME, SDK_VERSION } from "./config.js";
export { BreadcrumbBuffer, type BreadcrumbInput } from "./context/breadcrumbs.js";
export { PiiScrubber, scrubString, REDACTED, CIRCULAR_REF, MAX_DEPTH_MARKER } from "./context/scrubber.js";
export { normalizeError, parseStackTrace } from "./capture/exceptions.js";
export type {
  Breadcrumb,
  BreadcrumbType,
  CaptureContext,
  ErrisEventV1,
  ErrisStats,
  EventBatchEnvelope,
  EventLevel,
  ExceptionMechanism,
  ExceptionPayload,
  Platform,
  RequestContext,
  RuntimeContexts,
  SdkInfo,
  StackFrame,
} from "./types.js";

let defaultClient: ErrisClient | undefined;

export function init(config: ErrisConfig, deps?: ErrisClientDependencies): ErrisClient {
  if (defaultClient) {
    void defaultClient.close();
  }
  defaultClient = new ErrisClient(config, deps);
  return defaultClient;
}

export function getClient(): ErrisClient | undefined {
  return defaultClient;
}

export function captureException(error: unknown, context?: CaptureContext): string | undefined {
  return defaultClient?.captureException(error, context);
}

export function captureMessage(
  message: string,
  level: EventLevel = "info",
  context?: CaptureContext,
): string | undefined {
  return defaultClient?.captureMessage(message, level, context);
}

export function addBreadcrumb(input: BreadcrumbInput): void {
  defaultClient?.addBreadcrumb(input);
}

export function setTag(key: string, value: string): void {
  defaultClient?.setTag(key, value);
}

export function setExtra(key: string, value: unknown): void {
  defaultClient?.setExtra(key, value);
}

export function setRoute(route: string | undefined): void {
  defaultClient?.setRoute(route);
}

export async function flush(timeoutMs?: number): Promise<void> {
  if (defaultClient) {
    await defaultClient.flush(timeoutMs);
  }
}

export async function close(timeoutMs?: number): Promise<void> {
  if (defaultClient) {
    const client = defaultClient;
    defaultClient = undefined;
    await client.close(timeoutMs);
  }
}

export function getStats(): ErrisStats | undefined {
  return defaultClient?.getStats();
}
