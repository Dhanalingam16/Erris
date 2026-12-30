"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import {
  AlertTriangle,
  BarChart3,
  ChevronRight,
  KeyRound,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Plug,
  Plus,
  ShieldCheck,
  Tag,
  Users,
  X,
} from "lucide-react";
import { api, clearStoredToken, type OrgSummary, type Project, type User } from "@/lib/api";
import { IconButton } from "@/components/ui/Button";
import { Dropdown, Tooltip } from "@/components/ui/Overlay";

export interface BreadcrumbItem {
  label: string;
  href?: string;
}

interface AppShellProps {
  projectId?: string;
  title?: string;
  breadcrumbs?: BreadcrumbItem[];
  headerActions?: ReactNode;
  children: ReactNode;
}

export function AppShell({
  projectId,
  title,
  breadcrumbs,
  headerActions,
  children,
}: AppShellProps) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<User | null>(null);
  const [orgs, setOrgs] = useState<OrgSummary[]>([]);
  const [selectedOrgId, setSelectedOrgId] = useState<string>("");
  const [projects, setProjects] = useState<Project[]>([]);
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const saved = window.localStorage.getItem("erris_sidebar_collapsed");
    if (saved === "true") setCollapsed(true);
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
          const orgId = res.organizations[0].id;
          setSelectedOrgId(orgId);
          const list = await api.listProjects(orgId);
          if (active) setProjects(list);
        }
      })
      .catch(() => {
        if (active) router.push("/login");
      });
    return () => {
      active = false;
    };
  }, [router]);

  async function handleOrgChange(orgId: string) {
    setSelectedOrgId(orgId);
    const list = await api.listProjects(orgId);
    setProjects(list);
    if (list.length > 0) {
      router.push(`/projects/${list[0].id}`);
    } else {
      router.push("/onboarding");
    }
  }

  function toggleCollapsed() {
    const next = !collapsed;
    setCollapsed(next);
    window.localStorage.setItem("erris_sidebar_collapsed", String(next));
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

  const projectNav = activeProject
    ? [
        { href: `/projects/${activeProject.id}`, label: "Overview", icon: BarChart3 },
        { href: `/projects/${activeProject.id}/issues`, label: "Issues", icon: AlertTriangle },
        { href: `/projects/${activeProject.id}/releases`, label: "Releases", icon: Tag },
        { href: `/projects/${activeProject.id}/settings`, label: "Settings & Keys", icon: KeyRound },
      ]
    : [];

  const workspaceNav = [
    { href: "/integrations", label: "Integrations", icon: Plug },
    { href: "/team", label: "Team", icon: Users },
    { href: "/settings/account", label: "Account", icon: ShieldCheck },
    { href: "/onboarding", label: "New Project", icon: Plus },
  ];

  const initials = (user?.full_name || user?.email || "E")
    .split(/[\s@]+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("");

  const renderSidebarBody = (isMobile: boolean) => {
    const isCompact = !isMobile && collapsed;

    return (
      <div className="flex h-full flex-col justify-between">
        <div>
          <div className="flex h-13 items-center justify-between border-b border-[#272D38] px-3.5">
            <Link href="/" className="flex items-center gap-2.5 text-sm font-semibold tracking-tight">
              <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[#8B5CF6] text-xs font-bold text-white shadow-xs">
                E
              </span>
              {!isCompact && <span className="text-[#F4F4F5]">Erris</span>}
            </Link>
            {isMobile ? (
              <IconButton label="Close navigation" onClick={() => setMobileOpen(false)}>
                <X className="h-4 w-4" />
              </IconButton>
            ) : (
              <IconButton
                label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                onClick={toggleCollapsed}
              >
                {collapsed ? (
                  <PanelLeftOpen className="h-4 w-4" />
                ) : (
                  <PanelLeftClose className="h-4 w-4" />
                )}
              </IconButton>
            )}
          </div>

          {!isCompact && (orgs.length > 0 || projects.length > 0) && (
            <div className="space-y-2 border-b border-[#272D38] p-3">
              {orgs.length > 0 && (
                <div>
                  <label htmlFor="workspace-select" className="sr-only">
                    Workspace
                  </label>
                  <select
                    id="workspace-select"
                    value={selectedOrgId}
                    onChange={(e) => handleOrgChange(e.target.value)}
                    className="h-7 w-full rounded border border-[#272D38] bg-[#0B0D12] px-2 text-xs text-[#A1A1AA] focus:border-[#8B5CF6] focus:outline-none"
                  >
                    {orgs.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              {projects.length > 0 && (
                <div>
                  <label htmlFor="project-select" className="sr-only">
                    Active project
                  </label>
                  <select
                    id="project-select"
                    value={activeProject?.id ?? ""}
                    onChange={(e) => {
                      setMobileOpen(false);
                      router.push(`/projects/${e.target.value}`);
                    }}
                    className="h-8 w-full rounded-md border border-[#272D38] bg-[#171B24] px-2.5 text-xs font-medium text-[#F4F4F5] focus:border-[#8B5CF6] focus:outline-none"
                  >
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} · {p.platform}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          )}

          <nav aria-label="Primary navigation" className="space-y-4 p-2.5">
            {projectNav.length > 0 && (
              <div className="space-y-0.5">
                {!isCompact && (
                  <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-[#71717A]">
                    Project
                  </div>
                )}
                {projectNav.map((item) => {
                  const Icon = item.icon;
                  const active =
                    pathname === item.href ||
                    (item.label === "Issues" && pathname.includes("/issues"));
                  const link = (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={() => setMobileOpen(false)}
                      className={`flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors ${
                        isCompact ? "justify-center" : ""
                      } ${
                        active
                          ? "bg-[rgba(139,92,246,0.12)] text-[#A78BFA]"
                          : "text-[#A1A1AA] hover:bg-[#1D222D] hover:text-[#F4F4F5]"
                      }`}
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      {!isCompact && <span>{item.label}</span>}
                    </Link>
                  );
                  return isCompact ? (
                    <Tooltip key={item.href} label={item.label}>
                      {link}
                    </Tooltip>
                  ) : (
                    link
                  );
                })}
              </div>
            )}

            <div className="space-y-0.5">
              {!isCompact && (
                <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-[#71717A]">
                  Workspace
                </div>
              )}
              {workspaceNav.map((item) => {
                const Icon = item.icon;
                const active = pathname === item.href;
                const link = (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    className={`flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors ${
                      isCompact ? "justify-center" : ""
                    } ${
                      active
                        ? "bg-[rgba(139,92,246,0.12)] text-[#A78BFA]"
                        : "text-[#A1A1AA] hover:bg-[#1D222D] hover:text-[#F4F4F5]"
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    {!isCompact && <span>{item.label}</span>}
                  </Link>
                );
                return isCompact ? (
                  <Tooltip key={item.href} label={item.label}>
                    {link}
                  </Tooltip>
                ) : (
                  link
                );
              })}
            </div>
          </nav>
        </div>

        <div className="border-t border-[#272D38] p-2.5">
          <div
            className={`flex items-center gap-2.5 rounded-md px-2 py-1.5 ${
              isCompact ? "justify-center" : "justify-between"
            }`}
          >
            <div className="flex min-w-0 items-center gap-2">
              <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#202631] text-[10px] font-semibold text-[#A78BFA]">
                {initials || "E"}
              </span>
              {!isCompact && (
                <span className="truncate text-xs text-[#A1A1AA]">
                  {user?.email ?? "Loading..."}
                </span>
              )}
            </div>
            {!isCompact && (
              <IconButton label="Sign out" onClick={handleLogout}>
                <LogOut className="h-3.5 w-3.5" />
              </IconButton>
            )}
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="flex min-h-screen bg-[#0B0D12] text-[#F4F4F5]">
      {/* Desktop Collapsible Sidebar */}
      <aside
        className={`hidden shrink-0 border-r border-[#272D38] bg-[#11141B] transition-[width] duration-200 md:block ${
          collapsed ? "w-[72px]" : "w-[248px]"
        }`}
      >
        <div className="sticky top-0 h-screen">{renderSidebarBody(false)}</div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 flex bg-black/70 md:hidden"
          onClick={() => setMobileOpen(false)}
        >
          <aside
            className="h-full w-[260px] border-r border-[#272D38] bg-[#11141B]"
            onClick={(e) => e.stopPropagation()}
          >
            {renderSidebarBody(true)}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-13 items-center justify-between gap-4 border-b border-[#272D38] bg-[#0B0D12]/90 px-4 backdrop-blur-sm md:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <IconButton
              label="Open navigation"
              className="md:hidden"
              onClick={() => setMobileOpen(true)}
            >
              <Menu className="h-4 w-4" />
            </IconButton>

            <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-xs">
              {breadcrumbs && breadcrumbs.length > 0 ? (
                breadcrumbs.map((crumb, idx) => (
                  <span key={`${crumb.label}-${idx}`} className="flex items-center gap-1.5 truncate">
                    {idx > 0 && <ChevronRight className="h-3 w-3 shrink-0 text-[#71717A]" />}
                    {crumb.href ? (
                      <Link href={crumb.href} className="truncate text-[#A1A1AA] hover:text-[#F4F4F5]">
                        {crumb.label}
                      </Link>
                    ) : (
                      <span className="truncate font-medium text-[#F4F4F5]">{crumb.label}</span>
                    )}
                  </span>
                ))
              ) : (
                <span className="truncate font-medium text-[#F4F4F5]">{title ?? "Erris"}</span>
              )}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            {headerActions}
            <Dropdown
              trigger={
                <button
                  type="button"
                  aria-label="Account menu"
                  className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-[#272D38] bg-[#171B24] text-[11px] font-semibold text-[#A78BFA] hover:border-[#8B5CF6]/50"
                >
                  {initials || "E"}
                </button>
              }
            >
              <div className="border-b border-[#272D38] px-2.5 py-2">
                <div className="truncate text-xs font-medium text-[#F4F4F5]">
                  {user?.full_name || "Developer"}
                </div>
                <div className="truncate text-[11px] text-[#71717A]">{user?.email}</div>
              </div>
              <Link
                href="/team"
                className="mt-1 flex items-center gap-2 rounded px-2.5 py-1.5 text-xs text-[#A1A1AA] hover:bg-[#1D222D] hover:text-[#F4F4F5]"
              >
                <Users className="h-3.5 w-3.5" />
                Team Management
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs text-[#EF5350] hover:bg-[#EF5350]/10"
              >
                <LogOut className="h-3.5 w-3.5" />
                Sign out
              </button>
            </Dropdown>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1360px] flex-1 px-4 py-6 md:px-6">{children}</main>
      </div>
    </div>
  );
}
