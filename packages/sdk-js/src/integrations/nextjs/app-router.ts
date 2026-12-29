import { captureException, getClient } from "../../index.js";
import type { CaptureContext } from "../../types.js";

export interface NextRequestLike {
  method?: string;
  url?: string;
  headers?: {
    get(name: string): string | null;
    forEach?(cb: (value: string, key: string) => void): void;
  };
}

export interface NextRequestErrorContext {
  routerKind?: "Pages Router" | "App Router";
  routePath?: string;
  routeType?: "render" | "route" | "action" | "middleware";
}

function extractHeaders(
  headers: NextRequestLike["headers"],
): Record<string, string> | undefined {
  if (!headers || typeof headers.forEach !== "function") return undefined;
  const out: Record<string, string> = {};
  headers.forEach((value, key) => {
    out[key] = value;
  });
  return out;
}

/**
 * Use inside Next.js `instrumentation.ts` `onRequestError` hook (App Router).
 */
export async function captureAppRouterError(
  error: unknown,
  request?: NextRequestLike,
  context?: NextRequestErrorContext,
): Promise<string | undefined> {
  const captureContext: CaptureContext = {
    level: "error",
    route: context?.routePath,
    mechanism: { type: "nextjs.app_router", handled: false },
    tags: {
      ...(context?.routerKind ? { router_kind: context.routerKind } : {}),
      ...(context?.routeType ? { route_type: context.routeType } : {}),
    },
    request: request
      ? {
          method: request.method,
          url: request.url,
          route: context?.routePath,
          headers: extractHeaders(request.headers),
        }
      : undefined,
  };

  const eventId = captureException(error, captureContext);
  await getClient()?.flush(1500);
  return eventId;
}

/**
 * Wrap a Next.js App Router Route Handler (e.g. `export const GET = withErrisRouteHandler(handler, "/api/orders")`).
 */
export function withErrisRouteHandler<
  TArgs extends [NextRequestLike, ...unknown[]],
  TResult,
>(
  handler: (...args: TArgs) => Promise<TResult> | TResult,
  routePath?: string,
): (...args: TArgs) => Promise<TResult> {
  return async (...args: TArgs): Promise<TResult> => {
    try {
      return await handler(...args);
    } catch (error) {
      await captureAppRouterError(error, args[0], {
        routerKind: "App Router",
        routePath,
        routeType: "route",
      });
      throw error;
    }
  };
}
