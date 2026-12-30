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
        <label htmlFor={id} className="block text-xs font-medium text-[#171717]">
          {label}
        </label>
      )}
      <input
        id={id}
        className={`h-8 w-full rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-2.5 text-[13px] text-[#171717] placeholder:text-[#A3A3A3] transition-colors duration-150 focus:border-[#635BFF] focus:outline-none focus:ring-2 focus:ring-[#635BFF]/15 disabled:bg-[#F7F7F8] disabled:opacity-60 ${className}`}
        {...props}
      />
      {hint && <p className="text-[11px] text-[#737373]">{hint}</p>}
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
        <label htmlFor={id} className="block text-xs font-medium text-[#171717]">
          {label}
        </label>
      )}
      <select
        id={id}
        className={`h-8 w-full rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-2.5 text-[13px] text-[#171717] transition-colors duration-150 focus:border-[#635BFF] focus:outline-none focus:ring-2 focus:ring-[#635BFF]/15 disabled:bg-[#F7F7F8] disabled:opacity-60 ${className}`}
        {...props}
      >
        {children}
      </select>
    </div>
  );
}
