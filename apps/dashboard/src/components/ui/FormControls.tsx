"use client";

import type { InputHTMLAttributes, ReactNode, SelectHTMLAttributes } from "react";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  hint?: string;
}

export function Input({ label, hint, id, className = "", ...props }: InputProps) {
  return (
    <div className="space-y-1.5">
      {label && (
        <label htmlFor={id} className="block text-xs font-medium text-[#A1A1AA]">
          {label}
        </label>
      )}
      <input
        id={id}
        className={`h-8 w-full rounded-md border border-[#272D38] bg-[#0B0D12] px-2.5 text-[13px] text-[#F4F4F5] placeholder:text-[#71717A] transition-colors focus:border-[#8B5CF6] focus:outline-none focus:ring-1 focus:ring-[#8B5CF6]/40 disabled:opacity-50 ${className}`}
        {...props}
      />
      {hint && <p className="text-[11px] text-[#71717A]">{hint}</p>}
    </div>
  );
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  children: ReactNode;
}

export function Select({ label, id, className = "", children, ...props }: SelectProps) {
  return (
    <div className="space-y-1.5">
      {label && (
        <label htmlFor={id} className="block text-xs font-medium text-[#A1A1AA]">
          {label}
        </label>
      )}
      <select
        id={id}
        className={`h-8 w-full rounded-md border border-[#272D38] bg-[#0B0D12] px-2.5 text-[13px] text-[#F4F4F5] transition-colors focus:border-[#8B5CF6] focus:outline-none focus:ring-1 focus:ring-[#8B5CF6]/40 disabled:opacity-50 ${className}`}
        {...props}
      >
        {children}
      </select>
    </div>
  );
}
