"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, type OrgSummary } from "@/lib/api";

export default function OnboardingPage() {
  const router = useRouter();
  const [orgs, setOrgs] = useState<OrgSummary[]>([]);
  const [orgName, setOrgName] = useState("");
  const [projectName, setProjectName] = useState("");
  const [platform, setPlatform] = useState("nextjs");
  const [selectedOrgId, setSelectedOrgId] = useState("");
  const [createdKey, setCreatedKey] = useState<string | null>(null);
  const [createdProjectId, setCreatedProjectId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api
      .me()
      .then((res) => {
        setOrgs(res.organizations);
        if (res.organizations.length > 0) {
          setSelectedOrgId(res.organizations[0].id);
        }
      })
      .catch(() => router.push("/login"));
  }, [router]);

  async function handleCreateOrg(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const org = await api.createOrg({ name: orgName });
      setOrgs((prev) => [...prev, org]);
      setSelectedOrgId(org.id);
      setOrgName("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create organization");
    } finally {
      setLoading(false);
    }
  }

  async function handleCreateProject(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedOrgId) return;
    setError(null);
    setLoading(true);
    try {
      const res = await api.createProject(selectedOrgId, {
        name: projectName,
        platform,
      });
      setCreatedKey(res.initial_api_key.raw_key);
      setCreatedProjectId(res.project.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create project");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-xl px-4 py-12">
      <h1 className="text-2xl font-semibold">Workspace Onboarding</h1>
      <p className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">
        Create your organization and first project to get an Erris ingest key.
      </p>

      {error && (
        <div role="alert" className="mt-4 rounded-md bg-red-500/10 px-3 py-2 text-sm text-red-500">
          {error}
        </div>
      )}

      {orgs.length === 0 ? (
        <form
          onSubmit={handleCreateOrg}
          className="mt-6 space-y-4 rounded-xl border border-zinc-200 bg-white p-6 dark:border-zinc-800 dark:bg-zinc-900"
        >
          <h2 className="text-base font-medium">1. Create Organization</h2>
          <div>
            <label htmlFor="orgName" className="block text-xs font-medium text-zinc-500">
              Organization Name
            </label>
            <input
              id="orgName"
              required
              placeholder="Acme Engineering"
              value={orgName}
              onChange={(e) => setOrgName(e.target.value)}
              className="mt-1 w-full rounded-md border border-zinc-300 bg-transparent px-3 py-2 text-sm dark:border-zinc-700"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {loading ? "Creating..." : "Create Organization"}
          </button>
        </form>
      ) : createdKey && createdProjectId ? (
        <div className="mt-6 space-y-4 rounded-xl border border-emerald-500/30 bg-white p-6 dark:bg-zinc-900">
          <h2 className="text-base font-semibold text-emerald-500">Project Created</h2>
          <p className="text-sm text-zinc-500 dark:text-zinc-400">
            Copy your ingest API key now — it will not be shown again:
          </p>
          <pre className="overflow-x-auto rounded-md bg-zinc-950 p-3 text-xs text-emerald-400">
            {createdKey}
          </pre>
          <pre className="overflow-x-auto rounded-md bg-zinc-100 p-3 text-xs dark:bg-zinc-950">
{`import { init } from "@erris/sdk";

init({
  apiKey: "${createdKey}",
  endpoint: "${process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}",
  environment: "production",
});`}
          </pre>
          <button
            type="button"
            onClick={() => router.push(`/projects/${createdProjectId}`)}
            className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500"
          >
            Open Project Dashboard
          </button>
        </div>
      ) : (
        <form
          onSubmit={handleCreateProject}
          className="mt-6 space-y-4 rounded-xl border border-zinc-200 bg-white p-6 dark:border-zinc-800 dark:bg-zinc-900"
        >
          <h2 className="text-base font-medium">Create Project</h2>
          <div>
            <label htmlFor="projectName" className="block text-xs font-medium text-zinc-500">
              Project Name
            </label>
            <input
              id="projectName"
              required
              placeholder="checkout-api"
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              className="mt-1 w-full rounded-md border border-zinc-300 bg-transparent px-3 py-2 text-sm dark:border-zinc-700"
            />
          </div>
          <div>
            <label htmlFor="platform" className="block text-xs font-medium text-zinc-500">
              Platform
            </label>
            <select
              id="platform"
              value={platform}
              onChange={(e) => setPlatform(e.target.value)}
              className="mt-1 w-full rounded-md border border-zinc-300 bg-transparent px-3 py-2 text-sm dark:border-zinc-700 dark:bg-zinc-900"
            >
              <option value="nextjs">Next.js</option>
              <option value="node">Node.js</option>
              <option value="browser">Browser</option>
              <option value="javascript">JavaScript</option>
            </select>
          </div>
          <button
            type="submit"
            disabled={loading}
            className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {loading ? "Creating..." : "Create Project"}
          </button>
        </form>
      )}
    </div>
  );
}
