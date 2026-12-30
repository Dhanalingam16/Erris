"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { GitCommit, Tag } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { CopyButton, EmptyState, ErrorState, Skeleton } from "@/components/ui/Feedback";
import { Badge, Card, PageHeader } from "@/components/ui/Surface";
import { api, ApiError, type Release } from "@/lib/api";

export default function ReleasesPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [releases, setReleases] = useState<Release[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadReleases = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
    try {
      setReleases(await api.listReleases(projectId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load releases");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void loadReleases();
  }, [loadReleases]);

  const columns: Column<Release>[] = [
    {
      key: "version",
      header: "Release Version",
      render: (rel) => (
        <div className="flex items-center gap-2">
          <Tag className="h-3.5 w-3.5 text-[#635BFF]" />
          <span className="font-mono text-xs font-medium text-[#171717]">{rel.version}</span>
        </div>
      ),
    },
    {
      key: "commit",
      header: "Commit",
      render: (rel) =>
        rel.commit_sha ? (
          <div className="flex items-center gap-1.5 font-mono text-xs text-[#737373]">
            <GitCommit className="h-3.5 w-3.5 text-[#A3A3A3]" />
            <span>{rel.commit_sha.slice(0, 7)}</span>
            <CopyButton value={rel.commit_sha} label="SHA" />
          </div>
        ) : (
          <span className="text-xs text-[#A3A3A3]">—</span>
        ),
    },
    {
      key: "events",
      header: "Associated Events",
      align: "right",
      render: (rel) => (
        <Badge tone={rel.event_count > 0 ? "danger" : "success"}>
          {rel.event_count} events
        </Badge>
      ),
    },
    {
      key: "created",
      header: "Created",
      align: "right",
      render: (rel) => (
        <span className="text-xs text-[#737373]">
          {new Date(rel.created_at).toLocaleString()}
        </span>
      ),
    },
  ];

  return (
    <AppShell
      projectId={projectId}
      breadcrumbs={[{ label: "Project", href: `/projects/${projectId}` }, { label: "Releases" }]}
    >
      <div className="space-y-4">
        <PageHeader
          title="Releases"
          description="Track deployed versions and correlate errors introduced by new releases"
        />

        {error && <ErrorState message={error} onRetry={loadReleases} />}

        {loading ? (
          <Card className="space-y-3 p-4">
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
          </Card>
        ) : releases.length === 0 ? (
          <EmptyState
            icon={<Tag className="h-7 w-7" />}
            title="No releases tracked yet"
            description="Pass a release string (e.g. semver or git SHA) in @erris/sdk or erris_sdk init() to correlate errors with deployments."
          />
        ) : (
          <DataTable columns={columns} rows={releases} rowKey={(r) => r.id} />
        )}
      </div>
    </AppShell>
  );
}
