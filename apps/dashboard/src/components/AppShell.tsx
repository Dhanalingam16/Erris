"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  KeyRound,
  LogOut,
  Moon,
  Plus,
  Sun,
  Tag,
  Users,
} from "lucide-react";
import { api, clearStoredToken, type OrgSummary, type Project, type User } from "@/lib/api";

interface AppShellProps {
  projectId?: string;
  children: React.ReactNode;
}

export function AppShell({ projectId, children }: AppShellProps) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<User | null>(null);
  const [orgs, setOrgs] = useState<OrgSummary[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [dark, setDark] = useState(true);

  useEffect(() => {
    const saved = window.localStorage.getItem("erris_theme");
    const isDark = saved !== "light";
    setDark(isDark);
    document.documentElement.classList.toggle("dark", isDark);
  }, []);

  useEffect(() => {
    let active = true;
    api
      .me()
      .then(async (res) => {
        if (!active) return;
        setUser(res.user);
        setOrgs(res.organizations);
        if (res.organizations.length > 0) {
          const allProjects = await api.listProjects(res.organizations[0].id);
          if (active) setProjects(allProjects);
        }
      })
      .catch(() => {
        if (active) router.push("/login");
      });
    return () => {
      active = false;
    };
  }, [router]);

  function toggleTheme() {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    window.localStorage.setItem("erris_theme", next ? "dark" : "light");
  }

  async function handleLogout() {
    try {
      await api.logout();
    } finally {
      clearStoredToken();
      router.push("/login");
    }
  }

  const activeProject = projects.find((p) => p.id === projectId) ?? projects[0];

  const navItems = activeProject
    ? [
        { href: `/projects/${activeProject.id}`, label: "Overview", icon: BarChart3 },
        { href: `/projects/${activeProject.id}/issues`, label: "Issues", icon: AlertTriangle },
        { href: `/projects/${activeProject.id}/releases`, label: "Releases", icon: Tag },
        { href: `/projects/${activeProject.id}/settings`, label: "Settings & Keys", icon: KeyRound },
      ]
    : [];

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside
        aria-label="Primary navigation"
        className="w-full border-b border-zinc-200 bg-white px-4 py-4 dark:border-zinc-800 dark:bg-zinc-900 md:w-64 md:border-b-0 md:border-r"
      >
        <div className="flex items-center justify-between">
          <Link href="/" className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-indigo-600 text-xs font-bold text-white">
              E
            </span>
            Erris
          </Link>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle theme"
            className="rounded-md p-1.5 text-zinc-500 hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-800"
          >
            {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>

        {orgs.length > 0 && (
          <div className="mt-4 text-xs text-zinc-500 dark:text-zinc-400">
            <span className="font-medium uppercase tracking-wider">Org:</span> {orgs[0].name}
          </div>
        )}

        {projects.length > 0 && (
          <div className="mt-3">
            <label htmlFor="project-select" className="sr-only">
              Active project
            </label>
            <select
              id="project-select"
              value={activeProject?.id ?? ""}
              onChange={(e) => router.push(`/projects/${e.target.value}`)}
              className="w-full rounded-md border border-zinc-200 bg-zinc-50 px-2.5 py-1.5 text-sm dark:border-zinc-700 dark:bg-zinc-800"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.platform})
                </option>
              ))}
            </select>
          </div>
        )}

        <nav className="mt-5 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href || (item.label === "Issues" && pathname.includes("/issues"));
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition ${
                  active
                    ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                    : "text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
                }`}
              >
                <Icon className="h-4 w-4" />
                {item.label}
              </Link>
            );
          })}

          <Link
            href="/team"
            className={`flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition ${
              pathname === "/team"
                ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                : "text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
            }`}
          >
            <Users className="h-4 w-4" />
            Team
          </Link>

          <Link
            href="/onboarding"
            className="flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
          >
            <Plus className="h-4 w-4" />
            New Project
          </Link>
        </nav>

        <div className="mt-8 border-t border-zinc-200 pt-4 dark:border-zinc-800">
          {user && (
            <div className="mb-2 truncate text-xs text-zinc-500 dark:text-zinc-400">
              {user.email}
            </div>
          )}
          <button
            type="button"
            onClick={handleLogout}
            className="flex w-full items-center gap-2 rounded-md px-3 py-1.5 text-sm text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
          >
            <LogOut className="h-4 w-4" />
            Sign out
          </button>
        </div>
      </aside>

      <main className="flex-1 p-6 md:p-8">{children}</main>
    </div>
  );
}
