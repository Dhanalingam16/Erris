"use client";

import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertCircle, Search } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/Feedback";
import { Badge, Card, PageHeader } from "@/components/ui/Surface";
import { api, ApiError, type Issue } from "@/lib/api";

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

export default function IssuesListPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const router = useRouter();
  const [issues, setIssues] = useState<Issue[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [levelFilter, setLevelFilter] = useState("");
  const [sortBy, setSortBy] = useState<"last_seen" | "event_count" | "first_seen">("last_seen");
  const [query, setQuery] = useState("");
  const [limit] = useState(25);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadIssues = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
    try {
      const list = await api.listIssues(projectId, {
        status: statusFilter || undefined,
        level: levelFilter || undefined,
        q: query.trim() || undefined,
        limit,
        offset,
      });
      setIssues(list);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load issues");
    } finally {
      setLoading(false);
    }
  }, [projectId, statusFilter, levelFilter, query, limit, offset]);

  useEffect(() => {
    void loadIssues();
  }, [loadIssues]);

  const sortedIssues = useMemo(() => {
    const copy = [...issues];
    copy.sort((a, b) => {
      if (sortBy === "event_count") return b.event_count - a.event_count;
      if (sortBy === "first_seen") {
        return new Date(b.first_seen).getTime() - new Date(a.first_seen).getTime();
      }
      return new Date(b.last_seen).getTime() - new Date(a.last_seen).getTime();
    });
    return copy;
  }, [issues, sortBy]);

  const columns: Column<Issue>[] = [
    {
      key: "issue",
      header: "Issue",
      render: (issue) => (
        <div className="min-w-0 max-w-md">
          <div className="truncate font-medium text-[#171717]">{issue.title}</div>
          <div className="truncate font-mono text-[11px] text-[#737373]">
            {issue.culprit || "Unknown culprit"}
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
      render: (issue) => (
        <span className="font-mono text-xs font-medium text-[#171717]">{issue.event_count}</span>
      ),
    },
    {
      key: "first_seen",
      header: "First Seen",
      align: "right",
      render: (issue) => (
        <span className="text-xs text-[#737373]">
          {new Date(issue.first_seen).toLocaleDateString()}
        </span>
      ),
    },
    {
      key: "last_seen",
      header: "Last Seen",
      align: "right",
      render: (issue) => (
        <span className="text-xs text-[#737373]">
          {new Date(issue.last_seen).toLocaleString()}
        </span>
      ),
    },
  ];

  return (
    <AppShell
      projectId={projectId}
      breadcrumbs={[{ label: "Project", href: `/projects/${projectId}` }, { label: "Issues" }]}
    >
      <div className="space-y-4">
        <PageHeader
          title="Issues"
          description="Search, filter, and triage grouped application errors"
        />

        <div className="flex flex-wrap items-center gap-2 rounded-md border border-[#EAEAEA] bg-[#FAFAFA] p-2.5">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[#A3A3A3]" />
            <input
              type="search"
              aria-label="Search issues"
              placeholder="Search by error title or message..."
              value={query}
              onChange={(e) => {
                setOffset(0);
                setQuery(e.target.value);
              }}
              className="h-8 w-full rounded-md border border-[#EAEAEA] bg-[#FFFFFF] pl-8 pr-3 text-[13px] text-[#171717] placeholder:text-[#A3A3A3] transition-colors focus:border-[#635BFF] focus:outline-none"
            />
          </div>

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              setOffset(0);
              setStatusFilter(e.target.value);
            }}
            className="h-8 rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-2.5 text-xs text-[#171717] focus:border-[#635BFF] focus:outline-none"
          >
            <option value="">All statuses</option>
            <option value="unresolved">Unresolved</option>
            <option value="resolved">Resolved</option>
            <option value="ignored">Ignored</option>
          </select>

          <select
            aria-label="Filter by severity"
            value={levelFilter}
            onChange={(e) => {
              setOffset(0);
              setLevelFilter(e.target.value);
            }}
            className="h-8 rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-2.5 text-xs text-[#171717] focus:border-[#635BFF] focus:outline-none"
          >
            <option value="">All severities</option>
            <option value="fatal">Fatal</option>
            <option value="error">Error</option>
            <option value="warning">Warning</option>
            <option value="info">Info</option>
          </select>

          <select
            aria-label="Sort issues"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
            className="h-8 rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-2.5 text-xs text-[#171717] focus:border-[#635BFF] focus:outline-none"
          >
            <option value="last_seen">Sort: Last seen</option>
            <option value="event_count">Sort: Event count</option>
            <option value="first_seen">Sort: First seen</option>
          </select>
        </div>

        {error && <ErrorState message={error} onRetry={loadIssues} />}

        {loading ? (
          <Card className="space-y-3 p-4">
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
          </Card>
        ) : sortedIssues.length === 0 ? (
          <EmptyState
            icon={<AlertCircle className="h-7 w-7" />}
            title="No issues found"
            description="No grouped errors match the current search or filter criteria."
          />
        ) : (
          <>
            <DataTable
              columns={columns}
              rows={sortedIssues}
              rowKey={(i) => i.id}
              onRowClick={(i) => router.push(`/projects/${projectId}/issues/${i.id}`)}
            />
            <div className="flex items-center justify-between pt-1 text-xs text-[#737373]">
              <span>
                Showing {offset + 1}–{offset + sortedIssues.length}
              </span>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={offset === 0}
                  onClick={() => setOffset((o) => Math.max(0, o - limit))}
                >
                  Previous
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={sortedIssues.length < limit}
                  onClick={() => setOffset((o) => o + limit)}
                >
                  Next
                </Button>
              </div>
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
}
