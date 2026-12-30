"use client";

import type { ButtonHTMLAttributes, ReactNode } from "react";

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
type ButtonSize = "sm" | "md";

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-[#635BFF] text-white hover:bg-[#5146E5] border border-transparent",
  secondary:
    "bg-[#FFFFFF] text-[#171717] border border-[#EAEAEA] hover:bg-[#F7F7F8] hover:border-[#D4D4D8]",
  ghost:
    "bg-transparent text-[#737373] hover:text-[#171717] hover:bg-[#F7F7F8] border border-transparent",
  danger:
    "bg-[#DC2626]/8 text-[#DC2626] border border-[#DC2626]/25 hover:bg-[#DC2626]/12",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "h-7 px-2.5 text-xs gap-1.5",
  md: "h-8 px-3.5 text-[13px] gap-2",
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  children: ReactNode;
}

export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  disabled,
  className = "",
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      disabled={disabled || loading}
      className={`inline-flex items-center justify-center rounded-md font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#635BFF]/40 disabled:cursor-not-allowed disabled:opacity-50 ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${className}`}
      {...props}
    >
      {loading ? (
        <span className="inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" />
      ) : null}
      {children}
    </button>
  );
}

export interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  label: string;
  children: ReactNode;
}

export function IconButton({ label, className = "", children, ...props }: IconButtonProps) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`inline-flex h-7 w-7 items-center justify-center rounded-md border border-transparent text-[#737373] transition-colors duration-150 hover:bg-[#F7F7F8] hover:text-[#171717] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#635BFF]/40 ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}
