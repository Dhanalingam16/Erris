"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { OccurrenceChart } from "@/components/OccurrenceChart";
import { api, ApiError, type Issue, type Release } from "@/lib/api";

export default function ProjectOverviewPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [issues, setIssues] = useState<Issue[]>([]);
  const [releases, setReleases] = useState<Release[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!projectId) return;
    setLoading(true);
    Promise.all([api.listIssues(projectId, { limit: 50 }), api.listReleases(projectId)])
      .then(([issueList, releaseList]) => {
        setIssues(issueList);
        setReleases(releaseList);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Failed to load project"))
      .finally(() => setLoading(false));
  }, [projectId]);

  const unresolvedCount = issues.filter((i) => i.status === "unresolved").length;
  const totalEvents = issues.reduce((acc, i) => acc + i.event_count, 0);
  const chartData = issues.slice(0, 8).map((i) => ({
    label: i.title.slice(0, 18),
    count: i.event_count,
  }));

  return (
    <AppShell projectId={projectId}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold">Project Overview</h1>
            <p className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">
              Real-time error telemetry and release health
            </p>
          </div>
          <Link
            href={`/projects/${projectId}/issues`}
            className="rounded-md bg-indigo-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-indigo-500"
          >
            View All Issues
          </Link>
        </div>

        {error && (
          <div role="alert" className="rounded-md bg-red-500/10 px-3 py-2 text-sm text-red-500">
            {error}
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-3">
          <div className="rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
            <div className="text-xs font-medium uppercase text-zinc-500">Unresolved Issues</div>
            <div className="mt-2 text-3xl font-semibold">{loading ? "—" : unresolvedCount}</div>
          </div>
          <div className="rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
            <div className="text-xs font-medium uppercase text-zinc-500">Total Events</div>
            <div className="mt-2 text-3xl font-semibold">{loading ? "—" : totalEvents}</div>
          </div>
          <div className="rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
            <div className="text-xs font-medium uppercase text-zinc-500">Tracked Releases</div>
            <div className="mt-2 text-3xl font-semibold">{loading ? "—" : releases.length}</div>
          </div>
        </div>

        <OccurrenceChart data={chartData} title="Top Issues by Event Count" />

        <div className="rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
          <h2 className="text-sm font-semibold">Recent Issues</h2>
          {!loading && issues.length === 0 ? (
            <p className="mt-3 text-sm text-zinc-500">
              No errors captured yet. Configure <code className="text-xs">@erris/sdk</code> with your
              project API key to start receiving events.
            </p>
          ) : (
            <ul className="mt-3 divide-y divide-zinc-200 dark:divide-zinc-800">
              {issues.slice(0, 5).map((issue) => (
                <li key={issue.id} className="flex items-center justify-between gap-4 py-3">
                  <div className="min-w-0">
                    <Link
                      href={`/projects/${projectId}/issues/${issue.id}`}
                      className="block truncate text-sm font-medium hover:text-indigo-500"
                    >
                      {issue.title}
                    </Link>
                    <div className="mt-0.5 text-xs text-zinc-500">
                      {issue.culprit || "Unknown location"} · Last seen{" "}
                      {new Date(issue.last_seen).toLocaleString()}
                    </div>
                  </div>
                  <span className="shrink-0 rounded-full bg-zinc-100 px-2.5 py-0.5 text-xs font-medium dark:bg-zinc-800">
                    {issue.event_count} events
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </AppShell>
  );
}
