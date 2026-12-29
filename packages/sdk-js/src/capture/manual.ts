import { SDK_NAME, SDK_VERSION, type ResolvedErrisConfig } from "../config.js";
import type {
  Breadcrumb,
  CaptureContext,
  ErrisEventV1,
  EventLevel,
  RuntimeContexts,
} from "../types.js";
import { generateEventId, normalizeError } from "./exceptions.js";

export function collectRuntimeContexts(): RuntimeContexts {
  const contexts: RuntimeContexts = {};

  if (
    typeof process !== "undefined" &&
    typeof process.versions === "object" &&
    process.versions !== null &&
    typeof process.versions.node === "string"
  ) {
    contexts.runtime = {
      name: "node",
      version: process.versions.node,
    };
    if (typeof process.platform === "string") {
      contexts.os = { name: process.platform };
    }
  } else if (typeof navigator !== "undefined" && typeof navigator.userAgent === "string") {
    contexts.browser = {
      name: "browser",
      version: navigator.userAgent,
    };
  }

  return contexts;
}

export interface BuildEventParams {
  config: ResolvedErrisConfig;
  breadcrumbs: Breadcrumb[];
  baseTags: Record<string, string>;
  baseExtra: Record<string, unknown>;
  baseRoute?: string;
  captureContext?: CaptureContext;
}

export function buildExceptionEvent(
  error: unknown,
  params: BuildEventParams,
): ErrisEventV1 {
  const { config, breadcrumbs, baseTags, baseExtra, baseRoute, captureContext } = params;
  const exception = normalizeError(error, captureContext?.mechanism);
  const route = captureContext?.route ?? baseRoute;

  const request = captureContext?.request
    ? { ...captureContext.request, ...(route && !captureContext.request.route ? { route } : {}) }
    : route
      ? { route }
      : undefined;

  return {
    schema_version: "1.0",
    event_id: generateEventId(),
    timestamp: new Date().toISOString(),
    level: captureContext?.level ?? "error",
    platform: config.platform,
    environment: config.environment,
    ...(config.release ? { release: config.release } : {}),
    exception,
    ...(request ? { request } : {}),
    breadcrumbs,
    contexts: collectRuntimeContexts(),
    tags: {
      ...baseTags,
      ...(captureContext?.tags ?? {}),
    },
    extra: {
      ...baseExtra,
      ...(captureContext?.extra ?? {}),
    },
    sdk: {
      name: SDK_NAME,
      version: SDK_VERSION,
    },
  };
}

export function buildMessageEvent(
  message: string,
  level: EventLevel,
  params: BuildEventParams,
): ErrisEventV1 {
  const { config, breadcrumbs, baseTags, baseExtra, baseRoute, captureContext } = params;
  const route = captureContext?.route ?? baseRoute;

  const request = captureContext?.request
    ? { ...captureContext.request, ...(route && !captureContext.request.route ? { route } : {}) }
    : route
      ? { route }
      : undefined;

  return {
    schema_version: "1.0",
    event_id: generateEventId(),
    timestamp: new Date().toISOString(),
    level: captureContext?.level ?? level,
    platform: config.platform,
    environment: config.environment,
    ...(config.release ? { release: config.release } : {}),
    exception: {
      type: "Message",
      value: message,
      mechanism: {
        type: captureContext?.mechanism?.type ?? "manual",
        handled: captureContext?.mechanism?.handled ?? true,
      },
      stacktrace: { frames: [] },
    },
    ...(request ? { request } : {}),
    breadcrumbs,
    contexts: collectRuntimeContexts(),
    tags: {
      ...baseTags,
      ...(captureContext?.tags ?? {}),
    },
    extra: {
      ...baseExtra,
      ...(captureContext?.extra ?? {}),
    },
    sdk: {
      name: SDK_NAME,
      version: SDK_VERSION,
    },
  };
}
