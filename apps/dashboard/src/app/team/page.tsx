"use client";

import { useCallback, useEffect, useState } from "react";
import { UserPlus, Users } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { Button } from "@/components/ui/Button";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { EmptyState, ErrorState, Skeleton, useToast } from "@/components/ui/Feedback";
import { Input, Select } from "@/components/ui/FormControls";
import { Badge, Card, PageHeader } from "@/components/ui/Surface";
import { api, ApiError, type OrgMember, type OrgSummary } from "@/lib/api";

export default function TeamPage() {
  const { notify } = useToast();
  const [org, setOrg] = useState<OrgSummary | null>(null);
  const [members, setMembers] = useState<OrgMember[]>([]);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("member");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadTeam = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const me = await api.me();
      if (me.organizations.length > 0) {
        const currentOrg = me.organizations[0];
        setOrg(currentOrg);
        setMembers(await api.listMembers(currentOrg.id));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load team members");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadTeam();
  }, [loadTeam]);

  const canManage = org?.role === "owner" || org?.role === "admin";

  async function handleInvite(e: React.FormEvent) {
    e.preventDefault();
    if (!org) return;
    setError(null);
    try {
      const added = await api.addMember(org.id, { email, role });
      setMembers((prev) => [...prev, added]);
      setEmail("");
      notify("Member added to workspace", "success");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to add member");
    }
  }

  async function handleRoleChange(memberId: string, nextRole: string) {
    if (!org) return;
    setError(null);
    try {
      const updated = await api.updateMemberRole(org.id, memberId, nextRole);
      setMembers((prev) => prev.map((m) => (m.id === memberId ? updated : m)));
      notify("Member role updated", "success");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update role");
    }
  }

  const columns: Column<OrgMember>[] = [
    {
      key: "name",
      header: "Member",
      render: (m) => (
        <div>
          <div className="font-medium text-[#F4F4F5]">{m.full_name || "—"}</div>
          <div className="text-xs text-[#71717A]">{m.email}</div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Membership",
      render: () => <Badge tone="success">Active</Badge>,
    },
    {
      key: "role",
      header: "Role",
      align: "right",
      render: (m) =>
        canManage ? (
          <select
            aria-label={`Role for ${m.email}`}
            value={m.role}
            onChange={(e) => handleRoleChange(m.id, e.target.value)}
            className="h-7 rounded border border-[#272D38] bg-[#0B0D12] px-2 text-xs text-[#F4F4F5] focus:border-[#8B5CF6] focus:outline-none"
          >
            <option value="member">member</option>
            <option value="admin">admin</option>
            <option value="owner">owner</option>
          </select>
        ) : (
          <Badge tone="neutral" className="capitalize">
            {m.role}
          </Badge>
        ),
    },
  ];

  return (
    <AppShell breadcrumbs={[{ label: "Workspace" }, { label: "Team" }]}>
      <div className="space-y-5">
        <PageHeader
          title="Team Management"
          description={
            org ? `Members and role-based access for ${org.name}` : "Workspace members"
          }
        />

        {error && <ErrorState message={error} onRetry={loadTeam} />}

        {canManage && (
          <Card className="p-4">
            <form onSubmit={handleInvite} className="flex flex-wrap items-end gap-3">
              <div className="min-w-[220px] flex-1">
                <Input
                  id="memberEmail"
                  label="Add Existing User by Email"
                  type="email"
                  required
                  placeholder="teammate@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
              <div className="w-36">
                <Select
                  id="memberRole"
                  label="Role"
                  value={role}
                  onChange={(e) => setRole(e.target.value)}
                >
                  <option value="member">Member</option>
                  <option value="admin">Admin</option>
                  <option value="owner">Owner</option>
                </Select>
              </div>
              <Button type="submit">
                <UserPlus className="h-3.5 w-3.5" />
                Add Member
              </Button>
            </form>
          </Card>
        )}

        {loading ? (
          <Card className="space-y-2 p-4">
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
          </Card>
        ) : members.length === 0 ? (
          <EmptyState
            icon={<Users className="h-7 w-7" />}
            title="No workspace members"
            description="Create a workspace during onboarding to invite team members."
          />
        ) : (
          <DataTable columns={columns} rows={members} rowKey={(m) => m.id} />
        )}
      </div>
    </AppShell>
  );
}
