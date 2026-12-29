# `@erris/sdk`

Zero-dependency TypeScript SDK for Erris — Application Error Intelligence & AI-Assisted Debugging.

## Installation

```bash
npm install @erris/sdk
```

## Quick Start (Node.js / Browser)

```ts
import { init, captureException, addBreadcrumb, close } from "@erris/sdk";

init({
  apiKey: process.env.ERRIS_API_KEY!,
  endpoint: "https://api.erris.example.com",
  environment: process.env.NODE_ENV,
  release: "1.0.0",
});

addBreadcrumb({ category: "auth", message: "User signed in" });

try {
  // application logic
} catch (err) {
  captureException(err, { route: "/api/checkout" });
}

// Graceful shutdown
await close();
```

## Next.js Integration

### App Router (`instrumentation.ts` & Route Handlers)

```ts
// instrumentation.ts
import { init } from "@erris/sdk";
import { captureAppRouterError } from "@erris/sdk/nextjs/app-router";

export function register() {
  init({
    apiKey: process.env.ERRIS_API_KEY!,
    endpoint: process.env.ERRIS_API_URL!,
    platform: "nextjs-server",
  });
}

export const onRequestError = captureAppRouterError;
```

### Pages Router (`pages/api/*` & `pages/_error.tsx`)

```ts
import { withErrisApiHandler } from "@erris/sdk/nextjs/pages-router";

export default withErrisApiHandler(async (req, res) => {
  // handler logic
}, "/api/orders");
```
