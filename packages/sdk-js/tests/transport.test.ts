import { describe, expect, it, vi } from "vitest";
import { normalizeError, parseStackTrace } from "../src/capture/exceptions.js";
import { resolveConfig } from "../src/config.js";
import { EventBatcher } from "../src/transport/batcher.js";
import { HttpTransport } from "../src/transport/http.js";
import { EventQueue } from "../src/transport/queue.js";
import type { ErrisEventV1 } from "../src/types.js";

function makeEvent(id: string, extraSize = 0): ErrisEventV1 {
  return {
    schema_version: "1.0",
    event_id: id,
    timestamp: new Date().toISOString(),
    level: "error",
    platform: "node",
    environment: "test",
    exception: {
      type: "Error",
      value: `Error ${id}`,
      mechanism: { type: "generic", handled: true },
      stacktrace: { frames: [] },
    },
    breadcrumbs: [],
    contexts: {},
    tags: {},
    extra: extraSize > 0 ? { pad: "x".repeat(extraSize) } : {},
    sdk: { name: "@erris/sdk", version: "0.1.0" },
  };
}

describe("Error normalization", () => {
  it("normalizes Error, string, and plain objects", () => {
    const err = new TypeError("bad input");
    const norm = normalizeError(err);
    expect(norm.type).toBe("TypeError");
    expect(norm.value).toBe("bad input");
    expect(norm.stacktrace.frames.length).toBeGreaterThan(0);

    expect(normalizeError("boom").value).toBe("boom");
    expect(normalizeError({ name: "CustomErr", message: "failed" }).type).toBe("CustomErr");
  });

  it("parses V8 stack frames and marks node_modules as not in_app", () => {
    const stack = [
      "Error: fail",
      "    at createOrder (/app/src/orders.ts:12:5)",
      "    at processTicksAndRejections (node:internal/process/task_queues:95:5)",
      "    at run (/app/node_modules/pkg/index.js:1:10)",
    ].join("\n");

    const frames = parseStackTrace(stack);
    expect(frames).toHaveLength(3);
    expect(frames[0]).toMatchObject({
      function: "createOrder",
      filename: "/app/src/orders.ts",
      lineno: 12,
      colno: 5,
      in_app: true,
    });
    expect(frames[1]?.in_app).toBe(false);
    expect(frames[2]?.in_app).toBe(false);
  });
});

describe("EventQueue", () => {
  it("drops oldest events when maxEvents or maxBytes is exceeded", () => {
    const queue = new EventQueue({
      maxEvents: 3,
      maxBytes: 100_000,
      maxEventBytes: 65_536,
    });

    queue.enqueue(makeEvent("1"));
    queue.enqueue(makeEvent("2"));
    queue.enqueue(makeEvent("3"));
    queue.enqueue(makeEvent("4"));

    expect(queue.size()).toBe(3);
    expect(queue.dropped()).toBe(1);
    const drained = queue.drain(10);
    expect(drained.map((e) => e.event_id)).toEqual(["2", "3", "4"]);
  });

  it("trims oversized events or drops if still above maxEventBytes", () => {
    const queue = new EventQueue({
      maxEvents: 10,
      maxBytes: 100_000,
      maxEventBytes: 1024,
    });

    const added = queue.enqueue(makeEvent("big", 2000));
    expect(added).toBe(true);
    const [drained] = queue.drain(1);
    expect(drained?.extra).toEqual({ __erris_trimmed__: true });
  });
});

describe("EventBatcher & Retry", () => {
  it("retries on 429 and 503 and succeeds on 202", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        new Response(null, { status: 429, headers: { "Retry-After": "0" } }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ accepted: 1 }), { status: 202 }));

    const config = resolveConfig({
      apiKey: "erris_test_key",
      endpoint: "https://api.erris.local",
      retryBaseDelayMs: 10,
      flushIntervalMs: 60_000,
      maxRetryAttempts: 3,
    });

    const transport = new HttpTransport({
      ingestUrl: config.ingestUrl,
      apiKey: config.apiKey,
      timeoutMs: config.requestTimeoutMs,
      fetchImpl: fetchMock,
    });

    const batcher = new EventBatcher(config, transport);
    batcher.enqueue(makeEvent("e1"));
    await batcher.flush();

    // Wait briefly for scheduled retries
    await new Promise((r) => setTimeout(r, 80));
    await batcher.flush();

    const stats = batcher.getStats();
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(stats.sent).toBe(1);
    expect(stats.retried).toBe(2);
    expect(stats.failed).toBe(0);
    await batcher.shutdown();
  });

  it("does not retry on 400, 401, or 403", async () => {
    for (const status of [400, 401, 403]) {
      const fetchMock = vi
        .fn<typeof fetch>()
        .mockResolvedValue(new Response(null, { status }));

      const config = resolveConfig({
        apiKey: "erris_test_key",
        endpoint: "https://api.erris.local",
        retryBaseDelayMs: 10,
        flushIntervalMs: 60_000,
      });

      const transport = new HttpTransport({
        ingestUrl: config.ingestUrl,
        apiKey: config.apiKey,
        timeoutMs: config.requestTimeoutMs,
        fetchImpl: fetchMock,
      });

      const batcher = new EventBatcher(config, transport);
      batcher.enqueue(makeEvent("e1"));
      await batcher.flush();

      const stats = batcher.getStats();
      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(stats.failed).toBe(1);
      expect(stats.retried).toBe(0);
      await batcher.shutdown();
    }
  });
});
