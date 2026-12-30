export const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const TOKEN_KEY = "erris_access_token";

export function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : null;
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string): void {
  if (typeof window !== "undefined") {
    window.localStorage.setItem(TOKEN_KEY, token);
  }
}

export function clearStoredToken(): void {
  if (typeof window !== "undefined") {
    window.localStorage.removeItem(TOKEN_KEY);
  }
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  has_password?: boolean;
}

export interface LinkedIdentity {
  provider: string;
  email: string;
  email_verified: boolean;
  created_at: string;
}

export interface UserSessionInfo {
  id: string;
  user_agent: string | null;
  ip_address: string | null;
  expires_at: string;
  created_at: string;
}

export interface WorkspaceIntegration {
  provider: string;
  status: "not_connected" | "connected" | "authorization_expired" | string;
  account_name?: string | null;
  scopes: string[];
  config: Record<string, unknown>;
  updated_at?: string | null;
}

export interface OrgSummary {
  id: string;
  name: string;
  slug: string;
  role: string;
}

export interface Project {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  platform: string;
}

export interface ApiKey {
  id: string;
  name: string;
  key_prefix: string;
  revoked_at: string | null;
  last_used_at: string | null;
  created_at: string;
}

export interface CreatedApiKey extends ApiKey {
  raw_key: string;
}

export interface OrgMember {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
}

export interface Issue {
  id: string;
  project_id: string;
  fingerprint: string;
  title: string;
  culprit: string | null;
  level: string;
  status: "unresolved" | "resolved" | "ignored" | string;
  event_count: number;
  first_seen: string;
  last_seen: string;
}

export interface StackFrame {
  filename?: string;
  function?: string;
  lineno?: number;
  colno?: number;
  in_app?: boolean;
}

export interface Breadcrumb {
  timestamp: string;
  category: string;
  type: string;
  level?: string;
  message?: string;
  data?: Record<string, unknown>;
}

export interface ErrisEvent {
  id: string;
  event_id: string;
  timestamp: string;
  environment: string;
  route: string | null;
  exception_type: string;
  exception_value: string;
  stacktrace: { frames?: StackFrame[] };
  breadcrumbs: Breadcrumb[];
  contexts: Record<string, unknown>;
  request: { method?: string; url?: string; route?: string; headers?: Record<string, string> } | null;
  tags: Record<string, string>;
  extra: Record<string, unknown>;
  release_version?: string | null;
}

export interface IssueDetail {
  issue: Issue;
  latest_event: ErrisEvent | null;
}

export interface Release {
  id: string;
  version: string;
  commit_sha: string | null;
  repository: string | null;
  deployed_at: string | null;
  created_at: string;
  event_count: number;
}

export interface InvestigationRecord {
  id: string;
  created_at: string;
  result: {
    summary: string;
    root_cause: string;
    stack_trace_evidence: string[];
    diagnostic_context_summary: string;
    suggested_fix: string;
    suggested_regression_test: string;
    source_code_available: boolean;
    source_code_notice: string;
    provider: string;
    model: string;
    total_tokens: number;
  };
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const method = (init.method ?? "GET").toUpperCase();
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = getCookie("erris_csrf");
    if (csrf) {
      headers.set("X-Erris-CSRF", csrf);
    }
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (res.status === 204) {
    return undefined as T;
  }

  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }

  if (!res.ok) {
    const detail =
      data && typeof data === "object" && "detail" in data
        ? String((data as { detail: unknown }).detail)
        : `Request failed (${res.status})`;
    if (res.status === 401 && typeof window !== "undefined") {
      clearStoredToken();
    }
    throw new ApiError(res.status, detail);
  }

  return data as T;
}

