"use client";

import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, Search } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/Feedback";
import { Badge, Card, PageHeader } from "@/components/ui/Surface";
import { api, ApiError, type ErrisEvent, type Issue } from "@/lib/api";

interface EventRow extends ErrisEvent {
  issue_id: string;
  issue_title: string;
  level: string;
}

function levelTone(level: string): "danger" | "warning" | "info" | "neutral" {
  if (level === "fatal" || level === "error") return "danger";
  if (level === "warning") return "warning";
  if (level === "info") return "info";
  return "neutral";
}

export default function EventsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const router = useRouter();
  const [events, setEvents] = useState<EventRow[]>([]);
  const [query, setQuery] = useState("");
  const [envFilter, setEnvFilter] = useState("");
  const [levelFilter, setLevelFilter] = useState("");
  const [releaseFilter, setReleaseFilter] = useState("");
  const [timeRange, setTimeRange] = useState<"24h" | "7d" | "30d" | "all">("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadEvents = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
    try {
      const issues: Issue[] = await api.listIssues(projectId, { limit: 20 });
      const batches = await Promise.all(
        issues.map(async (issue) => {
          const list = await api.listIssueEvents(projectId, issue.id);
          return list.map((ev) => ({
            ...ev,
            issue_id: issue.id,
            issue_title: issue.title,
            level: issue.level,
          }));
        }),
      );
      const merged = batches
        .flat()
        .sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime());
      setEvents(merged);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load events");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void loadEvents();
  }, [loadEvents]);

  const environments = useMemo(
    () => Array.from(new Set(events.map((e) => e.environment).filter(Boolean))).sort(),
    [events],
  );
  const releases = useMemo(
    () =>
      Array.from(
        new Set(events.map((e) => e.release_version).filter((r): r is string => Boolean(r))),
      ).sort(),
    [events],
  );

  const filteredEvents = useMemo(() => {
    const now = Date.now();
    const maxAgeMs =
      timeRange === "24h"
        ? 86_400_000
        : timeRange === "7d"
          ? 7 * 86_400_000
          : timeRange === "30d"
            ? 30 * 86_400_000
            : null;
    const q = query.trim().toLowerCase();

    return events.filter((ev) => {
      if (envFilter && ev.environment !== envFilter) return false;
      if (levelFilter && ev.level !== levelFilter) return false;
      if (releaseFilter && ev.release_version !== releaseFilter) return false;
      if (maxAgeMs !== null && now - new Date(ev.timestamp).getTime() > maxAgeMs) return false;
      if (q) {
        const hay = `${ev.exception_type} ${ev.exception_value} ${ev.route ?? ""} ${ev.issue_title}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [events, envFilter, levelFilter, releaseFilter, timeRange, query]);

  const columns: Column<EventRow>[] = [
    {
      key: "exception",
      header: "Event",
      render: (ev) => (
        <div className="min-w-0 max-w-md">
          <div className="truncate font-mono text-xs font-medium text-[#171717]">
            {ev.exception_type}
          </div>
          <div className="truncate text-xs text-[#737373]">{ev.exception_value}</div>
        </div>
      ),
    },
    {
      key: "level",
      header: "Severity",
      render: (ev) => (
        <Badge tone={levelTone(ev.level)} className="capitalize">
          {ev.level}
        </Badge>
      ),
    },
    {
      key: "environment",
      header: "Environment",
      render: (ev) => <Badge tone="neutral">{ev.environment || "—"}</Badge>,
    },
    {
      key: "release",
      header: "Release",
      render: (ev) => (
        <span className="font-mono text-xs text-[#737373]">{ev.release_version || "—"}</span>
      ),
    },
    {
      key: "timestamp",
      header: "Timestamp",
      align: "right",
      render: (ev) => (
        <span className="font-mono text-xs text-[#737373]">
          {new Date(ev.timestamp).toLocaleString()}
        </span>
      ),
    },
  ];

  return (
    <AppShell
      projectId={projectId}
      breadcrumbs={[{ label: "Project", href: `/projects/${projectId}` }, { label: "Events" }]}
    >
      <div className="space-y-4">
        <PageHeader
          title="Events"
          description="Inspect individual error occurrences across environments and releases"
        />

        <div className="flex flex-wrap items-center gap-2 rounded-md border border-[#EAEAEA] bg-[#FAFAFA] p-2.5">
          <div className="relative min-w-[200px] flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[#A3A3A3]" />
            <input
              type="search"
              aria-label="Search events"
              placeholder="Filter by exception, message, or route..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="h-8 w-full rounded-md border border-[#EAEAEA] bg-[#FFFFFF] pl-8 pr-3 text-[13px] text-[#171717] placeholder:text-[#A3A3A3] focus:border-[#635BFF] focus:outline-none"
            />
          </div>

          <select
            aria-label="Filter by environment"
            value={envFilter}
            onChange={(e) => setEnvFilter(e.target.value)}
            className="h-8 rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-2.5 text-xs text-[#171717] focus:border-[#635BFF] focus:outline-none"
          >
            <option value="">All environments</option>
            {environments.map((env) => (
              <option key={env} value={env}>
                {env}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by severity"
            value={levelFilter}
            onChange={(e) => setLevelFilter(e.target.value)}
            className="h-8 rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-2.5 text-xs text-[#171717] focus:border-[#635BFF] focus:outline-none"
          >
            <option value="">All severities</option>
            <option value="fatal">Fatal</option>
            <option value="error">Error</option>
            <option value="warning">Warning</option>
            <option value="info">Info</option>
          </select>

          <select
            aria-label="Filter by release"
            value={releaseFilter}
            onChange={(e) => setReleaseFilter(e.target.value)}
            className="h-8 rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-2.5 text-xs text-[#171717] focus:border-[#635BFF] focus:outline-none"
          >
            <option value="">All releases</option>
            {releases.map((rel) => (
              <option key={rel} value={rel}>
                {rel}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by time range"
            value={timeRange}
            onChange={(e) => setTimeRange(e.target.value as typeof timeRange)}
            className="h-8 rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-2.5 text-xs text-[#171717] focus:border-[#635BFF] focus:outline-none"
          >
            <option value="all">All time</option>
            <option value="24h">Last 24h</option>
            <option value="7d">Last 7d</option>
            <option value="30d">Last 30d</option>
          </select>
        </div>

        {error && <ErrorState message={error} onRetry={loadEvents} />}

        {loading ? (
          <Card className="space-y-3 p-4">
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
          </Card>
        ) : filteredEvents.length === 0 ? (
          <EmptyState
            icon={<Activity className="h-7 w-7" />}
            title="No events found"
            description="No captured events match the selected filters."
          />
        ) : (
          <DataTable
            columns={columns}
            rows={filteredEvents}
            rowKey={(ev) => ev.id}
            onRowClick={(ev) => router.push(`/projects/${projectId}/issues/${ev.issue_id}`)}
          />
        )}
      </div>
    </AppShell>
  );
}
