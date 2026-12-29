"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { OccurrenceChart } from "@/components/OccurrenceChart";
import { StackTraceViewer } from "@/components/StackTraceViewer";
import { api, ApiError, type ErrisEvent, type InvestigationRecord, type IssueDetail } from "@/lib/api";

export default function IssueDetailPage() {
  const { projectId, issueId } = useParams<{ projectId: string; issueId: string }>();
  const [detail, setDetail] = useState<IssueDetail | null>(null);
  const [events, setEvents] = useState<ErrisEvent[]>([]);
  const [investigations, setInvestigations] = useState<InvestigationRecord[]>([]);
  const [investigating, setInvestigating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!projectId || !issueId) return;
    Promise.all([
      api.getIssueDetail(projectId, issueId),
      api.listIssueEvents(projectId, issueId),
      api.listInvestigations(projectId, issueId),
    ])
      .then(([d, evs, invs]) => {
        setDetail(d);
        setEvents(evs);
        setInvestigations(invs);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Failed to load issue"));
  }, [projectId, issueId]);

  async function handleInvestigate() {
    if (!projectId || !issueId) return;
    setError(null);
    setInvestigating(true);
    try {
      const record = await api.investigateIssue(projectId, issueId);
      setInvestigations((prev) => [record, ...prev]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "AI investigation failed");
    } finally {
      setInvestigating(false);
    }
  }

  async function handleStatusChange(nextStatus: string) {
    if (!projectId || !issueId) return;
    try {
      const updated = await api.updateIssue(projectId, issueId, { status: nextStatus });
      setDetail((prev) => (prev ? { ...prev, issue: updated } : prev));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update issue status");
    }
  }

  const issue = detail?.issue;
  const latest = detail?.latest_event;

  const timelineBuckets = new Map<string, number>();
  for (const ev of events) {
    const label = new Date(ev.timestamp).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
    timelineBuckets.set(label, (timelineBuckets.get(label) ?? 0) + 1);
  }
  const chartData = Array.from(timelineBuckets.entries())
    .reverse()
    .map(([label, count]) => ({ label, count }));

  return (
    <AppShell projectId={projectId}>
      <div className="space-y-6">
        <Link
          href={`/projects/${projectId}/issues`}
          className="text-xs text-indigo-500 hover:underline"
        >
          &larr; Back to Issues
        </Link>

        {error && (
          <div role="alert" className="rounded-md bg-red-500/10 px-3 py-2 text-sm text-red-500">
            {error}
          </div>
        )}

        {!issue ? (
          <div className="text-sm text-zinc-500">Loading issue diagnostics...</div>
        ) : (
          <>
            <div className="flex flex-wrap items-start justify-between gap-4 rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="rounded bg-red-500/15 px-2 py-0.5 text-xs font-medium text-red-400">
                    {latest?.exception_type ?? issue.level}
                  </span>
                  <span className="rounded bg-zinc-100 px-2 py-0.5 text-xs capitalize dark:bg-zinc-800">
                    {issue.status}
                  </span>
                </div>
                <h1 className="text-xl font-semibold">{issue.title}</h1>
                {latest?.exception_value && (
                  <p className="text-sm text-zinc-600 dark:text-zinc-300">{latest.exception_value}</p>
                )}
              </div>

              <div className="flex gap-2">
                {issue.status !== "resolved" ? (
                  <button
                    type="button"
                    onClick={() => handleStatusChange("resolved")}
                    className="rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
                  >
                    Resolve
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => handleStatusChange("unresolved")}
                    className="rounded-md bg-amber-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-amber-500"
                  >
                    Reopen
                  </button>
                )}
                {issue.status !== "ignored" && (
                  <button
                    type="button"
                    onClick={() => handleStatusChange("ignored")}
                    className="rounded-md border border-zinc-300 px-3 py-1.5 text-xs font-medium hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
                  >
                    Ignore
                  </button>
                )}
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              <div className="rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
                <div className="text-xs text-zinc-500">Occurrences</div>
                <div className="mt-1 text-lg font-semibold">{issue.event_count}</div>
              </div>
              <div className="rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
                <div className="text-xs text-zinc-500">Affected Route</div>
                <div className="mt-1 truncate font-mono text-xs">
                  {latest?.route || latest?.request?.route || "—"}
                </div>
              </div>
              <div className="rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
                <div className="text-xs text-zinc-500">Environment</div>
                <div className="mt-1 text-sm font-medium">{latest?.environment ?? "—"}</div>
              </div>
              <div className="rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
                <div className="text-xs text-zinc-500">Release</div>
                <div className="mt-1 font-mono text-xs">{latest?.release_version ?? "—"}</div>
              </div>
              <div className="rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
                <div className="text-xs text-zinc-500">First / Last Seen</div>
                <div className="mt-1 text-xs">
                  {new Date(issue.first_seen).toLocaleDateString()} —{" "}
                  {new Date(issue.last_seen).toLocaleDateString()}
                </div>
              </div>
            </div>

            <OccurrenceChart data={chartData} title="Event Timeline" />

            <section className="rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-sm font-semibold">AI Debugging Investigation</h2>
                  <p className="text-xs text-zinc-500">
                    Analyze stack trace and diagnostic context with Erris AI
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleInvestigate}
                  disabled={investigating}
                  className="rounded-md bg-indigo-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
                >
                  {investigating ? "Investigating..." : "Run AI Investigation"}
                </button>
              </div>

              {investigations.length > 0 && (
                <div className="mt-4 space-y-4">
                  {investigations.map((inv) => (
                    <div
                      key={inv.id}
                      className="rounded-md border border-zinc-200 p-4 text-sm dark:border-zinc-800"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-500">
                        <span>
                          {inv.result.provider} / {inv.result.model} · {inv.result.total_tokens} tokens
                        </span>
                        <span>{new Date(inv.created_at).toLocaleString()}</span>
                      </div>
                      <p className="mt-2 text-xs text-amber-500">{inv.result.source_code_notice}</p>
                      <div className="mt-3 space-y-2 text-xs">
                        <p>
                          <strong>Summary:</strong> {inv.result.summary}
                        </p>
                        <p>
                          <strong>Root Cause:</strong> {inv.result.root_cause}
                        </p>
                        <p>
                          <strong>Suggested Fix:</strong> {inv.result.suggested_fix}
                        </p>
                        <p>
                          <strong>Regression Test:</strong> {inv.result.suggested_regression_test}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {latest && <StackTraceViewer event={latest} />}
          </>
        )}
      </div>
    </AppShell>
  );
}
