import { describe, expect, it } from "vitest";
import { BreadcrumbBuffer } from "../src/context/breadcrumbs.js";
import {
  CIRCULAR_REF,
  MAX_DEPTH_MARKER,
  PiiScrubber,
  REDACTED,
  scrubString,
} from "../src/context/scrubber.js";

describe("BreadcrumbBuffer", () => {
  it("keeps a bounded ring buffer of max 30 entries by default", () => {
    const buffer = new BreadcrumbBuffer(30);
    for (let i = 0; i < 45; i += 1) {
      buffer.add({ category: "log", message: `msg-${i}` });
    }
    const snap = buffer.snapshot();
    expect(snap).toHaveLength(30);
    expect(snap[0]?.message).toBe("msg-15");
    expect(snap[29]?.message).toBe("msg-44");
  });

  it("supports http, navigation, and lifecycle breadcrumbs", () => {
    const buffer = new BreadcrumbBuffer(10);
    buffer.addHttp({ method: "post", url: "/api/orders", statusCode: 500, durationMs: 42 });
    buffer.addNavigation("/cart", "/checkout");
    buffer.addLifecycle("app.ready");

    const snap = buffer.snapshot();
    expect(snap).toHaveLength(3);
    expect(snap[0]?.type).toBe("http");
    expect(snap[0]?.level).toBe("error");
    expect(snap[1]?.type).toBe("navigation");
    expect(snap[2]?.type).toBe("lifecycle");
  });
});

describe("PiiScrubber", () => {
  it("redacts sensitive keys, emails, bearer tokens, JWTs, and Luhn credit cards", () => {
    const scrubber = new PiiScrubber();
    const jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk";
    const input = {
      password: "super-secret-password",
      Authorization: "Bearer my-secret-token-123",
      nested: {
        userEmail: "Contact alice@example.com for details",
        payloadText: `Token is ${jwt}`,
        card: "4532 0151 1283 0366",
        notACard: "1234567890123456", // fails Luhn
      },
      customSecretField: "should-be-redacted",
    };

    const scrubbed = scrubber.scrub(input);
    expect(scrubbed.password).toBe(REDACTED);
    expect(scrubbed.Authorization).toBe(REDACTED);
    expect(scrubbed.customSecretField).toBe(REDACTED);
    expect(scrubbed.nested.userEmail).toBe(`Contact ${REDACTED} for details`);
    expect(scrubbed.nested.payloadText).toBe(`Token is ${REDACTED}`);
    expect(scrubbed.nested.card).toBe(REDACTED);
    expect(scrubbed.nested.notACard).toBe("1234567890123456");
    // Original object must not be mutated
    expect(input.password).toBe("super-secret-password");
  });

  it("handles circular references and enforces max depth", () => {
    const scrubber = new PiiScrubber({ maxDepth: 3 });
    const obj: Record<string, unknown> = { name: "root" };
    obj.self = obj;
    obj.deep = { a: { b: { c: "too-deep" } } };

    const scrubbed = scrubber.scrub(obj) as Record<string, unknown>;
    expect(scrubbed.name).toBe("root");
    expect(scrubbed.self).toBe(CIRCULAR_REF);
    expect(
      ((scrubbed.deep as Record<string, unknown>).a as Record<string, unknown>).b,
    ).toBe(MAX_DEPTH_MARKER);
  });

  it("truncates overly long strings", () => {
    const long = "a".repeat(200);
    const result = scrubString(long, 100);
    expect(result.length).toBeLessThan(120);
    expect(result).toContain("...[Truncated]");
  });
});
