"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { FolderKanban, Plus } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/Feedback";
import { Badge, Card, PageHeader } from "@/components/ui/Surface";
import { api, ApiError, type Project } from "@/lib/api";

export default function ProjectsPage() {
  const router = useRouter();
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const me = await api.me();
      if (me.organizations.length > 0) {
        setProjects(await api.listProjects(me.organizations[0].id));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load projects");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  const columns: Column<Project>[] = [
    {
      key: "name",
      header: "Project",
      render: (p) => (
        <div>
          <div className="font-medium text-[#171717]">{p.name}</div>
          <div className="font-mono text-[11px] text-[#737373]">{p.slug}</div>
        </div>
      ),
    },
    {
      key: "platform",
      header: "Platform",
      render: (p) => <Badge tone="neutral">{p.platform}</Badge>,
    },
    {
      key: "slug",
      header: "Slug",
      render: (p) => <span className="font-mono text-xs text-[#737373]">{p.slug}</span>,
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (p) => (
        <Link
          href={`/projects/${p.id}/settings`}
          onClick={(e) => e.stopPropagation()}
          className="text-xs font-medium text-[#635BFF] hover:text-[#5146E5]"
        >
          Keys & Settings
        </Link>
      ),
    },
  ];

  return (
    <AppShell
      breadcrumbs={[{ label: "Workspace" }, { label: "Projects" }]}
      headerActions={
        <Link href="/onboarding">
          <Button size="sm">
            <Plus className="h-3.5 w-3.5" />
            New Project
          </Button>
        </Link>
      }
    >
      <div className="space-y-4">
        <PageHeader
          title="Projects"
          description="Manage monitored applications, SDK platforms, and ingest keys"
        />

        {error && <ErrorState message={error} onRetry={loadProjects} />}

        {loading ? (
          <Card className="space-y-2 p-4">
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
          </Card>
        ) : projects.length === 0 ? (
          <EmptyState
            icon={<FolderKanban className="h-7 w-7" />}
            title="No projects yet"
            description="Create a project to generate an ingest key and start capturing errors."
            action={
              <Link href="/onboarding">
                <Button size="sm">Create Project</Button>
              </Link>
            }
          />
        ) : (
          <DataTable
            columns={columns}
            rows={projects}
            rowKey={(p) => p.id}
            onRowClick={(p) => router.push(`/projects/${p.id}`)}
          />
        )}
      </div>
    </AppShell>
  );
}
