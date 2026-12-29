import { afterEach, describe, expect, it, vi } from "vitest";
import {
  addBreadcrumb,
  captureException,
  captureMessage,
  close,
  flush,
  getStats,
  init,
  setExtra,
  setRoute,
  setTag,
} from "../src/index.js";
import {
  captureAppRouterError,
  withErrisRouteHandler,
} from "../src/integrations/nextjs/app-router.js";
import {
  capturePagesRouterError,
  withErrisApiHandler,
} from "../src/integrations/nextjs/pages-router.js";
import type { EventBatchEnvelope } from "../src/types.js";

describe("ErrisClient & Next.js Integrations", () => {
  afterEach(async () => {
    await close();
  });

  it("initializes, scrubs PII before queueing, batches, and shuts down cleanly", async () => {
    const receivedEnvelopes: EventBatchEnvelope[] = [];
    const fetchMock = vi.fn<typeof fetch>(async (_url, initOpts) => {
      const body = JSON.parse(String(initOpts?.body)) as EventBatchEnvelope;
      receivedEnvelopes.push(body);
      return new Response(JSON.stringify({ accepted: body.events.length }), { status: 202 });
    });

    init(
      {
        apiKey: "erris_live_123",
        endpoint: "https://api.erris.local",
        environment: "staging",
        release: "1.2.3",
        flushIntervalMs: 60_000,
        captureGlobalHandlers: false,
      },
      { fetchImpl: fetchMock },
    );

    setTag("service", "billing");
    setRoute("/api/pay");
    setExtra("authorization", "Bearer top-secret-value");
    addBreadcrumb({
      category: "http",
      message: "POST /charge for user@example.com",
      data: { token: "secret-abc" },
    });

    const eventId = captureException(new Error("Payment failed for user@example.com"));
    expect(eventId).toBeTruthy();

    captureMessage("Manual check", "warning");
    await flush();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const events = receivedEnvelopes[0]?.events ?? [];
    expect(events).toHaveLength(2);
    expect(events[0]?.extra.authorization).toBe("[REDACTED]");
    expect(events[0]?.exception.value).toBe("Payment failed for [REDACTED]");
    expect(events[0]?.breadcrumbs[0]?.message).toBe("POST /charge for [REDACTED]");
    expect(events[0]?.breadcrumbs[0]?.data?.token).toBe("[REDACTED]");
    expect(events[0]?.request?.route).toBe("/api/pay");
    expect(events[0]?.tags.service).toBe("billing");

    expect(getStats()?.sent).toBe(2);
    await close();
  });

  it("wraps Next.js App Router and Pages Router handlers and rethrows original error", async () => {
    const received: EventBatchEnvelope[] = [];
    const fetchMock = vi.fn<typeof fetch>(async (_url, initOpts) => {
      received.push(JSON.parse(String(initOpts?.body)) as EventBatchEnvelope);
      return new Response(JSON.stringify({ accepted: 1 }), { status: 202 });
    });

    init(
      {
        apiKey: "erris_live_123",
        endpoint: "https://api.erris.local",
        captureGlobalHandlers: false,
      },
      { fetchImpl: fetchMock },
    );

    const appHandler = withErrisRouteHandler(async () => {
      throw new Error("App router boom");
    }, "/api/app-orders");

    await expect(appHandler({ method: "POST", url: "https://app.local/api/app-orders" })).rejects.toThrow(
      "App router boom",
    );

    const pagesHandler = withErrisApiHandler(async () => {
      throw new Error("Pages router boom");
    }, "/api/pages-orders");

    await expect(
      pagesHandler({ method: "GET", url: "/api/pages-orders", headers: { authorization: "Bearer xyz" } }, {}),
    ).rejects.toThrow("Pages router boom");

    await captureAppRouterError(new Error("Direct app error"), undefined, {
      routePath: "/dashboard",
      routeType: "render",
    });
    await capturePagesRouterError(new Error("Direct pages error"), "/legacy");

    const allEvents = received.flatMap((env) => env.events);
    expect(allEvents).toHaveLength(4);
    expect(allEvents[1]?.request?.headers?.authorization).toBe("[REDACTED]");
  });
});
