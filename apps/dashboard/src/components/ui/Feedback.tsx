"use client";

import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { AlertCircle, Check, Copy } from "lucide-react";

interface ToastItem {
  id: number;
  message: string;
  tone: "info" | "success" | "danger";
}

interface ToastContextValue {
  notify: (message: string, tone?: ToastItem["tone"]) => void;
}

const ToastContext = createContext<ToastContextValue>({ notify: () => {} });

export function useToast() {
  return useContext(ToastContext);
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const notify = useCallback((message: string, tone: ToastItem["tone"] = "info") => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev.slice(-3), { id, message, tone }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3200);
  }, []);

  return (
    <ToastContext.Provider value={{ notify }}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed bottom-4 right-4 z-50 flex flex-col gap-2"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`pointer-events-auto rounded-md border px-3 py-2 text-xs font-medium shadow-lg ${
              t.tone === "danger"
                ? "border-[#EF5350]/40 bg-[#202631] text-[#EF5350]"
                : t.tone === "success"
                  ? "border-[#22C55E]/40 bg-[#202631] text-[#22C55E]"
                  : "border-[#272D38] bg-[#202631] text-[#F4F4F5]"
            }`}
          >
            {t.message}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <div className={`animate-pulse rounded bg-[#202631] ${className}`} />;
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-[#272D38] bg-[#171B24]/50 px-6 py-10 text-center">
      {icon && <div className="mb-3 text-[#71717A]">{icon}</div>}
      <h3 className="text-sm font-medium text-[#F4F4F5]">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-[#A1A1AA]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#EF5350]/30 bg-[#EF5350]/10 px-4 py-3 text-xs text-[#EF5350]"
    >
      <div className="flex items-center gap-2">
        <AlertCircle className="h-4 w-4 shrink-0" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="rounded border border-[#EF5350]/40 px-2.5 py-1 text-[11px] font-medium hover:bg-[#EF5350]/15"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function CopyButton({ value, label = "Copy" }: { value: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const { notify } = useToast();

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      notify("Copied to clipboard", "success");
      setTimeout(() => setCopied(false), 1800);
    } catch {
      notify("Clipboard access denied", "danger");
    }
  }

  return (
    <button
      type="button"
      onClick={handleCopy}
      className="inline-flex items-center gap-1 rounded border border-[#272D38] bg-[#202631] px-2 py-1 text-[11px] font-medium text-[#A1A1AA] transition-colors hover:text-[#F4F4F5]"
    >
      {copied ? <Check className="h-3 w-3 text-[#22C55E]" /> : <Copy className="h-3 w-3" />}
      {copied ? "Copied" : label}
    </button>
  );
}
