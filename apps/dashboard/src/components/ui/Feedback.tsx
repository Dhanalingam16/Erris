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
            className={`pointer-events-auto rounded-md border px-3 py-2 text-xs font-medium shadow-sm ${
              t.tone === "danger"
                ? "border-[#DC2626]/30 bg-[#FFFFFF] text-[#DC2626]"
                : t.tone === "success"
                  ? "border-[#16A34A]/30 bg-[#FFFFFF] text-[#16A34A]"
                  : "border-[#EAEAEA] bg-[#FFFFFF] text-[#171717]"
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
  return <div className={`animate-pulse rounded bg-[#F7F7F8] ${className}`} />;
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
    <div className="flex flex-col items-center justify-center rounded-md border border-dashed border-[#EAEAEA] bg-[#FAFAFA] px-6 py-10 text-center">
      {icon && <div className="mb-3 text-[#A3A3A3]">{icon}</div>}
      <h3 className="text-sm font-medium text-[#171717]">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-[#737373]">{description}</p>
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
      className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#DC2626]/25 bg-[#DC2626]/5 px-4 py-3 text-xs text-[#DC2626]"
    >
      <div className="flex items-center gap-2">
        <AlertCircle className="h-4 w-4 shrink-0" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="rounded border border-[#DC2626]/30 bg-[#FFFFFF] px-2.5 py-1 text-[11px] font-medium hover:bg-[#DC2626]/10"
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
      className="inline-flex items-center gap-1 rounded border border-[#EAEAEA] bg-[#FFFFFF] px-2 py-1 text-[11px] font-medium text-[#737373] transition-colors duration-150 hover:bg-[#F7F7F8] hover:text-[#171717]"
    >
      {copied ? <Check className="h-3 w-3 text-[#16A34A]" /> : <Copy className="h-3 w-3" />}
      {copied ? "Copied" : label}
    </button>
  );
}
