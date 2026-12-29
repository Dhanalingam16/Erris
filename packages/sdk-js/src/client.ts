import { GlobalHandlers } from "./capture/handlers.js";
import { buildExceptionEvent, buildMessageEvent } from "./capture/manual.js";
import { resolveConfig, type ErrisConfig, type ResolvedErrisConfig } from "./config.js";
import { BreadcrumbBuffer, type BreadcrumbInput } from "./context/breadcrumbs.js";
import { PiiScrubber } from "./context/scrubber.js";
import { LifecycleManager } from "./lifecycle/shutdown.js";
import { EventBatcher } from "./transport/batcher.js";
import { HttpTransport } from "./transport/http.js";
import type { CaptureContext, ErrisEventV1, ErrisStats, EventLevel } from "./types.js";

export interface ErrisClientDependencies {
  fetchImpl?: typeof fetch;
}

export class ErrisClient {
  readonly config: ResolvedErrisConfig;
  private readonly breadcrumbs: BreadcrumbBuffer;
  private readonly scrubber: PiiScrubber;
  private readonly transport: HttpTransport;
  private readonly batcher: EventBatcher;
  private readonly handlers: GlobalHandlers;
  private readonly lifecycle: LifecycleManager;

  private tags: Record<string, string> = {};
  private extra: Record<string, unknown> = {};
  private route: string | undefined;
  private closed = false;

  constructor(config: ErrisConfig, deps: ErrisClientDependencies = {}) {
    this.config = resolveConfig(config);
    this.breadcrumbs = new BreadcrumbBuffer(this.config.maxBreadcrumbs);
    this.scrubber = new PiiScrubber({
      maxDepth: this.config.maxScrubDepth,
      extraDenyKeys: this.config.scrubKeys,
    });
    this.transport = new HttpTransport({
      ingestUrl: this.config.ingestUrl,
      apiKey: this.config.apiKey,
      timeoutMs: this.config.requestTimeoutMs,
      fetchImpl: deps.fetchImpl,
    });
    this.batcher = new EventBatcher(this.config, this.transport);
    this.handlers = new GlobalHandlers();
    this.lifecycle = new LifecycleManager();

    if (this.config.enabled) {
      if (this.config.captureGlobalHandlers) {
        this.handlers.register((err, ctx) => {
          this.captureException(err, ctx);
        });
      }

      this.lifecycle.register({
        onShutdown: () => this.close(),
        onPageHide: () => {
          try {
            this.batcher.flushWithBeacon();
          } catch {
            // DO NO HARM
          }
        },
      });
    }
  }

  captureException(error: unknown, context?: CaptureContext): string | undefined {
    if (!this.config.enabled || this.closed) {
      return undefined;
    }

    try {
      const event = buildExceptionEvent(error, {
        config: this.config,
        breadcrumbs: this.breadcrumbs.snapshot(),
        baseTags: this.tags,
        baseExtra: this.extra,
        baseRoute: this.route,
        captureContext: context,
      });
      return this.processAndEnqueue(event);
    } catch {
      return undefined;
    }
  }

  captureMessage(
    message: string,
    level: EventLevel = "info",
    context?: CaptureContext,
  ): string | undefined {
    if (!this.config.enabled || this.closed) {
      return undefined;
    }

    try {
      const event = buildMessageEvent(message, level, {
        config: this.config,
        breadcrumbs: this.breadcrumbs.snapshot(),
        baseTags: this.tags,
        baseExtra: this.extra,
        baseRoute: this.route,
        captureContext: context,
      });
      return this.processAndEnqueue(event);
    } catch {
      return undefined;
    }
  }

  private processAndEnqueue(event: ErrisEventV1): string | undefined {
    let candidate: ErrisEventV1 | null = event;
    if (this.config.beforeSend) {
      try {
        candidate = this.config.beforeSend(event);
      } catch {
        return undefined;
      }
      if (!candidate) {
        return undefined;
      }
    }

    // Scrub PII BEFORE queue insertion
    const scrubbed = this.scrubber.scrub(candidate);
    const queued = this.batcher.enqueue(scrubbed);
    return queued ? scrubbed.event_id : undefined;
  }

  addBreadcrumb(input: BreadcrumbInput): void {
    try {
      const scrubbedData = input.data ? this.scrubber.scrub(input.data) : undefined;
      this.breadcrumbs.add({
        ...input,
        data: scrubbedData,
      });
    } catch {
      // DO NO HARM
    }
  }

  setTag(key: string, value: string): void {
    this.tags[key] = value;
  }

  setTags(tags: Record<string, string>): void {
    Object.assign(this.tags, tags);
  }

  setExtra(key: string, value: unknown): void {
    this.extra[key] = value;
  }

  setRoute(route: string | undefined): void {
    this.route = route;
  }

  async flush(timeoutMs?: number): Promise<void> {
    try {
      await this.batcher.flush(timeoutMs);
    } catch {
      // DO NO HARM
    }
  }

  async close(timeoutMs?: number): Promise<void> {
    if (this.closed) return;
    this.closed = true;
    this.handlers.unregister();
    this.lifecycle.unregister();
    try {
      await this.batcher.shutdown(timeoutMs ?? this.config.shutdownTimeoutMs);
    } catch {
      // DO NO HARM
    }
  }

  getStats(): ErrisStats {
    const s = this.batcher.getStats();
    return {
      enqueued: s.enqueued,
      sent: s.sent,
      dropped: s.dropped,
      retried: s.retried,
      failed: s.failed,
    };
  }
}
