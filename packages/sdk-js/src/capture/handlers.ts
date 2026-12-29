import type { CaptureContext } from "../types.js";

export type CaptureHandlerFn = (error: unknown, context?: CaptureContext) => void;

export class GlobalHandlers {
  private registered = false;
  private cleanups: Array<() => void> = [];

  register(onCapture: CaptureHandlerFn): void {
    if (this.registered) {
      return;
    }
    this.registered = true;

    // Node.js global handlers (guarded, zero node:* imports)
    if (
      typeof process !== "undefined" &&
      typeof process.on === "function" &&
      typeof process.off === "function"
    ) {
      const onUnhandledRejection = (reason: unknown): void => {
        try {
          onCapture(reason, {
            level: "error",
            mechanism: { type: "onunhandledrejection", handled: false },
          });
        } catch {
          // Never throw from global handler
        }
      };

      const onUncaughtExceptionMonitor = (error: Error): void => {
        try {
          onCapture(error, {
            level: "fatal",
            mechanism: { type: "uncaughtException", handled: false },
          });
        } catch {
          // Never throw from global handler
        }
      };

      process.on("unhandledRejection", onUnhandledRejection);
      process.on("uncaughtExceptionMonitor", onUncaughtExceptionMonitor);

      this.cleanups.push(() => {
        process.off("unhandledRejection", onUnhandledRejection);
        process.off("uncaughtExceptionMonitor", onUncaughtExceptionMonitor);
      });
    }

    // Browser global handlers
    if (
      typeof window !== "undefined" &&
      typeof window.addEventListener === "function" &&
      typeof window.removeEventListener === "function"
    ) {
      const onWindowError = (event: ErrorEvent): void => {
        try {
          const err = event.error ?? new Error(event.message || "Uncaught window error");
          onCapture(err, {
            level: "error",
            mechanism: { type: "onerror", handled: false },
          });
        } catch {
          // Never throw from global handler
        }
      };

      const onWindowRejection = (event: PromiseRejectionEvent): void => {
        try {
          onCapture(event.reason, {
            level: "error",
            mechanism: { type: "onunhandledrejection", handled: false },
          });
        } catch {
          // Never throw from global handler
        }
      };

      window.addEventListener("error", onWindowError);
      window.addEventListener("unhandledrejection", onWindowRejection);

      this.cleanups.push(() => {
        window.removeEventListener("error", onWindowError);
        window.removeEventListener("unhandledrejection", onWindowRejection);
      });
    }
  }

  unregister(): void {
    for (const cleanup of this.cleanups) {
      try {
        cleanup();
      } catch {
        // Ignore cleanup errors
      }
    }
    this.cleanups = [];
    this.registered = false;
  }

  isRegistered(): boolean {
    return this.registered;
  }
}
