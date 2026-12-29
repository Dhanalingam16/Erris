"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { api, ApiError, type Issue } from "@/lib/api";

export default function IssuesListPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [issues, setIssues] = useState<Issue[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadIssues = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
    try {
      const list = await api.listIssues(projectId, {
        status: statusFilter || undefined,
        q: query.trim() || undefined,
        limit: 50,
      });
      setIssues(list);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load issues");
    } finally {
      setLoading(false);
    }
  }, [projectId, statusFilter, query]);

  useEffect(() => {
    void loadIssues();
  }, [loadIssues]);

  return (
    <AppShell projectId={projectId}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1 className="text-2xl font-semibold">Issues</h1>
          <div className="flex flex-wrap gap-2">
            <input
              type="search"
              aria-label="Search issues"
              placeholder="Search error title..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700"
            />
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700 dark:bg-zinc-900"
            >
              <option value="">All statuses</option>
              <option value="unresolved">Unresolved</option>
              <option value="resolved">Resolved</option>
              <option value="ignored">Ignored</option>
            </select>
          </div>
        </div>

        {error && (
          <div role="alert" className="rounded-md bg-red-500/10 px-3 py-2 text-sm text-red-500">
            {error}
          </div>
        )}

        <div className="overflow-hidden rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
          {loading ? (
            <div className="p-6 text-sm text-zinc-500">Loading issues...</div>
          ) : issues.length === 0 ? (
            <div className="p-6 text-sm text-zinc-500">No issues match the current filters.</div>
          ) : (
            <table className="w-full text-left text-sm">
              <thead className="border-b border-zinc-200 bg-zinc-50 text-xs text-zinc-500 dark:border-zinc-800 dark:bg-zinc-950">
                <tr>
                  <th className="px-4 py-2.5">Issue</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Events</th>
                  <th className="px-4 py-2.5">Last Seen</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
                {issues.map((issue) => (
                  <tr key={issue.id} className="hover:bg-zinc-50 dark:hover:bg-zinc-800/40">
                    <td className="px-4 py-3">
                      <Link
                        href={`/projects/${projectId}/issues/${issue.id}`}
                        className="font-medium hover:text-indigo-500"
                      >
                        {issue.title}
                      </Link>
                      <div className="mt-0.5 text-xs text-zinc-500">
                        {issue.culprit || "Unknown culprit"}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <span className="rounded-full bg-zinc-100 px-2 py-0.5 text-xs capitalize dark:bg-zinc-800">
                        {issue.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">{issue.event_count}</td>
                    <td className="px-4 py-3 text-xs text-zinc-500">
                      {new Date(issue.last_seen).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </AppShell>
  );
}
