"use client";

import type { ReactNode } from "react";

export function Card({
  children,
  className = "",
  elevated = false,
}: {
  children: ReactNode;
  className?: string;
  elevated?: boolean;
}) {
  return (
    <div
      className={`rounded-lg border border-[#272D38] ${
        elevated ? "bg-[#202631]" : "bg-[#171B24]"
      } ${className}`}
    >
      {children}
    </div>
  );
}

type BadgeTone = "neutral" | "primary" | "danger" | "warning" | "success" | "info";

const BADGE_TONES: Record<BadgeTone, string> = {
  neutral: "bg-[#202631] text-[#A1A1AA] border-[#272D38]",
  primary: "bg-[rgba(139,92,246,0.12)] text-[#A78BFA] border-[#8B5CF6]/30",
  danger: "bg-[#EF5350]/12 text-[#EF5350] border-[#EF5350]/30",
  warning: "bg-[#F59E0B]/12 text-[#F59E0B] border-[#F59E0B]/30",
  success: "bg-[#22C55E]/12 text-[#22C55E] border-[#22C55E]/30",
  info: "bg-[#38BDF8]/12 text-[#38BDF8] border-[#38BDF8]/30",
};

export function Badge({
  tone = "neutral",
  className = "",
  children,
}: {
  tone?: BadgeTone;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-medium leading-none ${BADGE_TONES[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#272D38] pb-4">
      <div className="min-w-0">
        <h1 className="text-lg font-semibold tracking-tight text-[#F4F4F5]">{title}</h1>
        {description && <p className="mt-0.5 text-xs text-[#A1A1AA]">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function SectionHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h2 className="text-sm font-semibold text-[#F4F4F5]">{title}</h2>
        {description && <p className="text-xs text-[#71717A]">{description}</p>}
      </div>
      {actions}
    </div>
  );
}
