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
      className={`rounded-md border border-[#EAEAEA] ${
        elevated ? "bg-[#F7F7F8]" : "bg-[#FFFFFF]"
      } ${className}`}
    >
      {children}
    </div>
  );
}

type BadgeTone = "neutral" | "primary" | "danger" | "warning" | "success" | "info";

const BADGE_TONES: Record<BadgeTone, string> = {
  neutral: "bg-[#F7F7F8] text-[#737373] border-[#EAEAEA]",
  primary: "bg-[#635BFF]/8 text-[#635BFF] border-[#635BFF]/20",
  danger: "bg-[#DC2626]/8 text-[#DC2626] border-[#DC2626]/20",
  warning: "bg-[#D97706]/8 text-[#D97706] border-[#D97706]/20",
  success: "bg-[#16A34A]/8 text-[#16A34A] border-[#16A34A]/20",
  info: "bg-[#2563EB]/8 text-[#2563EB] border-[#2563EB]/20",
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
    <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#EAEAEA] pb-4">
      <div className="min-w-0">
        <h1 className="text-[17px] font-semibold tracking-tight text-[#171717]">{title}</h1>
        {description && <p className="mt-0.5 text-xs text-[#737373]">{description}</p>}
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
        <h2 className="text-[13px] font-semibold text-[#171717]">{title}</h2>
        {description && <p className="text-xs text-[#737373]">{description}</p>}
      </div>
      {actions}
    </div>
  );
}
