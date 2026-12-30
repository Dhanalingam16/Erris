"use client";

import { useCallback, useEffect, useState } from "react";
import { Link2, ShieldCheck, Unlink } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { Button } from "@/components/ui/Button";
import { ErrorState, Skeleton, useToast } from "@/components/ui/Feedback";
import { Input } from "@/components/ui/FormControls";
import { Modal } from "@/components/ui/Overlay";
import { Badge, Card, PageHeader, SectionHeader } from "@/components/ui/Surface";
import { api, ApiError, type LinkedIdentity, type User, type UserSessionInfo } from "@/lib/api";

export default function AccountSettingsPage() {
  const { notify } = useToast();
  const [user, setUser] = useState<User | null>(null);
  const [identities, setIdentities] = useState<LinkedIdentity[]>([]);
  const [sessions, setSessions] = useState<UserSessionInfo[]>([]);
  const [linkProvider, setLinkProvider] = useState<"google" | "github" | null>(null);
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAccount = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [meRes, idList, sessList] = await Promise.all([
        api.me(),
        api.listIdentities(),
        api.listSessions(),
      ]);
      setUser(meRes.user);
      setIdentities(idList);
      setSessions(sessList);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load account settings");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAccount();
  }, [loadAccount]);

  async function handleStartLink(e: React.FormEvent) {
    e.preventDefault();
    if (!linkProvider) return;
    setError(null);
    try {
      const res = await api.startLinkProvider(
        linkProvider,
        user?.has_password ? confirmPassword : undefined,
      );
      window.location.href = res.authorization_url;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to start provider linking");
    }
  }

  async function handleUnlink(provider: string) {
    setError(null);
    try {
      await api.unlinkProvider(provider);
      notify(`Unlinked ${provider}`, "info");
      await loadAccount();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to unlink provider");
    }
  }

  async function handleRevokeSession(sessionId: string) {
    setError(null);
    try {
      await api.revokeSession(sessionId);
      notify("Session revoked", "info");
      await loadAccount();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to revoke session");
    }
  }

  const linkedMap = new Map(identities.map((i) => [i.provider, i]));

  return (
    <AppShell breadcrumbs={[{ label: "Account" }, { label: "Security & Linked Accounts" }]}>
      <div className="mx-auto max-w-3xl space-y-6">
        <PageHeader
          title="Account & Connected Providers"
          description={user ? `Signed in as ${user.email}` : "Manage authentication providers and sessions"}
        />

        {error && <ErrorState message={error} onRetry={loadAccount} />}

        <Card className="p-5">
          <SectionHeader
            title="Authentication Providers"
            description="Link Google or GitHub for single sign-on. Reauthentication is required before linking."
          />

          {loading ? (
            <div className="mt-4 space-y-2">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : (
            <div className="mt-4 divide-y divide-[#272D38] rounded-md border border-[#272D38] bg-[#11141B]">
              {(["google", "github"] as const).map((provider) => {
                const linked = linkedMap.get(provider);
                return (
                  <div key={provider} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                    <div>
                      <div className="flex items-center gap-2 text-sm font-medium capitalize text-[#F4F4F5]">
                        <span>{provider}</span>
                        {linked ? (
                          <Badge tone="success">Linked</Badge>
                        ) : (
                          <Badge tone="neutral">Not linked</Badge>
                        )}
                      </div>
                      <div className="text-xs text-[#71717A]">
                        {linked ? linked.email : `Link your ${provider} identity to sign in faster`}
                      </div>
                    </div>

                    {linked ? (
                      <Button size="sm" variant="danger" onClick={() => handleUnlink(provider)}>
                        <Unlink className="h-3.5 w-3.5" />
                        Unlink
                      </Button>
                    ) : (
                      <Button size="sm" variant="secondary" onClick={() => setLinkProvider(provider)}>
                        <Link2 className="h-3.5 w-3.5" />
                        Link {provider}
                      </Button>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </Card>

        <Card className="p-5">
          <SectionHeader
            title="Active Sessions"
            description="Server-tracked refresh sessions for your account"
          />
          {loading ? (
            <div className="mt-4 space-y-2">
              <Skeleton className="h-8 w-full" />
            </div>
          ) : sessions.length === 0 ? (
            <p className="mt-3 text-xs text-[#71717A]">No active cookie sessions found.</p>
          ) : (
            <ul className="mt-4 divide-y divide-[#272D38] rounded-md border border-[#272D38] bg-[#11141B]">
              {sessions.map((s) => (
                <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs">
                  <div>
                    <div className="flex items-center gap-1.5 font-medium text-[#F4F4F5]">
                      <ShieldCheck className="h-3.5 w-3.5 text-[#22C55E]" />
                      <span>{s.ip_address || "Unknown IP"}</span>
                    </div>
                    <div className="truncate text-[11px] text-[#71717A]">
                      {s.user_agent || "Browser session"} · Expires {new Date(s.expires_at).toLocaleDateString()}
                    </div>
                  </div>
                  <Button size="sm" variant="ghost" onClick={() => handleRevokeSession(s.id)}>
                    Revoke
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Modal
          open={linkProvider !== null}
          onClose={() => {
            setLinkProvider(null);
            setConfirmPassword("");
          }}
          title={`Link ${linkProvider ?? ""} account`}
          description="Confirm your current password before linking an external sign-in provider."
          footer={
            <>
              <Button size="sm" variant="ghost" onClick={() => setLinkProvider(null)}>
                Cancel
              </Button>
              <Button size="sm" onClick={handleStartLink}>
                Continue
              </Button>
            </>
          }
        >
          <form onSubmit={handleStartLink} className="space-y-3">
            {user?.has_password ? (
              <Input
                id="confirmPassword"
                label="Current Password"
                type="password"
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
              />
            ) : (
              <p className="text-xs text-[#A1A1AA]">
                You will be redirected to {linkProvider} to verify ownership of the account.
              </p>
            )}
          </form>
        </Modal>
      </div>
    </AppShell>
  );
}
