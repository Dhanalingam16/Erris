import { SDK_NAME, SDK_VERSION, type ResolvedErrisConfig } from "../config.js";
import type { ErrisEventV1, EventBatchEnvelope } from "../types.js";
import { HttpTransport } from "./http.js";
import { EventQueue } from "./queue.js";
import { computeBackoffMs } from "./retry.js";

interface PendingRetryBatch {
  envelope: EventBatchEnvelope;
  attempt: number;
  nextAttemptAt: number;
}

function unrefTimer(timer: ReturnType<typeof setTimeout> | ReturnType<typeof setInterval>): void {
  if (
    typeof timer === "object" &&
    timer !== null &&
    "unref" in timer &&
    typeof (timer as { unref?: () => void }).unref === "function"
  ) {
    (timer as { unref: () => void }).unref();
  }
}

export class EventBatcher {
  private readonly queue: EventQueue;
  private readonly transport: HttpTransport;
  private readonly config: ResolvedErrisConfig;
  private readonly retryQueue: PendingRetryBatch[] = [];

  private flushTimer: ReturnType<typeof setInterval> | undefined;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;
  private isFlushing = false;
  private activeFlushPromise: Promise<void> | undefined;
  private closed = false;

  private sentCount = 0;
  private retriedCount = 0;
  private failedCount = 0;

  constructor(config: ResolvedErrisConfig, transport: HttpTransport) {
    this.config = config;
    this.transport = transport;
    this.queue = new EventQueue({
      maxEvents: config.maxQueueEvents,
      maxBytes: config.maxQueueBytes,
      maxEventBytes: config.maxEventBytes,
    });
    this.startFlushTimer();
  }

  private startFlushTimer(): void {
    if (this.flushTimer !== undefined || this.closed) return;
    this.flushTimer = setInterval(() => {
      void this.flush();
    }, this.config.flushIntervalMs);
    unrefTimer(this.flushTimer);
  }

  enqueue(event: ErrisEventV1): boolean {
    if (this.closed) {
      this.queue.recordDropped(1);
      return false;
    }

    const added = this.queue.enqueue(event);
    if (added && this.queue.size() >= this.config.maxBatchSize) {
      void this.flush();
    }
    return added;
  }

  async flush(timeoutMs?: number): Promise<void> {
    const work = this.runFlush();
    if (timeoutMs === undefined || timeoutMs <= 0) {
      return work;
    }

    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeoutPromise = new Promise<void>((resolve) => {
      timer = setTimeout(resolve, timeoutMs);
      unrefTimer(timer);
    });

    try {
      await Promise.race([work, timeoutPromise]);
    } finally {
      if (timer !== undefined) {
        clearTimeout(timer);
      }
    }
  }

  flushWithBeacon(): boolean {
    const events = this.queue.drain(this.config.maxBatchSize);
    if (events.length === 0) return true;
    const envelope: EventBatchEnvelope = {
      sent_at: new Date().toISOString(),
      sdk: { name: SDK_NAME, version: SDK_VERSION },
      events,
    };
    const sent = this.transport.sendBeacon(envelope);
    if (sent) {
      this.sentCount += events.length;
    } else {
      void this.transport.send(envelope, true);
    }
    return sent;
  }

  private runFlush(): Promise<void> {
    if (this.isFlushing && this.activeFlushPromise) {
      return this.activeFlushPromise;
    }

    this.isFlushing = true;
    this.activeFlushPromise = (async () => {
      try {
        await this.processDueRetries();

        while (this.queue.size() > 0) {
          const batch = this.queue.drain(this.config.maxBatchSize);
          if (batch.length === 0) break;
          await this.sendBatch(batch, 1);
        }
      } finally {
        this.isFlushing = false;
        this.activeFlushPromise = undefined;
      }
    })();

    return this.activeFlushPromise;
  }

  private async sendBatch(events: ErrisEventV1[], attempt: number): Promise<void> {
    const envelope: EventBatchEnvelope = {
      sent_at: new Date().toISOString(),
      sdk: { name: SDK_NAME, version: SDK_VERSION },
      events,
    };

    const result = await this.transport.send(envelope);
    if (result.ok) {
      this.sentCount += events.length;
      return;
    }

    if (result.retryable && attempt < this.config.maxRetryAttempts) {
      this.retriedCount += events.length;
      this.scheduleRetry(envelope, attempt + 1, result.retryAfterMs);
      return;
    }

    this.failedCount += events.length;
  }

  private scheduleRetry(
    envelope: EventBatchEnvelope,
    nextAttempt: number,
    retryAfterMs?: number,
  ): void {
    // Bound retry storage
    while (this.retryQueue.length >= this.config.maxRetryQueueBatches) {
      const evicted = this.retryQueue.shift();
      if (evicted) {
        this.queue.recordDropped(evicted.envelope.events.length);
      }
    }

    const delayMs = computeBackoffMs(
      nextAttempt - 1,
      this.config.retryBaseDelayMs,
      retryAfterMs,
    );

    this.retryQueue.push({
      envelope,
      attempt: nextAttempt,
      nextAttemptAt: Date.now() + delayMs,
    });

    this.armRetryTimer(delayMs);
  }

  private armRetryTimer(delayMs: number): void {
    if (this.closed) return;
    if (this.retryTimer !== undefined) {
      clearTimeout(this.retryTimer);
    }
    this.retryTimer = setTimeout(() => {
      this.retryTimer = undefined;
      void this.processDueRetries();
    }, delayMs);
    unrefTimer(this.retryTimer);
  }

  private async processDueRetries(): Promise<void> {
    if (this.retryQueue.length === 0) return;

    const now = Date.now();
    const due: PendingRetryBatch[] = [];
    const remaining: PendingRetryBatch[] = [];

    for (const item of this.retryQueue) {
      if (item.nextAttemptAt <= now) {
        due.push(item);
      } else {
        remaining.push(item);
      }
    }

    this.retryQueue.length = 0;
    this.retryQueue.push(...remaining);

    for (const item of due) {
      const result = await this.transport.send(item.envelope);
      if (result.ok) {
        this.sentCount += item.envelope.events.length;
      } else if (result.retryable && item.attempt < this.config.maxRetryAttempts) {
        this.retriedCount += item.envelope.events.length;
        this.scheduleRetry(item.envelope, item.attempt + 1, result.retryAfterMs);
      } else {
        this.failedCount += item.envelope.events.length;
      }
    }
  }

  async shutdown(timeoutMs?: number): Promise<void> {
    this.closed = true;
    if (this.flushTimer !== undefined) {
      clearInterval(this.flushTimer);
      this.flushTimer = undefined;
    }
    if (this.retryTimer !== undefined) {
      clearTimeout(this.retryTimer);
      this.retryTimer = undefined;
    }
    await this.flush(timeoutMs ?? this.config.shutdownTimeoutMs);
  }

  getStats() {
    return {
      enqueued: this.queue.enqueued(),
      sent: this.sentCount,
      dropped: this.queue.dropped(),
      retried: this.retriedCount,
      failed: this.failedCount,
      queued: this.queue.size(),
      pendingRetries: this.retryQueue.length,
    };
  }
}
