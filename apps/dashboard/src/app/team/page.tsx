"use client";

import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { api, ApiError, type OrgMember, type OrgSummary } from "@/lib/api";

export default function TeamPage() {
  const [org, setOrg] = useState<OrgSummary | null>(null);
  const [members, setMembers] = useState<OrgMember[]>([]);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("member");
  const [error, setError] = useState<string | null>(null);

  async function loadTeam() {
    const me = await api.me();
    if (me.organizations.length > 0) {
      const currentOrg = me.organizations[0];
      setOrg(currentOrg);
      const list = await api.listMembers(currentOrg.id);
      setMembers(list);
    }
  }

  useEffect(() => {
    void loadTeam();
  }, []);

  async function handleInvite(e: React.FormEvent) {
    e.preventDefault();
    if (!org) return;
    setError(null);
    try {
      const added = await api.addMember(org.id, { email, role });
      setMembers((prev) => [...prev, added]);
      setEmail("");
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
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update role");
    }
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-3xl space-y-6">
        <div>
          <h1 className="text-2xl font-semibold">Organization & Team</h1>
          <p className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">
            {org ? `Managing members for ${org.name}` : "Loading organization..."}
          </p>
        </div>

        {error && (
          <div role="alert" className="rounded-md bg-red-500/10 px-3 py-2 text-sm text-red-500">
            {error}
          </div>
        )}

        <form
          onSubmit={handleInvite}
          className="flex flex-wrap items-end gap-3 rounded-lg border border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900"
        >
          <div className="flex-1 min-w-[200px]">
            <label htmlFor="memberEmail" className="block text-xs font-medium text-zinc-500">
              User Email
            </label>
            <input
              id="memberEmail"
              type="email"
              required
              placeholder="teammate@company.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 w-full rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700"
            />
          </div>
          <div>
            <label htmlFor="memberRole" className="block text-xs font-medium text-zinc-500">
              Role
            </label>
            <select
              id="memberRole"
              value={role}
              onChange={(e) => setRole(e.target.value)}
              className="mt-1 rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700 dark:bg-zinc-900"
            >
              <option value="member">Member</option>
              <option value="admin">Admin</option>
              <option value="owner">Owner</option>
            </select>
          </div>
          <button
            type="submit"
            className="rounded-md bg-indigo-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-indigo-500"
          >
            Add Member
          </button>
        </form>

        <div className="overflow-hidden rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-zinc-200 bg-zinc-50 text-xs text-zinc-500 dark:border-zinc-800 dark:bg-zinc-950">
              <tr>
                <th className="px-4 py-2.5">Name</th>
                <th className="px-4 py-2.5">Email</th>
                <th className="px-4 py-2.5">Role</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {members.map((m) => (
                <tr key={m.id}>
                  <td className="px-4 py-3 font-medium">{m.full_name || "—"}</td>
                  <td className="px-4 py-3 text-zinc-500">{m.email}</td>
                  <td className="px-4 py-3">
                    <select
                      aria-label={`Role for ${m.email}`}
                      value={m.role}
                      onChange={(e) => handleRoleChange(m.id, e.target.value)}
                      className="rounded border border-zinc-300 bg-transparent px-2 py-1 text-xs dark:border-zinc-700 dark:bg-zinc-900"
                    >
                      <option value="member">member</option>
                      <option value="admin">admin</option>
                      <option value="owner">owner</option>
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
