"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Activity, AlertTriangle, CheckCircle2, Tag, Terminal } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { OccurrenceChart } from "@/components/OccurrenceChart";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { CopyButton, EmptyState, ErrorState, Skeleton } from "@/components/ui/Feedback";
import { Badge, Card, PageHeader, SectionHeader } from "@/components/ui/Surface";
import { api, ApiError, type Issue, type Release } from "@/lib/api";

function levelTone(level: string): "danger" | "warning" | "info" | "neutral" {
  if (level === "fatal" || level === "error") return "danger";
  if (level === "warning") return "warning";
  if (level === "info") return "info";
  return "neutral";
}

function statusTone(status: string): "danger" | "success" | "neutral" {
  if (status === "unresolved") return "danger";
  if (status === "resolved") return "success";
  return "neutral";
}

export default function ProjectOverviewPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const router = useRouter();
  const [issues, setIssues] = useState<Issue[]>([]);
  const [releases, setReleases] = useState<Release[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
    try {
      const [issueList, releaseList] = await Promise.all([
        api.listIssues(projectId, { limit: 50 }),
        api.listReleases(projectId),
      ]);
      setIssues(issueList);
      setReleases(releaseList);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load project overview");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const unresolvedCount = issues.filter((i) => i.status === "unresolved").length;
  const resolvedCount = issues.filter((i) => i.status === "resolved").length;
  const totalEvents = issues.reduce((acc, i) => acc + i.event_count, 0);

  const activityByDay = new Map<string, number>();
  for (const issue of issues) {
    const day = new Date(issue.last_seen).toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
    });
    activityByDay.set(day, (activityByDay.get(day) ?? 0) + issue.event_count);
  }
  const chartData = Array.from(activityByDay.entries()).map(([label, count]) => ({
    label,
    count,
  }));

  const columns: Column<Issue>[] = [
    {
      key: "title",
      header: "Issue",
      render: (issue) => (
        <div className="min-w-0">
          <div className="truncate font-medium text-[#F4F4F5]">{issue.title}</div>
          <div className="truncate font-mono text-[11px] text-[#71717A]">
            {issue.culprit || "Unknown location"}
          </div>
        </div>
      ),
    },
    {
      key: "level",
      header: "Severity",
      render: (issue) => (
        <Badge tone={levelTone(issue.level)} className="capitalize">
          {issue.level}
        </Badge>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (issue) => (
        <Badge tone={statusTone(issue.status)} className="capitalize">
          {issue.status}
        </Badge>
      ),
    },
    {
      key: "events",
      header: "Events",
      align: "right",
      render: (issue) => <span className="font-mono text-xs text-[#F4F4F5]">{issue.event_count}</span>,
    },
    {
      key: "last_seen",
      header: "Last Seen",
      align: "right",
      render: (issue) => (
        <span className="text-xs text-[#71717A]">
          {new Date(issue.last_seen).toLocaleString()}
        </span>
      ),
    },
  ];

  const metrics = [
    {
      label: "Unresolved Issues",
      value: unresolvedCount,
      hint: "Active grouped errors",
      icon: AlertTriangle,
      tone: "text-[#EF5350]",
    },
    {
      label: "Total Events",
      value: totalEvents,
      hint: "Captured occurrences",
      icon: Activity,
      tone: "text-[#8B5CF6]",
    },
    {
      label: "Tracked Releases",
      value: releases.length,
      hint: "Versions with telemetry",
      icon: Tag,
      tone: "text-[#38BDF8]",
    },
    {
      label: "Resolved Issues",
      value: resolvedCount,
      hint: "Marked fixed",
      icon: CheckCircle2,
      tone: "text-[#22C55E]",
    },
  ];

  return (
    <AppShell
      projectId={projectId}
      breadcrumbs={[{ label: "Project" }, { label: "Overview" }]}
      headerActions={
        <Link href={`/projects/${projectId}/issues`}>
          <Button size="sm" variant="secondary">
            View All Issues
          </Button>
        </Link>
      }
    >
      <div className="space-y-6">
        <PageHeader
          title="Project Overview"
          description="Real-time error telemetry, grouped issues, and release activity"
        />

        {error && <ErrorState message={error} onRetry={loadData} />}

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {metrics.map((m) => {
            const Icon = m.icon;
            return (
              <Card key={m.label} className="p-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-[#A1A1AA]">{m.label}</span>
                  <Icon className={`h-4 w-4 ${m.tone}`} />
                </div>
                <div className="mt-2 text-2xl font-semibold tracking-tight text-[#F4F4F5]">
                  {loading ? <Skeleton className="h-7 w-14" /> : m.value}
                </div>
                <div className="mt-1 text-[11px] text-[#71717A]">{m.hint}</div>
              </Card>
            );
          })}
        </div>

        <OccurrenceChart
          data={chartData}
          title="Error Activity"
          description="Event volume grouped by latest occurrence date"
        />

        <div className="space-y-3">
          <SectionHeader
            title="Recent Issues"
            description="Click any issue to inspect stack traces and run AI diagnostics"
            actions={
              <Link
                href={`/projects/${projectId}/issues`}
                className="text-xs font-medium text-[#A78BFA] hover:underline"
              >
                Open Issues Explorer &rarr;
              </Link>
            }
          />

          {loading ? (
            <Card className="space-y-3 p-4">
              <Skeleton className="h-8 w-full" />
              <Skeleton className="h-8 w-full" />
              <Skeleton className="h-8 w-full" />
            </Card>
          ) : issues.length === 0 ? (
            <EmptyState
              icon={<Terminal className="h-7 w-7" />}
              title="No runtime errors captured yet"
              description="Install @erris/sdk in your application and point it at your Erris endpoint with a project API key."
              action={
                <div className="flex flex-col items-center gap-3">
                  <div className="flex items-center gap-2 rounded-md border border-[#272D38] bg-[#0B0D12] px-3 py-1.5 font-mono text-xs text-[#F4F4F5]">
                    <span>npm install @erris/sdk</span>
                    <CopyButton value="npm install @erris/sdk" />
                  </div>
                  <Link href={`/projects/${projectId}/settings`}>
                    <Button size="sm" variant="secondary">
                      Manage API Keys
                    </Button>
                  </Link>
                </div>
              }
            />
          ) : (
            <DataTable
              columns={columns}
              rows={issues.slice(0, 8)}
              rowKey={(i) => i.id}
              onRowClick={(i) => router.push(`/projects/${projectId}/issues/${i.id}`)}
            />
          )}
        </div>
      </div>
    </AppShell>
  );
}
