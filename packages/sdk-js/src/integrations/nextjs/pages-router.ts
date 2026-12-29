import { captureException, getClient } from "../../index.js";

export interface PagesApiRequestLike {
  method?: string;
  url?: string;
  headers?: Record<string, string | string[] | undefined>;
}

export interface PagesApiResponseLike {
  statusCode?: number;
}

function normalizeNodeHeaders(
  headers: PagesApiRequestLike["headers"],
): Record<string, string> | undefined {
  if (!headers) return undefined;
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(headers)) {
    if (typeof value === "string") {
      out[key] = value;
    } else if (Array.isArray(value)) {
      out[key] = value.join(", ");
    }
  }
  return out;
}

/**
 * Wrap a Next.js Pages Router API route (`pages/api/*.ts`).
 */
export function withErrisApiHandler<
  TReq extends PagesApiRequestLike,
  TRes extends PagesApiResponseLike,
  TResult,
>(
  handler: (req: TReq, res: TRes) => Promise<TResult> | TResult,
  routePath?: string,
): (req: TReq, res: TRes) => Promise<TResult> {
  return async (req: TReq, res: TRes): Promise<TResult> => {
    try {
      return await handler(req, res);
    } catch (error) {
      captureException(error, {
        level: "error",
        route: routePath ?? req.url,
        mechanism: { type: "nextjs.pages_router", handled: false },
        tags: { router_kind: "Pages Router" },
        request: {
          method: req.method,
          url: req.url,
          route: routePath ?? req.url,
          headers: normalizeNodeHeaders(req.headers),
        },
      });
      await getClient()?.flush(1500);
      throw error;
    }
  };
}

/**
 * Capture errors inside Next.js `pages/_error.tsx` `getInitialProps`.
 */
export async function capturePagesRouterError(
  error: unknown,
  routePath?: string,
): Promise<string | undefined> {
  const eventId = captureException(error, {
    level: "error",
    route: routePath,
    mechanism: { type: "nextjs.pages_error", handled: false },
    tags: { router_kind: "Pages Router" },
  });
  await getClient()?.flush(1500);
  return eventId;
}
