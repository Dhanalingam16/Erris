"use client";

import { useCallback, useEffect, useState } from "react";
import { GitBranch, MessageSquare, Plug, Unplug } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { Button } from "@/components/ui/Button";
import { ErrorState, Skeleton, useToast } from "@/components/ui/Feedback";
import { Badge, Card, PageHeader, SectionHeader } from "@/components/ui/Surface";
import { api, ApiError, type WorkspaceIntegration } from "@/lib/api";

export default function IntegrationsPage() {
  const { notify } = useToast();
  const [orgId, setOrgId] = useState("");
  const [integrations, setIntegrations] = useState<WorkspaceIntegration[]>([]);
  const [repos, setRepos] = useState<Array<{ id: number; full_name: string; default_branch: string }>>([]);
  const [channels, setChannels] = useState<Array<{ id: string; name: string }>>([]);
  const [selectedChannel, setSelectedChannel] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadIntegrations = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const me = await api.me();
      if (me.organizations.length === 0) return;
      const oid = me.organizations[0].id;
      setOrgId(oid);
      const list = await api.listWorkspaceIntegrations(oid);
      setIntegrations(list);

      const gh = list.find((i) => i.provider === "github_app");
      if (gh?.status === "connected") {
        api.listGitHubAppRepos(oid).then(setRepos).catch(() => {});
      }
      const sl = list.find((i) => i.provider === "slack");
      if (sl?.status === "connected") {
        api.listSlackChannels(oid).then(setChannels).catch(() => {});
        if (typeof sl.config?.channel_id === "string") {
          setSelectedChannel(sl.config.channel_id);
        }
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load workspace integrations");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadIntegrations();
  }, [loadIntegrations]);

  async function handleConnect(provider: "github_app" | "slack") {
    if (!orgId) return;
    setError(null);
    try {
      const res = await api.connectWorkspaceIntegration(orgId, provider);
      window.location.href = res.authorization_url;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : `Unable to connect ${provider}`);
    }
  }

  async function handleDisconnect(provider: string) {
    if (!orgId) return;
    setError(null);
    try {
      await api.disconnectWorkspaceIntegration(orgId, provider);
      notify(`Disconnected ${provider}`, "info");
      await loadIntegrations();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : `Failed to disconnect ${provider}`);
    }
  }

  async function handleSaveChannel() {
    if (!orgId || !selectedChannel) return;
    const ch = channels.find((c) => c.id === selectedChannel);
    if (!ch) return;
    try {
      await api.selectSlackChannel(orgId, { channel_id: ch.id, channel_name: ch.name });
      notify(`Slack notifications routed to #${ch.name}`, "success");
      await loadIntegrations();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save Slack channel");
    }
  }

  const gh = integrations.find((i) => i.provider === "github_app");
  const slack = integrations.find((i) => i.provider === "slack");

  return (
    <AppShell breadcrumbs={[{ label: "Workspace" }, { label: "Integrations" }]}>
      <div className="mx-auto max-w-4xl space-y-5">
        <PageHeader
          title="Workspace Integrations"
          description="Connect GitHub Apps and Slack OAuth v2 independently from your personal sign-in"
        />

        {error && <ErrorState message={error} onRetry={loadIntegrations} />}

        {loading ? (
          <Card className="space-y-3 p-5">
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-24 w-full" />
          </Card>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {/* GitHub App Card */}
            <Card className="flex flex-col justify-between p-5">
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <GitBranch className="h-5 w-5 text-[#8B5CF6]" />
                    <SectionHeader title="GitHub App" description="Scoped repository & commit access" />
                  </div>
                  <Badge
                    tone={
                      gh?.status === "connected"
                        ? "success"
                        : gh?.status === "authorization_expired"
                          ? "warning"
                          : "neutral"
                    }
                  >
                    {gh?.status ?? "not_connected"}
                  </Badge>
                </div>

                {gh?.status === "connected" && (
                  <div className="space-y-2 rounded-md border border-[#272D38] bg-[#11141B] p-3 text-xs">
                    <div className="text-[#F4F4F5]">
                      Account: <strong>{gh.account_name || "GitHub"}</strong>
                    </div>
                    <div className="text-[#71717A]">
                      Permissions: {gh.scopes.join(", ") || "contents:read, metadata:read"}
                    </div>
                    {repos.length > 0 && (
                      <div className="text-[#A1A1AA]">
                        Accessible repos: {repos.map((r) => r.full_name).join(", ")}
                      </div>
                    )}
                  </div>
                )}
              </div>

              <div className="mt-4 flex justify-end">
                {gh?.status === "connected" ? (
                  <Button size="sm" variant="danger" onClick={() => handleDisconnect("github_app")}>
                    <Unplug className="h-3.5 w-3.5" />
                    Disconnect
                  </Button>
                ) : (
                  <Button size="sm" onClick={() => handleConnect("github_app")}>
                    <Plug className="h-3.5 w-3.5" />
                    Install GitHub App
                  </Button>
                )}
              </div>
            </Card>

            {/* Slack OAuth v2 Card */}
            <Card className="flex flex-col justify-between p-5">
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <MessageSquare className="h-5 w-5 text-[#38BDF8]" />
                    <SectionHeader title="Slack" description="Real-time issue & alert notifications" />
                  </div>
                  <Badge
                    tone={
                      slack?.status === "connected"
                        ? "success"
                        : slack?.status === "authorization_expired"
                          ? "warning"
                          : "neutral"
                    }
                  >
                    {slack?.status ?? "not_connected"}
                  </Badge>
                </div>

                {slack?.status === "connected" && (
                  <div className="space-y-2.5 rounded-md border border-[#272D38] bg-[#11141B] p-3 text-xs">
                    <div className="text-[#F4F4F5]">
                      Workspace: <strong>{slack.account_name || "Slack"}</strong>
                    </div>
                    {channels.length > 0 && (
                      <div className="flex items-center gap-2">
                        <select
                          aria-label="Slack channel"
                          value={selectedChannel}
                          onChange={(e) => setSelectedChannel(e.target.value)}
                          className="h-7 flex-1 rounded border border-[#272D38] bg-[#0B0D12] px-2 text-xs text-[#F4F4F5]"
                        >
                          <option value="">Select notification channel...</option>
                          {channels.map((c) => (
                            <option key={c.id} value={c.id}>
                              #{c.name}
                            </option>
                          ))}
                        </select>
                        <Button size="sm" variant="secondary" onClick={handleSaveChannel}>
                          Save
                        </Button>
                      </div>
                    )}
                  </div>
                )}
              </div>

              <div className="mt-4 flex justify-end">
                {slack?.status === "connected" ? (
                  <Button size="sm" variant="danger" onClick={() => handleDisconnect("slack")}>
                    <Unplug className="h-3.5 w-3.5" />
                    Disconnect
                  </Button>
                ) : (
                  <Button size="sm" onClick={() => handleConnect("slack")}>
                    <Plug className="h-3.5 w-3.5" />
                    Connect Slack
                  </Button>
                )}
              </div>
            </Card>
          </div>
        )}
      </div>
    </AppShell>
  );
}
