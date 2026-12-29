export type EventLevel = "fatal" | "error" | "warning" | "info";

export type Platform =
  | "javascript"
  | "node"
  | "browser"
  | "nextjs-server"
  | "nextjs-edge"
  | "nextjs-client";

export type BreadcrumbType = "http" | "navigation" | "manual" | "lifecycle" | "default";

export interface StackFrame {
  filename?: string;
  function?: string;
  lineno?: number;
  colno?: number;
  in_app?: boolean;
}

export interface ExceptionMechanism {
  type: string;
  handled: boolean;
}

export interface ExceptionPayload {
  type: string;
  value: string;
  mechanism: ExceptionMechanism;
  stacktrace: {
    frames: StackFrame[];
  };
}

export interface Breadcrumb {
  timestamp: string;
  category: string;
  type: BreadcrumbType;
  level?: EventLevel;
  message?: string;
  data?: Record<string, unknown>;
}

export interface RequestContext {
  method?: string;
  url?: string;
  route?: string;
  headers?: Record<string, string>;
}

export interface RuntimeContexts {
  runtime?: { name: string; version?: string };
  os?: { name: string; version?: string };
  browser?: { name: string; version?: string };
  [key: string]: unknown;
}

export interface SdkInfo {
  name: string;
  version: string;
}

export interface ErrisEventV1 {
  schema_version: "1.0";
  event_id: string;
  timestamp: string;
  level: EventLevel;
  platform: Platform;
  environment: string;
  release?: string;
  exception: ExceptionPayload;
  request?: RequestContext;
  breadcrumbs: Breadcrumb[];
  contexts: RuntimeContexts;
  tags: Record<string, string>;
  extra: Record<string, unknown>;
  sdk: SdkInfo;
}

export interface EventBatchEnvelope {
  sent_at: string;
  sdk: SdkInfo;
  events: ErrisEventV1[];
}

export interface CaptureContext {
  level?: EventLevel;
  route?: string;
  tags?: Record<string, string>;
  extra?: Record<string, unknown>;
  request?: RequestContext;
  mechanism?: Partial<ExceptionMechanism>;
}

export interface ErrisStats {
  enqueued: number;
  sent: number;
  dropped: number;
  retried: number;
  failed: number;
}
