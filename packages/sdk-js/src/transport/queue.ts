import type { ErrisEventV1 } from "../types.js";

export interface QueuedEvent {
  event: ErrisEventV1;
  bytes: number;
}

export interface EventQueueOptions {
  maxEvents: number;
  maxBytes: number;
  maxEventBytes: number;
}

function byteLength(str: string): number {
  if (typeof TextEncoder !== "undefined") {
    return new TextEncoder().encode(str).byteLength;
  }
  return str.length * 2;
}

export class EventQueue {
  private readonly items: QueuedEvent[] = [];
  private readonly maxEvents: number;
  private readonly maxBytes: number;
  private readonly maxEventBytes: number;
  private currentBytes = 0;
  private droppedCount = 0;
  private enqueuedCount = 0;

  constructor(options: EventQueueOptions) {
    this.maxEvents = Math.max(1, options.maxEvents);
    this.maxBytes = Math.max(1024, options.maxBytes);
    this.maxEventBytes = Math.max(1024, options.maxEventBytes);
  }

  enqueue(event: ErrisEventV1): boolean {
    let serialized: string;
    try {
      serialized = JSON.stringify(event);
    } catch {
      this.droppedCount += 1;
      return false;
    }

    let bytes = byteLength(serialized);
    let candidate = event;

    // Attempt graceful trim of extra/breadcrumbs if single event exceeds maxEventBytes
    if (bytes > this.maxEventBytes) {
      candidate = {
        ...event,
        extra: { __erris_trimmed__: true },
        breadcrumbs: event.breadcrumbs.slice(-5),
      };
      try {
        serialized = JSON.stringify(candidate);
        bytes = byteLength(serialized);
      } catch {
        this.droppedCount += 1;
        return false;
      }

      if (bytes > this.maxEventBytes) {
        this.droppedCount += 1;
        return false;
      }
    }

    if (bytes > this.maxBytes) {
      this.droppedCount += 1;
      return false;
    }

    // Drop oldest events to satisfy count and byte bounds (backpressure)
    while (
      this.items.length >= this.maxEvents ||
      (this.items.length > 0 && this.currentBytes + bytes > this.maxBytes)
    ) {
      const evicted = this.items.shift();
      if (evicted) {
        this.currentBytes = Math.max(0, this.currentBytes - evicted.bytes);
        this.droppedCount += 1;
      }
    }

    this.items.push({ event: candidate, bytes });
    this.currentBytes += bytes;
    this.enqueuedCount += 1;
    return true;
  }

  drain(maxBatchSize: number): ErrisEventV1[] {
    const count = Math.min(Math.max(1, maxBatchSize), this.items.length);
    if (count === 0) {
      return [];
    }

    const drained = this.items.splice(0, count);
    let removedBytes = 0;
    const events: ErrisEventV1[] = [];

    for (const item of drained) {
      removedBytes += item.bytes;
      events.push(item.event);
    }
    this.currentBytes = Math.max(0, this.currentBytes - removedBytes);
    return events;
  }

  size(): number {
    return this.items.length;
  }

  bytes(): number {
    return this.currentBytes;
  }

  dropped(): number {
    return this.droppedCount;
  }

  enqueued(): number {
    return this.enqueuedCount;
  }

  recordDropped(count = 1): void {
    this.droppedCount += count;
  }

  clear(): void {
    this.items.length = 0;
    this.currentBytes = 0;
  }
}
