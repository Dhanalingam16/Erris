"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import {
  Activity,
  AlertCircle,
  Bell,
  ChevronRight,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Plug,
  Search,
  Settings,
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
  const [searchQuery, setSearchQuery] = useState("");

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

  function handleQuickSearch(e: FormEvent) {
    e.preventDefault();
    if (!activeProject || !searchQuery.trim()) return;
    router.push(`/projects/${activeProject.id}/issues?q=${encodeURIComponent(searchQuery.trim())}`);
  }

  const primaryNav = activeProject
    ? [
        { href: `/projects/${activeProject.id}`, label: "Overview", icon: LayoutDashboard },
        { href: `/projects/${activeProject.id}/issues`, label: "Issues", icon: AlertCircle },
        { href: `/projects/${activeProject.id}/events`, label: "Events", icon: Activity },
        { href: `/projects/${activeProject.id}/releases`, label: "Releases", icon: Tag },
      ]
    : [];

  const workspaceNav = [
    { href: "/projects", label: "Projects", icon: FolderKanban },
    { href: "/integrations", label: "Integrations", icon: Plug },
    {
      href: activeProject ? `/projects/${activeProject.id}/settings` : "/settings/account",
      label: "Settings",
      icon: Settings,
    },
  ];

  const initials = (user?.full_name || user?.email || "E")
    .split(/[\s@]+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("");

  const renderSidebarBody = (isMobile: boolean) => {
    const isCompact = !isMobile && collapsed;

    return (
      <div className="flex h-full flex-col justify-between bg-[#FAFAFA]">
        <div>
          <div className="flex h-12 items-center justify-between border-b border-[#EAEAEA] px-3.5">
            <Link href="/" className="flex items-center gap-2 text-sm font-semibold tracking-tight">
              <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-[#635BFF] text-[11px] font-bold text-white">
                E
              </span>
              {!isCompact && <span className="text-[#171717]">Erris</span>}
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

          {!isCompact && orgs.length > 0 && (
            <div className="border-b border-[#EAEAEA] p-2.5">
              <label htmlFor="workspace-select" className="sr-only">
                Workspace
              </label>
              <select
                id="workspace-select"
                value={selectedOrgId}
                onChange={(e) => handleOrgChange(e.target.value)}
                className="h-7 w-full rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-2 text-xs font-medium text-[#171717] transition-colors focus:border-[#635BFF] focus:outline-none"
              >
                {orgs.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.name}
                  </option>
                ))}
              </select>
            </div>
          )}

          <nav aria-label="Primary navigation" className="space-y-4 p-2.5">
            {primaryNav.length > 0 && (
              <div className="space-y-0.5">
                {!isCompact && (
                  <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-[#A3A3A3]">
                    Monitor
                  </div>
                )}
                {primaryNav.map((item) => {
                  const Icon = item.icon;
                  const active =
                    pathname === item.href ||
                    (item.label === "Issues" && pathname.includes("/issues")) ||
                    (item.label === "Events" && pathname.includes("/events"));
                  const link = (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={() => setMobileOpen(false)}
                      className={`flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors duration-150 ${
                        isCompact ? "justify-center" : ""
                      } ${
                        active
                          ? "bg-[#635BFF]/[0.08] text-[#635BFF]"
                          : "text-[#737373] hover:bg-[#F4F4F5] hover:text-[#171717]"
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
                <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-[#A3A3A3]">
                  Workspace
                </div>
              )}
              {workspaceNav.map((item) => {
                const Icon = item.icon;
                const active =
                  pathname === item.href ||
                  (item.label === "Settings" &&
                    (pathname.includes("/settings") || pathname === "/team"));
                const link = (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    className={`flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors duration-150 ${
                      isCompact ? "justify-center" : ""
                    } ${
                      active
                        ? "bg-[#635BFF]/[0.08] text-[#635BFF]"
                        : "text-[#737373] hover:bg-[#F4F4F5] hover:text-[#171717]"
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

        <div className="border-t border-[#EAEAEA] p-2.5">
          <div
            className={`flex items-center gap-2 rounded-md px-2 py-1.5 ${
              isCompact ? "justify-center" : "justify-between"
            }`}
          >
            <div className="flex min-w-0 items-center gap-2">
              <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#635BFF]/10 text-[10px] font-semibold text-[#635BFF]">
                {initials || "E"}
              </span>
              {!isCompact && (
                <span className="truncate text-xs text-[#737373]">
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
    <div className="flex min-h-screen bg-[#FFFFFF] text-[#171717]">
      {/* Desktop Collapsible Sidebar */}
      <aside
        className={`hidden shrink-0 border-r border-[#EAEAEA] bg-[#FAFAFA] transition-[width] duration-150 md:block ${
          collapsed ? "w-[64px]" : "w-[232px]"
        }`}
      >
        <div className="sticky top-0 h-screen">{renderSidebarBody(false)}</div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 flex bg-[#171717]/25 md:hidden"
          onClick={() => setMobileOpen(false)}
        >
          <aside
            className="h-full w-[248px] border-r border-[#EAEAEA] bg-[#FAFAFA]"
            onClick={(e) => e.stopPropagation()}
          >
            {renderSidebarBody(true)}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-12 items-center justify-between gap-3 border-b border-[#EAEAEA] bg-[#FFFFFF]/95 px-4 backdrop-blur-xs md:px-6">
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
                    {idx > 0 && <ChevronRight className="h-3 w-3 shrink-0 text-[#A3A3A3]" />}
                    {crumb.href ? (
                      <Link href={crumb.href} className="truncate text-[#737373] hover:text-[#171717]">
                        {crumb.label}
                      </Link>
                    ) : (
                      <span className="truncate font-medium text-[#171717]">{crumb.label}</span>
                    )}
                  </span>
                ))
              ) : (
                <span className="truncate font-medium text-[#171717]">{title ?? "Erris"}</span>
              )}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            {projects.length > 0 && (
              <div className="hidden sm:block">
                <label htmlFor="header-project-select" className="sr-only">
                  Project
                </label>
                <select
                  id="header-project-select"
                  value={activeProject?.id ?? ""}
                  onChange={(e) => router.push(`/projects/${e.target.value}`)}
                  className="h-7 rounded-md border border-[#EAEAEA] bg-[#FAFAFA] px-2 text-xs font-medium text-[#171717] transition-colors focus:border-[#635BFF] focus:outline-none"
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {activeProject && (
              <form onSubmit={handleQuickSearch} className="hidden lg:block">
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#A3A3A3]" />
                  <input
                    type="search"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search issues..."
                    aria-label="Search issues"
                    className="h-7 w-44 rounded-md border border-[#EAEAEA] bg-[#FAFAFA] pl-7 pr-2 text-xs text-[#171717] placeholder:text-[#A3A3A3] transition-colors focus:w-56 focus:border-[#635BFF] focus:bg-[#FFFFFF] focus:outline-none"
                  />
                </div>
              </form>
            )}

            {headerActions}

            <Dropdown
              trigger={
                <IconButton label="Notifications">
                  <Bell className="h-4 w-4" />
                </IconButton>
              }
            >
              <div className="px-2.5 py-2">
                <div className="text-xs font-medium text-[#171717]">Notifications</div>
                <p className="mt-1 text-[11px] text-[#737373]">
                  {activeProject
                    ? `Monitoring ${activeProject.name}. View recent issues for activity.`
                    : "Select or create a project to monitor errors."}
                </p>
                {activeProject && (
                  <Link
                    href={`/projects/${activeProject.id}/issues`}
                    className="mt-2 inline-block text-[11px] font-medium text-[#635BFF] hover:text-[#5146E5]"
                  >
                    Open issues →
                  </Link>
                )}
              </div>
            </Dropdown>

            <Dropdown
              trigger={
                <button
                  type="button"
                  aria-label="Account menu"
                  className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-[#EAEAEA] bg-[#F7F7F8] text-[11px] font-semibold text-[#635BFF] transition-colors hover:border-[#635BFF]/40"
                >
                  {initials || "E"}
                </button>
              }
            >
              <div className="border-b border-[#EAEAEA] px-2.5 py-2">
                <div className="truncate text-xs font-medium text-[#171717]">
                  {user?.full_name || "Developer"}
                </div>
                <div className="truncate text-[11px] text-[#737373]">{user?.email}</div>
              </div>
              <Link
                href="/settings/account"
                className="mt-1 flex items-center gap-2 rounded px-2.5 py-1.5 text-xs text-[#737373] hover:bg-[#F7F7F8] hover:text-[#171717]"
              >
                <ShieldCheck className="h-3.5 w-3.5" />
                Account & Providers
              </Link>
              <Link
                href="/team"
                className="flex items-center gap-2 rounded px-2.5 py-1.5 text-xs text-[#737373] hover:bg-[#F7F7F8] hover:text-[#171717]"
              >
                <Users className="h-3.5 w-3.5" />
                Team Management
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                className="flex w-full items-center gap-2 rounded px-2.5 py-1.5 text-left text-xs text-[#DC2626] hover:bg-[#DC2626]/8"
              >
                <LogOut className="h-3.5 w-3.5" />
                Sign out
              </button>
            </Dropdown>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1320px] flex-1 px-4 py-6 md:px-6">{children}</main>
      </div>
    </div>
  );
}
