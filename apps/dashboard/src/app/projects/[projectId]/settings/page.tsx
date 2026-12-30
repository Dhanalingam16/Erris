"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Bell, GitBranch, KeyRound, RefreshCw, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { CopyButton, EmptyState, ErrorState, Skeleton, useToast } from "@/components/ui/Feedback";
import { Input, Select } from "@/components/ui/FormControls";
import { Modal, Tabs } from "@/components/ui/Overlay";
import { Badge, Card, PageHeader, SectionHeader } from "@/components/ui/Surface";
import { api, ApiError, type ApiKey } from "@/lib/api";

export default function ProjectSettingsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const { notify } = useToast();
  const [activeTab, setActiveTab] = useState("keys");
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [keyName, setKeyName] = useState("");
  const [revealedKey, setRevealedKey] = useState<string | null>(null);
  const [confirmAction, setConfirmAction] = useState<{
    type: "rotate" | "revoke";
    key: ApiKey;
  } | null>(null);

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

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadSettings = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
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
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  async function handleCreateKey(e: React.FormEvent) {
    e.preventDefault();
    if (!projectId || !keyName.trim()) return;
    setError(null);
    try {
      const created = await api.createKey(projectId, keyName.trim());
      setRevealedKey(created.raw_key);
      setKeyName("");
      notify("API key created", "success");
      await loadSettings();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create API key");
    }
  }

  async function executeKeyAction() {
    if (!projectId || !confirmAction) return;
    setError(null);
    try {
      if (confirmAction.type === "rotate") {
        const created = await api.rotateKey(projectId, confirmAction.key.id);
        setRevealedKey(created.raw_key);
        notify("API key rotated; old key revoked", "success");
      } else {
        await api.revokeKey(projectId, confirmAction.key.id);
        notify("API key revoked", "success");
      }
      setConfirmAction(null);
      await loadSettings();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "API key action failed");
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
      notify("GitHub integration saved", "success");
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
      notify("Alert rule created", "success");
      await loadSettings();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create alert rule");
    }
  }

  async function handleDeleteAlert(alertId: string) {
    if (!projectId) return;
    try {
      await api.deleteAlert(projectId, alertId);
      notify("Alert rule deleted", "info");
      await loadSettings();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete alert rule");
    }
  }

  const keyColumns: Column<ApiKey>[] = [
    {
      key: "name",
      header: "Label",
      render: (k) => <span className="font-medium text-[#F4F4F5]">{k.name}</span>,
    },
    {
      key: "prefix",
      header: "Masked Key",
      render: (k) => (
        <span className="font-mono text-xs text-[#A1A1AA]">{k.key_prefix}••••••••••••</span>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (k) =>
        k.revoked_at ? <Badge tone="danger">Revoked</Badge> : <Badge tone="success">Active</Badge>,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (k) =>
        !k.revoked_at ? (
          <div className="flex justify-end gap-1.5">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setConfirmAction({ type: "rotate", key: k })}
            >
              <RefreshCw className="h-3 w-3" />
              Rotate
            </Button>
            <Button
              size="sm"
              variant="danger"
              onClick={() => setConfirmAction({ type: "revoke", key: k })}
            >
              <Trash2 className="h-3 w-3" />
              Revoke
            </Button>
          </div>
        ) : (
          <span className="text-xs text-[#71717A]">—</span>
        ),
    },
  ];

  return (
    <AppShell
      projectId={projectId}
      breadcrumbs={[
        { label: "Project", href: `/projects/${projectId}` },
        { label: "Settings & Keys" },
      ]}
    >
      <div className="space-y-5">
        <PageHeader
          title="Project Settings"
          description="Manage ingest API keys, GitHub repository correlation, and alert rules"
        />

        <Tabs
          activeId={activeTab}
          onChange={setActiveTab}
          items={[
            { id: "keys", label: "API Keys", count: keys.filter((k) => !k.revoked_at).length },
            { id: "github", label: "Integrations (GitHub)" },
            { id: "alerts", label: "Notifications & Alerts", count: alerts.length },
          ]}
        />

        {error && <ErrorState message={error} onRetry={loadSettings} />}

        {activeTab === "keys" && (
          <div className="space-y-4">
            {revealedKey && (
              <Card className="border-[#22C55E]/40 bg-[#22C55E]/5 p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-[#22C55E]">
                    New Ingest API Key (copy now — never shown again)
                  </span>
                  <CopyButton value={revealedKey} />
                </div>
                <pre className="mt-2 overflow-x-auto rounded border border-[#272D38] bg-[#0B0D12] p-2.5 font-mono text-xs text-[#22C55E]">
                  {revealedKey}
                </pre>
              </Card>
            )}

            <Card className="p-4">
              <form onSubmit={handleCreateKey} className="flex flex-wrap items-end gap-3">
                <div className="min-w-[220px] flex-1">
                  <Input
                    id="keyName"
                    label="Create Ingest Key"
                    required
                    placeholder="Production Server Key"
                    value={keyName}
                    onChange={(e) => setKeyName(e.target.value)}
                  />
                </div>
                <Button type="submit">
                  <KeyRound className="h-3.5 w-3.5" />
                  Create Key
                </Button>
              </form>
            </Card>

            {loading ? (
              <Card className="space-y-2 p-4">
                <Skeleton className="h-8 w-full" />
                <Skeleton className="h-8 w-full" />
              </Card>
            ) : (
              <DataTable columns={keyColumns} rows={keys} rowKey={(k) => k.id} />
            )}
          </div>
        )}

        {activeTab === "github" && (
          <Card className="p-5">
            <SectionHeader
              title="GitHub Repository Integration"
              description="Correlate releases/commits and retrieve stack-trace source files for AI debugging"
              actions={
                ghConnected ? (
                  <Badge tone="success">
                    <GitBranch className="h-3 w-3" />
                    Connected
                  </Badge>
                ) : (
                  <Badge tone="neutral">Not connected</Badge>
                )
              }
            />

            <form onSubmit={handleConnectGitHub} className="mt-4 space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <Input
                  id="ghRepo"
                  label="Repository (owner/repo)"
                  required
                  placeholder="acme/checkout-api"
                  value={ghRepo}
                  onChange={(e) => setGhRepo(e.target.value)}
                />
                <Input
                  id="ghBranch"
                  label="Default Branch"
                  value={ghBranch}
                  onChange={(e) => setGhBranch(e.target.value)}
                />
              </div>
              <Input
                id="ghToken"
                label="GitHub Access Token"
                type="password"
                placeholder="ghp_... (encrypted at rest, leave blank to keep existing)"
                value={ghToken}
                onChange={(e) => setGhToken(e.target.value)}
              />
              <Button type="submit">Save GitHub Integration</Button>
            </form>
          </Card>
        )}

        {activeTab === "alerts" && (
          <div className="space-y-4">
            <Card className="p-5">
              <SectionHeader
                title="Create Alert Rule"
                description="Trigger Email or Slack alerts on new issues, error spikes, or release regressions"
              />
              <form onSubmit={handleCreateAlert} className="mt-4 grid gap-3 sm:grid-cols-2">
                <Input
                  id="alertName"
                  label="Rule Name"
                  required
                  placeholder="Production Error Spike"
                  value={alertName}
                  onChange={(e) => setAlertName(e.target.value)}
                />
                <Select
                  id="alertType"
                  label="Trigger Condition"
                  value={alertType}
                  onChange={(e) => setAlertType(e.target.value)}
                >
                  <option value="new_issue">New Issue</option>
                  <option value="spike">Error Spike (10+ in 5m)</option>
                  <option value="regression">Release Regression</option>
                </Select>
                <Input
                  id="alertEmail"
                  label="Email Notification (optional)"
                  type="email"
                  placeholder="oncall@company.com"
                  value={alertEmail}
                  onChange={(e) => setAlertEmail(e.target.value)}
                />
                <Input
                  id="alertSlack"
                  label="Slack Webhook URL (optional)"
                  type="url"
                  placeholder="https://hooks.slack.com/services/..."
                  value={alertSlack}
                  onChange={(e) => setAlertSlack(e.target.value)}
                />
                <div className="sm:col-span-2">
                  <Button type="submit">
                    <Bell className="h-3.5 w-3.5" />
                    Add Alert Rule
                  </Button>
                </div>
              </form>
            </Card>

            {alerts.length === 0 ? (
              <EmptyState
                icon={<Bell className="h-6 w-6" />}
                title="No alert rules configured"
                description="Create a rule above to get notified on new issues, spikes, or regressions."
              />
            ) : (
              <Card className="divide-y divide-[#272D38]">
                {alerts.map((a) => (
                  <div key={a.id} className="flex items-center justify-between px-4 py-3 text-xs">
                    <div className="flex items-center gap-2.5">
                      <span className="font-medium text-[#F4F4F5]">{a.name}</span>
                      <Badge tone="primary">{a.rule_type}</Badge>
                    </div>
                    <Button size="sm" variant="danger" onClick={() => handleDeleteAlert(a.id)}>
                      Delete
                    </Button>
                  </div>
                ))}
              </Card>
            )}
          </div>
        )}

        <Modal
          open={confirmAction !== null}
          onClose={() => setConfirmAction(null)}
          title={
            confirmAction?.type === "rotate" ? "Rotate API Key?" : "Revoke API Key?"
          }
          description={
            confirmAction?.type === "rotate"
              ? `Rotating "${confirmAction.key.name}" immediately revokes the existing key and issues a replacement.`
              : `Revoking "${confirmAction?.key.name}" permanently blocks ingestion using this key.`
          }
          footer={
            <>
              <Button size="sm" variant="ghost" onClick={() => setConfirmAction(null)}>
                Cancel
              </Button>
              <Button size="sm" variant="danger" onClick={executeKeyAction}>
                {confirmAction?.type === "rotate" ? "Confirm Rotate" : "Confirm Revoke"}
              </Button>
            </>
          }
        >
          <p className="text-xs text-[#A1A1AA]">
            Key prefix: <code className="font-mono text-[#F4F4F5]">{confirmAction?.key.key_prefix}...</code>
          </p>
        </Modal>
      </div>
    </AppShell>
  );
}
