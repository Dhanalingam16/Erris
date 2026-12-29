"use client";

import type { Breadcrumb, ErrisEvent } from "@/lib/api";

export function StackTraceViewer({ event }: { event: ErrisEvent }) {
  const frames = event.stacktrace?.frames ?? [];
  const breadcrumbs: Breadcrumb[] = event.breadcrumbs ?? [];

  return (
    <div className="space-y-6">
      <section className="rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
        <h3 className="text-sm font-semibold">Stack Trace</h3>
        {frames.length === 0 ? (
          <p className="mt-3 text-sm text-zinc-500">No stack frames captured for this event.</p>
        ) : (
          <ul className="mt-3 divide-y divide-zinc-100 rounded-md border border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800">
            {frames.map((frame, idx) => (
              <li
                key={`${frame.filename ?? "unknown"}-${idx}`}
                className={`flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs font-mono ${
                  frame.in_app
                    ? "bg-indigo-50/50 dark:bg-indigo-950/20"
                    : "text-zinc-500 dark:text-zinc-400"
                }`}
              >
                <span className="font-semibold text-zinc-900 dark:text-zinc-100">
                  {frame.function || "<anonymous>"}
                </span>
                <span>
                  {frame.filename || "<unknown>"}
                  {frame.lineno !== undefined ? `:${frame.lineno}` : ""}
                  {frame.colno !== undefined ? `:${frame.colno}` : ""}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
        <h3 className="text-sm font-semibold">Sanitized Breadcrumbs ({breadcrumbs.length})</h3>
        {breadcrumbs.length === 0 ? (
          <p className="mt-3 text-sm text-zinc-500">No breadcrumbs recorded.</p>
        ) : (
          <ul className="mt-3 space-y-2">
            {breadcrumbs.map((crumb, idx) => (
              <li
                key={`${crumb.timestamp}-${idx}`}
                className="flex flex-col gap-1 rounded-md border border-zinc-200 px-3 py-2 text-xs dark:border-zinc-800 sm:flex-row sm:items-center sm:justify-between"
              >
                <div>
                  <span className="mr-2 rounded bg-zinc-100 px-1.5 py-0.5 font-mono text-[11px] dark:bg-zinc-800">
                    {crumb.category}
                  </span>
                  <span>{crumb.message || crumb.type}</span>
                </div>
                <span className="font-mono text-[11px] text-zinc-500">
                  {new Date(crumb.timestamp).toLocaleTimeString()}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="grid gap-4 md:grid-cols-2">
        <div className="rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
          <h3 className="text-sm font-semibold">Tags & Contexts</h3>
          <pre className="mt-3 overflow-x-auto rounded bg-zinc-100 p-3 text-xs dark:bg-zinc-950">
            {JSON.stringify({ tags: event.tags, contexts: event.contexts }, null, 2)}
          </pre>
        </div>
        <div className="rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
          <h3 className="text-sm font-semibold">Request & Extra (Sanitized)</h3>
          <pre className="mt-3 overflow-x-auto rounded bg-zinc-100 p-3 text-xs dark:bg-zinc-950">
            {JSON.stringify({ request: event.request, extra: event.extra }, null, 2)}
          </pre>
        </div>
      </section>
    </div>
  );
}
