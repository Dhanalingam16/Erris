"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { api, ApiError, type Release } from "@/lib/api";

export default function ReleasesPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [releases, setReleases] = useState<Release[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!projectId) return;
    api
      .listReleases(projectId)
      .then(setReleases)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Failed to load releases"))
      .finally(() => setLoading(false));
  }, [projectId]);

  return (
    <AppShell projectId={projectId}>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold">Releases</h1>
          <p className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">
            Versions correlated with captured error events
          </p>
        </div>

        {error && (
          <div role="alert" className="rounded-md bg-red-500/10 px-3 py-2 text-sm text-red-500">
            {error}
          </div>
        )}

        <div className="overflow-hidden rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
          {loading ? (
            <div className="p-6 text-sm text-zinc-500">Loading releases...</div>
          ) : releases.length === 0 ? (
            <div className="p-6 text-sm text-zinc-500">
              No releases recorded yet. Set <code className="text-xs">release</code> in{" "}
              <code className="text-xs">init()</code>.
            </div>
          ) : (
            <table className="w-full text-left text-sm">
              <thead className="border-b border-zinc-200 bg-zinc-50 text-xs text-zinc-500 dark:border-zinc-800 dark:bg-zinc-950">
                <tr>
                  <th className="px-4 py-2.5">Version</th>
                  <th className="px-4 py-2.5">Commit</th>
                  <th className="px-4 py-2.5">Events</th>
                  <th className="px-4 py-2.5">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
                {releases.map((rel) => (
                  <tr key={rel.id}>
                    <td className="px-4 py-3 font-mono text-xs font-medium">{rel.version}</td>
                    <td className="px-4 py-3 font-mono text-xs text-zinc-500">
                      {rel.commit_sha ? rel.commit_sha.slice(0, 7) : "—"}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs">{rel.event_count}</td>
                    <td className="px-4 py-3 text-xs text-zinc-500">
                      {new Date(rel.created_at).toLocaleString()}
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
