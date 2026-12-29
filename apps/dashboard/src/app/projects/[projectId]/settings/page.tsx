"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { api, ApiError, type ApiKey } from "@/lib/api";

export default function ProjectSettingsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [keyName, setKeyName] = useState("");
  const [revealedKey, setRevealedKey] = useState<string | null>(null);
  const [ghRepo, setGhRepo] = useState("");
  const [ghBranch, setGhBranch] = useState("main");
  const [ghToken, setGhToken] = useState("");
  const [ghConnected, setGhConnected] = useState(false);
  const [alerts, setAlerts] = useState<
    Array<{ id: string; name: string; rule_type: string; is_enabled: boolean; channels: Record<string, string> }>
  >([]);
  const [alertName, setAlertName] = useState("");
  const [alertType, setAlertType] = useState("new_issue");
  const [alertEmail, setAlertEmail] = useState("");
  const [alertSlack, setAlertSlack] = useState("");
  const [error, setError] = useState<string | null>(null);

  const loadKeys = useCallback(async () => {
    if (!projectId) return;
    try {
      const [keyList, gh, alertList] = await Promise.all([
        api.listKeys(projectId),
        api.getGitHubIntegration(projectId),
        api.listAlerts(projectId),
      ]);
      setKeys(keyList);
      setGhConnected(gh.connected);
      if (gh.repository) setGhRepo(gh.repository);
      if (gh.default_branch) setGhBranch(gh.default_branch);
      setAlerts(alertList);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load project settings");
    }
  }, [projectId]);

  useEffect(() => {
    void loadKeys();
  }, [loadKeys]);

  async function handleCreateKey(e: React.FormEvent) {
    e.preventDefault();
    if (!projectId || !keyName.trim()) return;
    setError(null);
    try {
      const created = await api.createKey(projectId, keyName.trim());
      setRevealedKey(created.raw_key);
      setKeyName("");
      await loadKeys();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create API key");
    }
  }

  async function handleRotate(keyId: string) {
    if (!projectId) return;
    setError(null);
    try {
      const created = await api.rotateKey(projectId, keyId);
      setRevealedKey(created.raw_key);
      await loadKeys();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to rotate API key");
    }
  }

  async function handleRevoke(keyId: string) {
    if (!projectId) return;
    setError(null);
    try {
      await api.revokeKey(projectId, keyId);
      await loadKeys();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to revoke API key");
    }
  }

  async function handleConnectGitHub(e: React.FormEvent) {
    e.preventDefault();
    if (!projectId || !ghRepo.trim()) return;
    setError(null);
    try {
      const res = await api.connectGitHubIntegration(projectId, {
        repository: ghRepo.trim(),
        default_branch: ghBranch.trim() || "main",
        access_token: ghToken.trim(),
      });
      setGhConnected(res.connected);
      setGhToken("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to connect GitHub repository");
    }
  }

  async function handleCreateAlert(e: React.FormEvent) {
    e.preventDefault();
    if (!projectId || !alertName.trim()) return;
    setError(null);
    const channels: Record<string, string> = {};
    if (alertEmail.trim()) channels.email = alertEmail.trim();
    if (alertSlack.trim()) channels.slack_webhook_url = alertSlack.trim();
    try {
      await api.createAlert(projectId, {
        name: alertName.trim(),
        rule_type: alertType,
        threshold_config: alertType === "spike" ? { threshold_count: 10, window_minutes: 5 } : {},
        channels,
      });
      setAlertName("");
      setAlertEmail("");
      setAlertSlack("");
      await loadKeys();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create alert rule");
    }
  }

  async function handleDeleteAlert(alertId: string) {
    if (!projectId) return;
    try {
      await api.deleteAlert(projectId, alertId);
      await loadKeys();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete alert rule");
    }
  }

  return (
    <AppShell projectId={projectId}>
      <div className="mx-auto max-w-3xl space-y-6">
        <div>
          <h1 className="text-2xl font-semibold">Project Settings & API Keys</h1>
          <p className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">
            Manage ingest keys for this project. Raw keys are only displayed once upon creation.
          </p>
        </div>

        {error && (
          <div role="alert" className="rounded-md bg-red-500/10 px-3 py-2 text-sm text-red-500">
            {error}
          </div>
        )}

        {revealedKey && (
          <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-4">
            <div className="text-xs font-semibold text-emerald-500">
              New API Key (copy now — shown once):
            </div>
            <pre className="mt-2 overflow-x-auto rounded bg-zinc-950 p-2.5 text-xs text-emerald-400">
              {revealedKey}
            </pre>
          </div>
        )}

        <form
          onSubmit={handleCreateKey}
          className="flex flex-wrap items-end gap-3 rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900"
        >
          <div className="flex-1 min-w-[200px]">
            <label htmlFor="keyName" className="block text-xs font-medium text-zinc-500">
              New Key Name
            </label>
            <input
              id="keyName"
              required
              placeholder="Production Server Key"
              value={keyName}
              onChange={(e) => setKeyName(e.target.value)}
              className="mt-1 w-full rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700"
            />
          </div>
          <button
            type="submit"
            className="rounded-md bg-indigo-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-indigo-500"
          >
            Create API Key
          </button>
        </form>

        <div className="overflow-hidden rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-zinc-200 bg-zinc-50 text-xs text-zinc-500 dark:border-zinc-800 dark:bg-zinc-950">
              <tr>
                <th className="px-4 py-2.5">Name</th>
                <th className="px-4 py-2.5">Prefix</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {keys.map((k) => (
                <tr key={k.id}>
                  <td className="px-4 py-3 font-medium">{k.name}</td>
                  <td className="px-4 py-3 font-mono text-xs">{k.key_prefix}...</td>
                  <td className="px-4 py-3 text-xs">
                    {k.revoked_at ? (
                      <span className="text-red-500">Revoked</span>
                    ) : (
                      <span className="text-emerald-500">Active</span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right space-x-2">
                    {!k.revoked_at && (
                      <>
                        <button
                          type="button"
                          onClick={() => handleRotate(k.id)}
                          className="rounded border border-zinc-300 px-2.5 py-1 text-xs hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
                        >
                          Rotate
                        </button>
                        <button
                          type="button"
                          onClick={() => handleRevoke(k.id)}
                          className="rounded border border-red-500/40 px-2.5 py-1 text-xs text-red-500 hover:bg-red-500/10"
                        >
                          Revoke
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <form
          onSubmit={handleConnectGitHub}
          className="space-y-4 rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900"
        >
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold">GitHub Repository Integration</h2>
              <p className="text-xs text-zinc-500">
                Correlate releases/commits and retrieve stack-trace source files for AI debugging.
              </p>
            </div>
            {ghConnected && (
              <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-500">
                Connected
              </span>
            )}
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="ghRepo" className="block text-xs font-medium text-zinc-500">
                Repository (owner/repo)
              </label>
              <input
                id="ghRepo"
                required
                placeholder="acme/checkout-api"
                value={ghRepo}
                onChange={(e) => setGhRepo(e.target.value)}
                className="mt-1 w-full rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700"
              />
            </div>
            <div>
              <label htmlFor="ghBranch" className="block text-xs font-medium text-zinc-500">
                Default Branch
              </label>
              <input
                id="ghBranch"
                value={ghBranch}
                onChange={(e) => setGhBranch(e.target.value)}
                className="mt-1 w-full rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700"
              />
            </div>
          </div>
          <div>
            <label htmlFor="ghToken" className="block text-xs font-medium text-zinc-500">
              GitHub Access Token (stored encrypted, never shown again)
            </label>
            <input
              id="ghToken"
              type="password"
              placeholder="ghp_..."
              value={ghToken}
              onChange={(e) => setGhToken(e.target.value)}
              className="mt-1 w-full rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700"
            />
          </div>
          <button
            type="submit"
            className="rounded-md bg-indigo-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-indigo-500"
          >
            Save GitHub Integration
          </button>
        </form>

        <section className="space-y-4 rounded-lg border border-zinc-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-900">
          <div>
            <h2 className="text-base font-semibold">Alerts & Notification Preferences</h2>
            <p className="text-xs text-zinc-500">
              Trigger Email or Slack alerts on new issues, error spikes, or release regressions.
            </p>
          </div>
          <form onSubmit={handleCreateAlert} className="grid gap-3 sm:grid-cols-2">
            <input
              required
              placeholder="Rule name (e.g. Production Spike)"
              value={alertName}
              onChange={(e) => setAlertName(e.target.value)}
              className="rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700"
            />
            <select
              value={alertType}
              onChange={(e) => setAlertType(e.target.value)}
              className="rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700 dark:bg-zinc-900"
            >
              <option value="new_issue">New Issue</option>
              <option value="spike">Error Spike</option>
              <option value="regression">Release Regression</option>
            </select>
            <input
              type="email"
              placeholder="Alert email (optional)"
              value={alertEmail}
              onChange={(e) => setAlertEmail(e.target.value)}
              className="rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700"
            />
            <input
              type="url"
              placeholder="Slack webhook URL (optional)"
              value={alertSlack}
              onChange={(e) => setAlertSlack(e.target.value)}
              className="rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700"
            />
            <button
              type="submit"
              className="sm:col-span-2 w-fit rounded-md bg-indigo-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-indigo-500"
            >
              Add Alert Rule
            </button>
          </form>

          {alerts.length > 0 && (
            <ul className="divide-y divide-zinc-200 border-t border-zinc-200 pt-2 dark:divide-zinc-800 dark:border-zinc-800">
              {alerts.map((a) => (
                <li key={a.id} className="flex items-center justify-between py-2 text-xs">
                  <span>
                    <strong>{a.name}</strong> ({a.rule_type})
                  </span>
                  <button
                    type="button"
                    onClick={() => handleDeleteAlert(a.id)}
                    className="text-red-500 hover:underline"
                  >
                    Delete
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </AppShell>
  );
}
