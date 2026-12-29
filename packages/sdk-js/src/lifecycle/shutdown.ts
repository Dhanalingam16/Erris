export interface LifecycleCallbacks {
  onShutdown: () => Promise<void>;
  onPageHide: () => void;
}

export class LifecycleManager {
  private registered = false;
  private cleanups: Array<() => void> = [];

  register(callbacks: LifecycleCallbacks): void {
    if (this.registered) {
      return;
    }
    this.registered = true;

    // Node.js lifecycle hooks (zero node:* imports)
    if (
      typeof process !== "undefined" &&
      typeof process.on === "function" &&
      typeof process.off === "function"
    ) {
      let shuttingDown = false;
      const handleExit = (): void => {
        if (shuttingDown) return;
        shuttingDown = true;
        void callbacks.onShutdown();
      };

      process.on("beforeExit", handleExit);
      process.on("SIGTERM", handleExit);
      process.on("SIGINT", handleExit);

      this.cleanups.push(() => {
        process.off("beforeExit", handleExit);
        process.off("SIGTERM", handleExit);
        process.off("SIGINT", handleExit);
      });
    }

    // Browser visibility & pagehide hooks
    if (
      typeof document !== "undefined" &&
      typeof document.addEventListener === "function" &&
      typeof document.removeEventListener === "function"
    ) {
      const onVisibilityChange = (): void => {
        if (document.visibilityState === "hidden") {
          callbacks.onPageHide();
        }
      };
      document.addEventListener("visibilitychange", onVisibilityChange);
      this.cleanups.push(() => {
        document.removeEventListener("visibilitychange", onVisibilityChange);
      });
    }

    if (
      typeof window !== "undefined" &&
      typeof window.addEventListener === "function" &&
      typeof window.removeEventListener === "function"
    ) {
      const onPageHide = (): void => {
        callbacks.onPageHide();
      };
      window.addEventListener("pagehide", onPageHide);
      this.cleanups.push(() => {
        window.removeEventListener("pagehide", onPageHide);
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
