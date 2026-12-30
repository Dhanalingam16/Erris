"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, CheckCircle2, EyeOff, RotateCcw, Sparkles } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { OccurrenceChart } from "@/components/OccurrenceChart";
import { StackTraceViewer } from "@/components/StackTraceViewer";
import { Button } from "@/components/ui/Button";
import { CopyButton, ErrorState, Skeleton, useToast } from "@/components/ui/Feedback";
import { Badge, Card } from "@/components/ui/Surface";
import { api, ApiError, type ErrisEvent, type InvestigationRecord, type IssueDetail } from "@/lib/api";

export default function IssueDetailPage() {
  const { projectId, issueId } = useParams<{ projectId: string; issueId: string }>();
  const { notify } = useToast();
  const [detail, setDetail] = useState<IssueDetail | null>(null);
  const [events, setEvents] = useState<ErrisEvent[]>([]);
  const [investigations, setInvestigations] = useState<InvestigationRecord[]>([]);
  const [investigating, setInvestigating] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadIssue = useCallback(async () => {
    if (!projectId || !issueId) return;
    setLoading(true);
    setError(null);
    try {
      const [d, evs, invs] = await Promise.all([
        api.getIssueDetail(projectId, issueId),
        api.listIssueEvents(projectId, issueId),
        api.listInvestigations(projectId, issueId),
      ]);
      setDetail(d);
      setEvents(evs);
      setInvestigations(invs);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load issue details");
    } finally {
      setLoading(false);
    }
  }, [projectId, issueId]);

  useEffect(() => {
    void loadIssue();
  }, [loadIssue]);

  async function handleStatusChange(nextStatus: string) {
    if (!projectId || !issueId) return;
    try {
      const updated = await api.updateIssue(projectId, issueId, { status: nextStatus });
      setDetail((prev) => (prev ? { ...prev, issue: updated } : prev));
      notify(`Issue marked ${nextStatus}`, "success");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update issue status");
    }
  }

  async function handleInvestigate() {
    if (!projectId || !issueId) return;
    setAiError(null);
    setInvestigating(true);
    try {
      const record = await api.investigateIssue(projectId, issueId);
      setInvestigations((prev) => [record, ...prev]);
      notify("AI investigation complete", "success");
    } catch (err) {
      setAiError(err instanceof ApiError ? err.message : "AI investigation failed");
    } finally {
      setInvestigating(false);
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

  const latestAi = investigations[0];

  return (
    <AppShell
      projectId={projectId}
      breadcrumbs={[
        { label: "Project", href: `/projects/${projectId}` },
        { label: "Issues", href: `/projects/${projectId}/issues` },
        { label: issue ? issue.title.slice(0, 32) : "Issue Detail" },
      ]}
      headerActions={
        <Link href={`/projects/${projectId}/issues`}>
          <Button size="sm" variant="ghost">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Issues
          </Button>
        </Link>
      }
    >
      <div className="space-y-5">
        {error && <ErrorState message={error} onRetry={loadIssue} />}

        {loading || !issue ? (
          <Card className="space-y-3 p-5">
            <Skeleton className="h-6 w-2/3" />
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="h-32 w-full" />
          </Card>
        ) : (
          <>
            {/* Issue Header */}
            <Card className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="danger">{latest?.exception_type ?? issue.level}</Badge>
                    <Badge
                      tone={
                        issue.status === "resolved"
                          ? "success"
                          : issue.status === "unresolved"
                            ? "danger"
                            : "neutral"
                      }
                      className="capitalize"
                    >
                      {issue.status}
                    </Badge>
                    <Badge tone="info">Verified Event Data</Badge>
                  </div>
                  <h1 className="text-[17px] font-semibold text-[#171717]">{issue.title}</h1>
                  {latest?.exception_value && (
                    <p className="font-mono text-xs text-[#737373]">{latest.exception_value}</p>
                  )}
                </div>

                <div className="flex flex-wrap gap-2">
                  {issue.status !== "resolved" ? (
                    <Button size="sm" variant="secondary" onClick={() => handleStatusChange("resolved")}>
                      <CheckCircle2 className="h-3.5 w-3.5 text-[#16A34A]" />
                      Resolve
                    </Button>
                  ) : (
                    <Button size="sm" variant="secondary" onClick={() => handleStatusChange("unresolved")}>
                      <RotateCcw className="h-3.5 w-3.5 text-[#D97706]" />
                      Reopen
                    </Button>
                  )}
                  {issue.status !== "ignored" && (
                    <Button size="sm" variant="ghost" onClick={() => handleStatusChange("ignored")}>
                      <EyeOff className="h-3.5 w-3.5" />
                      Ignore
                    </Button>
                  )}
                </div>
              </div>

              <div className="mt-4 grid gap-3 border-t border-[#EAEAEA] pt-4 sm:grid-cols-2 lg:grid-cols-5">
                <div>
                  <div className="text-[11px] text-[#A3A3A3]">Occurrences</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold text-[#171717]">
                    {issue.event_count}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-[#A3A3A3]">Affected Route</div>
                  <div className="mt-0.5 truncate font-mono text-xs text-[#171717]">
                    {latest?.route || latest?.request?.route || "—"}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-[#A3A3A3]">Environment</div>
                  <div className="mt-0.5 text-xs font-medium text-[#171717]">
                    {latest?.environment ?? "—"}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-[#A3A3A3]">Release</div>
                  <div className="mt-0.5 font-mono text-xs text-[#171717]">
                    {latest?.release_version ?? "—"}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-[#A3A3A3]">First / Last Seen</div>
                  <div className="mt-0.5 text-xs text-[#737373]">
                    {new Date(issue.first_seen).toLocaleDateString()} —{" "}
                    {new Date(issue.last_seen).toLocaleDateString()}
                  </div>
                </div>
              </div>
            </Card>

            {/* AI Diagnostics Panel */}
            <Card className="border-[#635BFF]/25 bg-[#FFFFFF] p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-[#635BFF]/10 text-[#635BFF]">
                    <Sparkles className="h-4 w-4" />
                  </span>
                  <div>
                    <div className="flex items-center gap-2">
                      <h2 className="text-sm font-semibold text-[#171717]">AI Diagnostics</h2>
                      <Badge tone="primary">AI-Generated Analysis</Badge>
                    </div>
                    <p className="text-xs text-[#737373]">
                      Probable root cause, stack trace evidence, and recommended fix
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  {latestAi && (
                    <CopyButton
                      label="Copy analysis"
                      value={`Root Cause: ${latestAi.result.root_cause}\n\nExplanation: ${latestAi.result.summary}\n\nFix: ${latestAi.result.suggested_fix}\n\nRegression Test: ${latestAi.result.suggested_regression_test}`}
                    />
                  )}
                  <Button size="sm" onClick={handleInvestigate} loading={investigating}>
                    <Sparkles className="h-3.5 w-3.5" />
                    {investigating ? "Investigating..." : latestAi ? "Re-run Analysis" : "Run AI Investigation"}
                  </Button>
                </div>
              </div>

              {aiError && (
                <div className="mt-4">
                  <ErrorState message={aiError} onRetry={handleInvestigate} />
                </div>
              )}

              {investigating && (
                <div className="mt-4 space-y-2.5 rounded-md border border-[#EAEAEA] bg-[#FAFAFA] p-4">
                  <Skeleton className="h-4 w-1/3" />
                  <Skeleton className="h-4 w-full" />
                  <Skeleton className="h-4 w-4/5" />
                </div>
              )}

              {!investigating && latestAi && (
                <div className="mt-4 space-y-4 rounded-md border border-[#EAEAEA] bg-[#FAFAFA] p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAEAEA] pb-2.5 text-[11px] text-[#737373]">
                    <span>
                      {latestAi.result.provider} / {latestAi.result.model} ·{" "}
                      {latestAi.result.total_tokens} tokens
                    </span>
                    <span>{new Date(latestAi.created_at).toLocaleString()}</span>
                  </div>

                  <div className="rounded border border-[#D97706]/25 bg-[#D97706]/8 px-3 py-2 text-xs text-[#D97706]">
                    {latestAi.result.source_code_notice}
                  </div>

                  <div className="grid gap-4 md:grid-cols-2">
                    <div className="space-y-1">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[#737373]">
                        Probable Root Cause
                      </div>
                      <p className="text-xs leading-relaxed text-[#171717]">
                        {latestAi.result.root_cause}
                      </p>
                    </div>
                    <div className="space-y-1">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[#737373]">
                        Explanation
                      </div>
                      <p className="text-xs leading-relaxed text-[#737373]">
                        {latestAi.result.summary}
                      </p>
                    </div>
                  </div>

                  {latestAi.result.stack_trace_evidence.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[#737373]">
                        Relevant Stack Trace Evidence
                      </div>
                      <ul className="space-y-1 font-mono text-xs text-[#635BFF]">
                        {latestAi.result.stack_trace_evidence.map((ev, i) => (
                          <li key={i}>• {ev}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <div className="grid gap-4 md:grid-cols-2">
                    <div className="space-y-1">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[#737373]">
                        Recommended Fix
                      </div>
                      <p className="text-xs leading-relaxed text-[#171717]">
                        {latestAi.result.suggested_fix}
                      </p>
                    </div>
                    <div className="space-y-1">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[#737373]">
                        Suggested Regression Test
                      </div>
                      <p className="text-xs leading-relaxed text-[#737373]">
                        {latestAi.result.suggested_regression_test}
                      </p>
                    </div>
                  </div>
                </div>
              )}
            </Card>

            <OccurrenceChart
              data={chartData}
              title="Event Timeline"
              description="Recent occurrences for this grouped issue"
            />

            {latest && <StackTraceViewer event={latest} />}
          </>
        )}
      </div>
    </AppShell>
  );
}
