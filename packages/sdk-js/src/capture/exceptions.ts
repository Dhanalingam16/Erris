import type { ExceptionMechanism, ExceptionPayload, StackFrame } from "../types.js";

const V8_STACK_LINE = /^\s*at\s+(?:(.*?)\s+\()?((?:file|https?|webpack-internal|node):\/\/[^)]+|[^():\s][^)]*?):(\d+):(\d+)\)?\s*$/;
const V8_ANONYMOUS_LINE = /^\s*at\s+([^():\s][^)]*?):(\d+):(\d+)\s*$/;
const GECKO_STACK_LINE = /^(.*?)@(.*?):(\d+):(\d+)$/;

function isInApp(filename: string | undefined): boolean {
  if (!filename) return false;
  if (
    filename.includes("node_modules") ||
    filename.startsWith("node:") ||
    filename.startsWith("internal/")
  ) {
    return false;
  }
  return true;
}

export function parseStackTrace(stack?: string, maxFrames = 50): StackFrame[] {
  if (!stack || typeof stack !== "string") {
    return [];
  }

  const frames: StackFrame[] = [];
  const lines = stack.split("\n");

  for (const line of lines) {
    if (frames.length >= maxFrames) break;
    const trimmed = line.trim();
    if (!trimmed) continue;

    let match = V8_STACK_LINE.exec(trimmed);
    if (match) {
      const fn = match[1]?.trim() || "<anonymous>";
      const filename = match[2]?.trim();
      const lineno = Number.parseInt(match[3] ?? "", 10);
      const colno = Number.parseInt(match[4] ?? "", 10);
      frames.push({
        filename,
        function: fn,
        lineno: Number.isFinite(lineno) ? lineno : undefined,
        colno: Number.isFinite(colno) ? colno : undefined,
        in_app: isInApp(filename),
      });
      continue;
    }

    match = V8_ANONYMOUS_LINE.exec(trimmed);
    if (match) {
      const filename = match[1]?.trim();
      const lineno = Number.parseInt(match[2] ?? "", 10);
      const colno = Number.parseInt(match[3] ?? "", 10);
      frames.push({
        filename,
        function: "<anonymous>",
        lineno: Number.isFinite(lineno) ? lineno : undefined,
        colno: Number.isFinite(colno) ? colno : undefined,
        in_app: isInApp(filename),
      });
      continue;
    }

    match = GECKO_STACK_LINE.exec(trimmed);
    if (match) {
      const fn = match[1]?.trim() || "<anonymous>";
      const filename = match[2]?.trim();
      const lineno = Number.parseInt(match[3] ?? "", 10);
      const colno = Number.parseInt(match[4] ?? "", 10);
      frames.push({
        filename,
        function: fn,
        lineno: Number.isFinite(lineno) ? lineno : undefined,
        colno: Number.isFinite(colno) ? colno : undefined,
        in_app: isInApp(filename),
      });
    }
  }

  return frames;
}

export function normalizeError(
  error: unknown,
  mechanism?: Partial<ExceptionMechanism>,
): ExceptionPayload {
  const resolvedMechanism: ExceptionMechanism = {
    type: mechanism?.type ?? "generic",
    handled: mechanism?.handled ?? true,
  };

  if (error instanceof Error) {
    return {
      type: error.name || "Error",
      value: error.message || String(error),
      mechanism: resolvedMechanism,
      stacktrace: {
        frames: parseStackTrace(error.stack),
      },
    };
  }

  if (typeof error === "string") {
    return {
      type: "Error",
      value: error,
      mechanism: resolvedMechanism,
      stacktrace: { frames: [] },
    };
  }

  if (error !== null && typeof error === "object") {
    const record = error as Record<string, unknown>;
    const type = typeof record.name === "string" && record.name ? record.name : "NonErrorException";
    let value = "Non-Error object thrown";
    if (typeof record.message === "string" && record.message) {
      value = record.message;
    } else {
      try {
        value = JSON.stringify(record);
      } catch {
        value = Object.prototype.toString.call(error);
      }
    }
    const stack = typeof record.stack === "string" ? record.stack : undefined;
    return {
      type,
      value,
      mechanism: resolvedMechanism,
      stacktrace: {
        frames: parseStackTrace(stack),
      },
    };
  }

  return {
    type: "NonErrorException",
    value: String(error),
    mechanism: resolvedMechanism,
    stacktrace: { frames: [] },
  };
}

export function generateEventId(): string {
  const cryptoObj = globalThis.crypto;
  if (cryptoObj && typeof cryptoObj.randomUUID === "function") {
    return cryptoObj.randomUUID();
  }
  // Safe fallback for environments without crypto.randomUUID
  const template = "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx";
  return template.replace(/[xy]/g, (ch) => {
    const r = (Math.random() * 16) | 0;
    const v = ch === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}