export const api = {
  register: (body: { email: string; password: string; full_name: string }) =>
    request<{ access_token: string; user: User }>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  login: (body: { email: string; password: string }) =>
    request<{ access_token: string; user: User }>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  logout: () => request<void>("/api/v1/auth/logout", { method: "POST" }),

  me: () => request<{ user: User; organizations: OrgSummary[] }>("/api/v1/auth/me"),

  listIdentities: () => request<LinkedIdentity[]>("/api/v1/auth/identities"),

  startLinkProvider: (provider: "google" | "github", currentPassword?: string) =>
    request<{ authorization_url: string }>(`/api/v1/auth/oauth/${provider}/link/start`, {
      method: "POST",
      body: JSON.stringify({ current_password: currentPassword ?? null }),
    }),

  unlinkProvider: (provider: string) =>
    request<void>(`/api/v1/auth/identities/${provider}`, { method: "DELETE" }),

  listSessions: () => request<UserSessionInfo[]>("/api/v1/auth/sessions"),

  revokeSession: (sessionId: string) =>
    request<void>(`/api/v1/auth/sessions/${sessionId}`, { method: "DELETE" }),

  listWorkspaceIntegrations: (orgId: string) =>
    request<WorkspaceIntegration[]>(`/api/v1/orgs/${orgId}/integrations`),

  connectWorkspaceIntegration: (orgId: string, provider: "github_app" | "slack") =>
    request<{ authorization_url: string }>(`/api/v1/orgs/${orgId}/integrations/${provider}/connect`, {
      method: "POST",
    }),

  disconnectWorkspaceIntegration: (orgId: string, provider: string) =>
    request<void>(`/api/v1/orgs/${orgId}/integrations/${provider}`, { method: "DELETE" }),

  listGitHubAppRepos: (orgId: string) =>
    request<Array<{ id: number; full_name: string; private: boolean; default_branch: string }>>(
      `/api/v1/orgs/${orgId}/integrations/github_app/repositories`,
    ),

  listSlackChannels: (orgId: string) =>
    request<Array<{ id: string; name: string }>>(`/api/v1/orgs/${orgId}/integrations/slack/channels`),

  selectSlackChannel: (orgId: string, body: { channel_id: string; channel_name: string }) =>
    request<{ channel_id: string; channel_name: string }>(
      `/api/v1/orgs/${orgId}/integrations/slack/channel`,
      { method: "POST", body: JSON.stringify(body) },
    ),

  createOrg: (body: { name: string; slug?: string }) =>
    request<OrgSummary>("/api/v1/orgs", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listOrgs: () => request<OrgSummary[]>("/api/v1/orgs"),

  listMembers: (orgId: string) => request<OrgMember[]>(`/api/v1/orgs/${orgId}/members`),

  addMember: (orgId: string, body: { email: string; role: string }) =>
    request<OrgMember>(`/api/v1/orgs/${orgId}/members`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateMemberRole: (orgId: string, memberId: string, role: string) =>
    request<OrgMember>(`/api/v1/orgs/${orgId}/members/${memberId}`, {
      method: "PATCH",
      body: JSON.stringify({ role }),
    }),

  listProjects: (orgId: string) => request<Project[]>(`/api/v1/orgs/${orgId}/projects`),

  createProject: (orgId: string, body: { name: string; platform: string }) =>
    request<{ project: Project; initial_api_key: CreatedApiKey }>(
      `/api/v1/orgs/${orgId}/projects`,
      { method: "POST", body: JSON.stringify(body) },
    ),

  listKeys: (projectId: string) => request<ApiKey[]>(`/api/v1/projects/${projectId}/keys`),

  createKey: (projectId: string, name: string) =>
    request<CreatedApiKey>(`/api/v1/projects/${projectId}/keys`, {
      method: "POST",
      body: JSON.stringify({ name }),
    }),

  rotateKey: (projectId: string, keyId: string) =>
    request<CreatedApiKey>(`/api/v1/projects/${projectId}/keys/${keyId}/rotate`, {
      method: "POST",
    }),

  revokeKey: (projectId: string, keyId: string) =>
    request<void>(`/api/v1/projects/${projectId}/keys/${keyId}`, {
      method: "DELETE",
    }),

  listIssues: (
    projectId: string,
    params?: { status?: string; level?: string; q?: string; limit?: number; offset?: number },
  ) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.level) qs.set("level", params.level);
    if (params?.q) qs.set("q", params.q);
    if (params?.limit) qs.set("limit", String(params.limit));
    if (params?.offset) qs.set("offset", String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<Issue[]>(`/api/v1/projects/${projectId}/issues${suffix}`);
  },

  getIssueDetail: (projectId: string, issueId: string) =>
    request<IssueDetail>(`/api/v1/projects/${projectId}/issues/${issueId}`),

  updateIssue: (projectId: string, issueId: string, body: { status?: string }) =>
    request<Issue>(`/api/v1/projects/${projectId}/issues/${issueId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  listIssueEvents: (projectId: string, issueId: string) =>
    request<ErrisEvent[]>(`/api/v1/projects/${projectId}/issues/${issueId}/events`),

  listReleases: (projectId: string) =>
    request<Release[]>(`/api/v1/projects/${projectId}/releases`),

  investigateIssue: (projectId: string, issueId: string) =>
    request<InvestigationRecord>(`/api/v1/projects/${projectId}/issues/${issueId}/investigate`, {
      method: "POST",
    }),

  listInvestigations: (projectId: string, issueId: string) =>
    request<InvestigationRecord[]>(`/api/v1/projects/${projectId}/issues/${issueId}/investigations`),

  getGitHubIntegration: (projectId: string) =>
    request<{ connected: boolean; repository?: string; default_branch?: string; has_token: boolean }>(
      `/api/v1/projects/${projectId}/integrations/github`,
    ),

  connectGitHubIntegration: (
    projectId: string,
    body: { repository: string; default_branch: string; access_token: string },
  ) =>
    request<{ connected: boolean; repository?: string; default_branch?: string; has_token: boolean }>(
      `/api/v1/projects/${projectId}/integrations/github`,
      { method: "POST", body: JSON.stringify(body) },
    ),

  listAlerts: (projectId: string) =>
    request<
      Array<{
        id: string;
        name: string;
        rule_type: string;
        is_enabled: boolean;
        channels: Record<string, string>;
      }>
    >(`/api/v1/projects/${projectId}/alerts`),

  createAlert: (
    projectId: string,
    body: {
      name: string;
      rule_type: string;
      threshold_config?: Record<string, number>;
      channels: Record<string, string>;
    },
  ) =>
    request<{
      id: string;
      name: string;
      rule_type: string;
      is_enabled: boolean;
      channels: Record<string, string>;
    }>(`/api/v1/projects/${projectId}/alerts`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  deleteAlert: (projectId: string, alertId: string) =>
    request<void>(`/api/v1/projects/${projectId}/alerts/${alertId}`, {
      method: "DELETE",
    }),

  sendTestEvent: async (apiKey: string, platform: string): Promise<{ accepted: number; batch_id: string }> => {
    const isPython = platform === "python" || platform === "fastapi";
    const sdkInfo = isPython
      ? { name: "erris-python", version: "0.1.0" }
      : { name: "@erris/sdk", version: "0.1.0" };

    const res = await fetch(`${API_BASE}/api/v1/events`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Erris-Key": apiKey,
      },
      body: JSON.stringify({
        sent_at: new Date().toISOString(),
        sdk: sdkInfo,
        events: [
          {
            schema_version: "1.0",
            event_id: crypto.randomUUID(),
            timestamp: new Date().toISOString(),
            level: "error",
            platform: platform === "nextjs" ? "nextjs-server" : platform,
            environment: "development",
            release: "0.1.0",
            exception: {
              type: "ErrisTestError",
              value: "Test exception sent from Erris onboarding",
              mechanism: { type: "manual", handled: true },
              stacktrace: {
                frames: [
                  {
                    filename: isPython ? "app/main.py" : "src/onboarding/test.ts",
                    function: "send_test_event",
                    lineno: 12,
                    colno: 5,
                    in_app: true,
                  },
                ],
              },
            },
            request: { method: "POST", route: "/onboarding/test" },
            breadcrumbs: [
              {
                timestamp: new Date().toISOString(),
                category: "lifecycle",
                type: "lifecycle",
                level: "info",
                message: "Onboarding test event triggered",
              },
            ],
            contexts: {},
            tags: { source: "onboarding" },
            extra: {},
            sdk: sdkInfo,
          },
        ],
      }),
    });
    if (!res.ok) {
      throw new ApiError(res.status, `Test ingestion failed (${res.status})`);
    }
    return (await res.json()) as { accepted: number; batch_id: string };
  },
};
