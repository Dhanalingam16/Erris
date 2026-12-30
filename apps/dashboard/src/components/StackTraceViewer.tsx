"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { CopyButton } from "@/components/ui/Feedback";
import { Tabs } from "@/components/ui/Overlay";
import { Badge, Card, SectionHeader } from "@/components/ui/Surface";
import type { Breadcrumb, ErrisEvent } from "@/lib/api";

export function StackTraceViewer({ event }: { event: ErrisEvent }) {
  const frames = event.stacktrace?.frames ?? [];
  const breadcrumbs: Breadcrumb[] = event.breadcrumbs ?? [];
  const [expandedFrame, setExpandedFrame] = useState<number | null>(0);
  const [contextTab, setContextTab] = useState("breadcrumbs");

  const stackText = frames
    .map(
      (f) =>
        `  at ${f.function || "<anonymous>"} (${f.filename || "<unknown>"}${
          f.lineno !== undefined ? `:${f.lineno}` : ""
        }${f.colno !== undefined ? `:${f.colno}` : ""})`,
    )
    .join("\n");

  return (
    <div className="space-y-4">
      <Card className="p-4">
        <SectionHeader
          title="Stack Trace"
          description={`${frames.length} captured frames`}
          actions={
            frames.length > 0 ? (
              <CopyButton
                value={`${event.exception_type}: ${event.exception_value}\n${stackText}`}
                label="Copy trace"
              />
            ) : undefined
          }
        />

        {frames.length === 0 ? (
          <p className="mt-3 text-xs text-[#737373]">No stack frames captured for this event.</p>
        ) : (
          <div className="mt-3 divide-y divide-[#EAEAEA] overflow-hidden rounded-md border border-[#EAEAEA] bg-[#FFFFFF]">
            {frames.map((frame, idx) => {
              const isOpen = expandedFrame === idx;
              return (
                <div key={`${frame.filename ?? "unknown"}-${idx}`}>
                  <button
                    type="button"
                    onClick={() => setExpandedFrame(isOpen ? null : idx)}
                    className={`flex w-full flex-wrap items-center justify-between gap-2 px-3 py-2 text-left font-mono text-xs transition-colors duration-150 hover:bg-[#F7F7F8] ${
                      frame.in_app ? "bg-[#635BFF]/[0.03]" : ""
                    }`}
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      {isOpen ? (
                        <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[#A3A3A3]" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[#A3A3A3]" />
                      )}
                      <span className="truncate font-semibold text-[#171717]">
                        {frame.function || "<anonymous>"}
                      </span>
                      {frame.in_app && <Badge tone="primary">in-app</Badge>}
                    </div>
                    <span className="truncate text-[#737373]">
                      {frame.filename || "<unknown>"}
                      {frame.lineno !== undefined ? `:${frame.lineno}` : ""}
                      {frame.colno !== undefined ? `:${frame.colno}` : ""}
                    </span>
                  </button>
                  {isOpen && (
                    <div className="border-t border-[#EAEAEA] bg-[#F7F7F8] px-8 py-2.5 font-mono text-[11px] text-[#737373]">
                      <div>File: {frame.filename || "unknown"}</div>
                      <div>
                        Function: {frame.function || "<anonymous>"} · Line: {frame.lineno ?? "—"} · Col:{" "}
                        {frame.colno ?? "—"} · In-App: {frame.in_app ? "true" : "false"}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <Card className="p-4">
        <Tabs
          activeId={contextTab}
          onChange={setContextTab}
          items={[
            { id: "breadcrumbs", label: "Breadcrumbs", count: breadcrumbs.length },
            { id: "request", label: "Request & Environment" },
            { id: "tags", label: "Tags & Extra" },
          ]}
        />

        {contextTab === "breadcrumbs" && (
          <div className="mt-3">
            {breadcrumbs.length === 0 ? (
              <p className="text-xs text-[#737373]">No breadcrumbs recorded for this event.</p>
            ) : (
              <ul className="divide-y divide-[#EAEAEA] rounded-md border border-[#EAEAEA] bg-[#FAFAFA]">
                {breadcrumbs.map((crumb, idx) => (
                  <li
                    key={`${crumb.timestamp}-${idx}`}
                    className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs"
                  >
                    <div className="flex items-center gap-2">
                      <Badge tone="neutral">{crumb.category}</Badge>
                      <span className="text-[#171717]">{crumb.message || crumb.type}</span>
                    </div>
                    <span className="font-mono text-[11px] text-[#A3A3A3]">
                      {new Date(crumb.timestamp).toLocaleTimeString()}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {contextTab === "request" && (
          <pre className="mt-3 overflow-x-auto rounded-md border border-[#EAEAEA] bg-[#F7F7F8] p-3 font-mono text-xs text-[#171717]">
            {JSON.stringify(
              {
                environment: event.environment,
                route: event.route,
                request: event.request,
                contexts: event.contexts,
              },
              null,
              2,
            )}
          </pre>
        )}

        {contextTab === "tags" && (
          <pre className="mt-3 overflow-x-auto rounded-md border border-[#EAEAEA] bg-[#F7F7F8] p-3 font-mono text-xs text-[#171717]">
            {JSON.stringify({ tags: event.tags, extra: event.extra }, null, 2)}
          </pre>
        )}
      </Card>
    </div>
  );
}
