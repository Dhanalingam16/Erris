import type { Breadcrumb, BreadcrumbType, EventLevel } from "../types.js";

export interface BreadcrumbInput {
  category: string;
  type?: BreadcrumbType;
  level?: EventLevel;
  message?: string;
  data?: Record<string, unknown>;
  timestamp?: string;
}

/**
 * Fixed-size ring buffer for diagnostic breadcrumbs.
 * Prevents unbounded memory growth in long-running applications.
 */
export class BreadcrumbBuffer {
  private readonly buffer: Array<Breadcrumb | undefined>;
  private readonly capacity: number;
  private head = 0;
  private count = 0;

  constructor(capacity = 30) {
    this.capacity = Math.max(1, Math.floor(capacity));
    this.buffer = new Array<Breadcrumb | undefined>(this.capacity);
  }

  add(input: BreadcrumbInput): void {
    const crumb: Breadcrumb = {
      timestamp: input.timestamp ?? new Date().toISOString(),
      category: input.category || "default",
      type: input.type ?? "manual",
      level: input.level ?? "info",
      message: input.message,
      data: input.data,
    };

    const writeIndex = (this.head + this.count) % this.capacity;
    if (this.count < this.capacity) {
      this.buffer[writeIndex] = crumb;
      this.count += 1;
    } else {
      // Overwrite oldest entry and advance head
      this.buffer[this.head] = crumb;
      this.head = (this.head + 1) % this.capacity;
    }
  }

  addHttp(data: {
    method: string;
    url: string;
    statusCode?: number;
    durationMs?: number;
  }): void {
    const statusPart = data.statusCode !== undefined ? ` -> ${data.statusCode}` : "";
    this.add({
      category: "http",
      type: "http",
      level: data.statusCode !== undefined && data.statusCode >= 500 ? "error" : "info",
      message: `${data.method.toUpperCase()} ${data.url}${statusPart}`,
      data: {
        method: data.method.toUpperCase(),
        url: data.url,
        ...(data.statusCode !== undefined ? { status_code: data.statusCode } : {}),
        ...(data.durationMs !== undefined ? { duration_ms: data.durationMs } : {}),
      },
    });
  }

  addNavigation(from: string | undefined, to: string): void {
    this.add({
      category: "navigation",
      type: "navigation",
      level: "info",
      message: from ? `${from} -> ${to}` : `-> ${to}`,
      data: {
        ...(from !== undefined ? { from } : {}),
        to,
      },
    });
  }

  addLifecycle(event: string, data?: Record<string, unknown>): void {
    this.add({
      category: "lifecycle",
      type: "lifecycle",
      level: "info",
      message: event,
      data,
    });
  }

  snapshot(): Breadcrumb[] {
    const result: Breadcrumb[] = [];
    for (let i = 0; i < this.count; i += 1) {
      const item = this.buffer[(this.head + i) % this.capacity];
      if (item !== undefined) {
        result.push(item);
      }
    }
    return result;
  }

  size(): number {
    return this.count;
  }

  clear(): void {
    this.buffer.fill(undefined);
    this.head = 0;
    this.count = 0;
  }
}
