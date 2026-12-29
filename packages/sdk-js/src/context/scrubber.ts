export const REDACTED = "[REDACTED]";
export const CIRCULAR_REF = "[Circular]";
export const MAX_DEPTH_MARKER = "[MaxDepth]";

const DEFAULT_DENYLIST_KEYS = [
  "password",
  "passwd",
  "pwd",
  "secret",
  "token",
  "api_key",
  "apikey",
  "access_token",
  "refresh_token",
  "id_token",
  "authorization",
  "proxy-authorization",
  "cookie",
  "set-cookie",
  "x-api-key",
  "x-erris-key",
  "private_key",
  "client_secret",
  "credit_card",
  "card_number",
  "cvv",
  "cvc",
  "ssn",
  "pin",
];

const EMAIL_REGEX = /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g;
const BEARER_REGEX = /\bBearer\s+[A-Za-z0-9\-._~+/]+=*/gi;
const JWT_REGEX = /\beyJ[A-Za-z0-9_-]{4,}\.eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\b/g;
const CARD_CANDIDATE_REGEX = /\b(?:\d[ -]*?){13,19}\b/g;

export interface ScrubberOptions {
  maxDepth?: number;
  maxStringLength?: number;
  extraDenyKeys?: string[];
}

function luhnCheck(digits: string): boolean {
  let sum = 0;
  let shouldDouble = false;
  for (let i = digits.length - 1; i >= 0; i -= 1) {
    const ch = digits.charCodeAt(i) - 48;
    if (ch < 0 || ch > 9) return false;
    let d = ch;
    if (shouldDouble) {
      d *= 2;
      if (d > 9) d -= 9;
    }
    sum += d;
    shouldDouble = !shouldDouble;
  }
  return sum % 10 === 0;
}

export function scrubString(input: string, maxLength = 4096): string {
  let out = input
    .replace(BEARER_REGEX, `Bearer ${REDACTED}`)
    .replace(JWT_REGEX, REDACTED)
    .replace(EMAIL_REGEX, REDACTED)
    .replace(CARD_CANDIDATE_REGEX, (match) => {
      const digits = match.replace(/[^0-9]/g, "");
      if (digits.length >= 13 && digits.length <= 19 && luhnCheck(digits)) {
        return REDACTED;
      }
      return match;
    });

  if (out.length > maxLength) {
    out = `${out.slice(0, maxLength)}...[Truncated]`;
  }
  return out;
}

export class PiiScrubber {
  private readonly denySet: Set<string>;
  private readonly maxDepth: number;
  private readonly maxStringLength: number;

  constructor(options: ScrubberOptions = {}) {
    this.maxDepth = Math.max(1, options.maxDepth ?? 8);
    this.maxStringLength = Math.max(64, options.maxStringLength ?? 4096);
    this.denySet = new Set(
      [...DEFAULT_DENYLIST_KEYS, ...(options.extraDenyKeys ?? [])].map((k) =>
        k.toLowerCase().trim(),
      ),
    );
  }

  private isDeniedKey(key: string): boolean {
    const normalized = key.toLowerCase().trim();
    if (this.denySet.has(normalized)) {
      return true;
    }
    for (const denied of this.denySet) {
      if (normalized.includes(denied)) {
        return true;
      }
    }
    return false;
  }

  scrub<T>(value: T): T {
    const seen = new WeakSet<object>();
    return this.visit(value, 0, seen) as T;
  }

  private visit(value: unknown, depth: number, seen: WeakSet<object>): unknown {
    if (value === null || value === undefined) {
      return value;
    }

    const type = typeof value;
    if (type === "string") {
      return scrubString(value as string, this.maxStringLength);
    }
    if (type === "number" || type === "boolean") {
      return value;
    }
    if (type === "bigint") {
      return String(value);
    }
    if (type === "symbol" || type === "function") {
      return `[${type}]`;
    }

    if (value instanceof Date) {
      return Number.isNaN(value.getTime()) ? "[InvalidDate]" : value.toISOString();
    }

    if (value instanceof RegExp) {
      return value.toString();
    }

    if (depth >= this.maxDepth) {
      return MAX_DEPTH_MARKER;
    }

    const obj = value as object;
    if (seen.has(obj)) {
      return CIRCULAR_REF;
    }
    seen.add(obj);

    try {
      if (Array.isArray(value)) {
        const result: unknown[] = [];
        const limit = Math.min(value.length, 100);
        for (let i = 0; i < limit; i += 1) {
          result.push(this.visit(value[i], depth + 1, seen));
        }
        if (value.length > limit) {
          result.push(`[+${value.length - limit} items]`);
        }
        return result;
      }

      if (value instanceof Error) {
        return {
          name: scrubString(value.name, this.maxStringLength),
          message: scrubString(value.message, this.maxStringLength),
        };
      }

      const out: Record<string, unknown> = {};
      const entries = Object.entries(value as Record<string, unknown>);
      const limit = Math.min(entries.length, 100);
      for (let i = 0; i < limit; i += 1) {
        const entry = entries[i];
        if (!entry) continue;
        const [k, v] = entry;
        if (this.isDeniedKey(k)) {
          out[k] = REDACTED;
        } else {
          out[k] = this.visit(v, depth + 1, seen);
        }
      }
      if (entries.length > limit) {
        out.__erris_truncated_keys__ = entries.length - limit;
      }
      return out;
    } finally {
      seen.delete(obj);
    }
  }
}
