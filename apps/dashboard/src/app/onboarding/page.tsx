"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Globe,
  Layers,
  Send,
  Server,
  Terminal,
} from "lucide-react";
import { api, ApiError, type OrgSummary } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/FormControls";
import { CopyButton, ErrorState, useToast } from "@/components/ui/Feedback";
import { Tabs } from "@/components/ui/Overlay";
import { Badge, Card } from "@/components/ui/Surface";

type PlatformId = "nextjs" | "node" | "browser" | "javascript" | "python" | "fastapi";

const PLATFORMS: Array<{ id: PlatformId; name: string; desc: string; icon: typeof Server }> = [
  { id: "nextjs", name: "Next.js", desc: "App Router & Pages Router", icon: Layers },
  { id: "node", name: "Node.js", desc: "Express, Fastify, workers", icon: Server },
  { id: "python", name: "Python", desc: "Standalone scripts & workers", icon: Terminal },
  { id: "fastapi", name: "FastAPI", desc: "ASGI middleware & async APIs", icon: Server },
  { id: "browser", name: "Browser", desc: "React, Vue, SPA clients", icon: Globe },
  { id: "javascript", name: "JavaScript", desc: "Universal TS/JS runtime", icon: Terminal },
];

export default function OnboardingPage() {
  const router = useRouter();
  const { notify } = useToast();
  const [step, setStep] = useState(1);
  const [orgs, setOrgs] = useState<OrgSummary[]>([]);
  const [selectedOrgId, setSelectedOrgId] = useState("");
  const [orgName, setOrgName] = useState("");
  const [projectName, setProjectName] = useState("");
  const [platform, setPlatform] = useState<PlatformId>("nextjs");
  const [sdkTab, setSdkTab] = useState<string>("nextjs-app");
  const [createdKey, setCreatedKey] = useState<string | null>(null);
  const [createdProjectId, setCreatedProjectId] = useState<string | null>(null);
  const [revealKey, setRevealKey] = useState(false);
  const [testResult, setTestResult] = useState<string | null>(null);
  const [sendingTest, setSendingTest] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api
      .me()
      .then((res) => {
        setOrgs(res.organizations);
        if (res.organizations.length > 0) {
          setSelectedOrgId(res.organizations[0].id);
        }
      })
      .catch(() => router.push("/login"));
  }, [router]);

  const totalSteps = 5;
  const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

  async function handleCreateOrg(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const org = await api.createOrg({ name: orgName });
      setOrgs((prev) => [...prev, org]);
      setSelectedOrgId(org.id);
      setOrgName("");
      notify("Workspace created", "success");
      setStep(3);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create workspace");
    } finally {
      setLoading(false);
    }
  }

  async function handleCreateProject(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedOrgId) return;
    setError(null);
    setLoading(true);
    try {
      const res = await api.createProject(selectedOrgId, {
        name: projectName,
        platform,
      });
      setCreatedKey(res.initial_api_key.raw_key);
      setCreatedProjectId(res.project.id);
      setSdkTab(platform === "nextjs" ? "nextjs-app" : platform);
      notify("Project created", "success");
      setStep(4);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create project");
    } finally {
      setLoading(false);
    }
  }

  async function handleSendTestEvent() {
    if (!createdKey) return;
    setError(null);
    setSendingTest(true);
    try {
      const res = await api.sendTestEvent(createdKey, platform);
      setTestResult(`Accepted ${res.accepted} event (batch ${res.batch_id.slice(0, 8)}...)`);
      notify("Test event ingested", "success");
      setStep(5);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to send test event");
    } finally {
      setSendingTest(false);
    }
  }

  const keyForSnippet = revealKey && createdKey ? createdKey : "process.env.ERRIS_API_KEY!";
  const maskedKey = createdKey ? `${createdKey.slice(0, 14)}${"•".repeat(16)}` : "";

  const snippetByTab: Record<string, string> = {
    "nextjs-app": `// instrumentation.ts
import { init } from "@erris/sdk";
import { captureAppRouterError } from "@erris/sdk/nextjs/app-router";

export function register() {
  init({
    apiKey: ${revealKey && createdKey ? `"${createdKey}"` : keyForSnippet},
    endpoint: "${apiUrl}",
    platform: "nextjs-server",
    environment: process.env.NODE_ENV,
  });
}

export const onRequestError = captureAppRouterError;`,
    "nextjs-pages": `// pages/api/example.ts
import { init } from "@erris/sdk";
import { withErrisApiHandler } from "@erris/sdk/nextjs/pages-router";

init({
  apiKey: ${revealKey && createdKey ? `"${createdKey}"` : keyForSnippet},
  endpoint: "${apiUrl}",
  platform: "nextjs-server",
});

export default withErrisApiHandler(async (req, res) => {
  res.status(200).json({ ok: true });
}, "/api/example");`,
    node: `import { init, captureException, close } from "@erris/sdk";

init({
  apiKey: ${revealKey && createdKey ? `"${createdKey}"` : keyForSnippet},
  endpoint: "${apiUrl}",
  platform: "node",
  environment: process.env.NODE_ENV,
});`,
    browser: `import { init, captureException } from "@erris/sdk";

init({
  apiKey: ${revealKey && createdKey ? `"${createdKey}"` : keyForSnippet},
  endpoint: "${apiUrl}",
  platform: "browser",
  environment: "production",
});`,
    python: `import erris_sdk

erris_sdk.init(
    api_key=${revealKey && createdKey ? `"${createdKey}"` : 'os.environ["ERRIS_API_KEY"]'},
    endpoint="${apiUrl}",
    environment="production",
    release="1.0.0",
)`,
    fastapi: `import os
from fastapi import FastAPI
import erris_sdk
from erris_sdk.integrations.asgi import ErrisAsgiMiddleware

erris_sdk.init(
    api_key=${revealKey && createdKey ? `"${createdKey}"` : 'os.environ["ERRIS_API_KEY"]'},
    endpoint="${apiUrl}",
    platform="fastapi",
    environment="production",
    release="1.0.0",
)

app = FastAPI()
app.add_middleware(ErrisAsgiMiddleware)`,
  };

  return (
    <div className="min-h-screen bg-[#0B0D12] px-4 py-8">
      <div className="mx-auto max-w-2xl space-y-6">
        <div className="flex items-center justify-between">
          <Link href="/" className="flex items-center gap-2 text-sm font-semibold">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-[#8B5CF6] text-xs font-bold text-white">
              E
            </span>
            <span className="text-[#F4F4F5]">Erris Onboarding</span>
          </Link>
          <Badge tone="primary">
            Step {step} of {totalSteps}
          </Badge>
        </div>

        {/* Step Progress Bar */}
        <div className="grid grid-cols-5 gap-1.5" aria-label="Onboarding progress">
          {[1, 2, 3, 4, 5].map((s) => (
            <div
              key={s}
              className={`h-1 rounded-full transition-colors ${
                s <= step ? "bg-[#8B5CF6]" : "bg-[#272D38]"
              }`}
            />
          ))}
        </div>

        {error && <ErrorState message={error} />}

        <Card className="p-6">
          {step === 1 && (
            <div className="space-y-4">
              <h1 className="text-lg font-semibold text-[#F4F4F5]">Welcome to Erris</h1>
              <p className="text-xs leading-relaxed text-[#A1A1AA]">
                Set up your workspace, create a project, install <code className="text-[#F4F4F5]">@erris/sdk</code>, and send your first runtime error event in under two minutes.
              </p>
              <div className="grid gap-3 pt-2 sm:grid-cols-3">
                <div className="rounded-md border border-[#272D38] bg-[#11141B] p-3">
                  <div className="text-xs font-medium text-[#F4F4F5]">1. Workspace & Key</div>
                  <div className="mt-1 text-[11px] text-[#71717A]">
                    Isolated org and scoped ingest key.
                  </div>
                </div>
                <div className="rounded-md border border-[#272D38] bg-[#11141B] p-3">
                  <div className="text-xs font-medium text-[#F4F4F5]">2. Zero-Dep SDK</div>
                  <div className="mt-1 text-[11px] text-[#71717A]">
                    PII-scrubbed batches with jittered retries.
                  </div>
                </div>
                <div className="rounded-md border border-[#272D38] bg-[#11141B] p-3">
                  <div className="text-xs font-medium text-[#F4F4F5]">3. AI & MCP Ready</div>
                  <div className="mt-1 text-[11px] text-[#71717A]">
                    Investigate root causes from your IDE or UI.
                  </div>
                </div>
              </div>
              <div className="flex justify-end pt-2">
                <Button onClick={() => setStep(orgs.length === 0 ? 2 : 3)}>
                  Get Started
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          )}

          {step === 2 && (
            <form onSubmit={handleCreateOrg} className="space-y-4">
              <div>
                <h1 className="text-base font-semibold text-[#F4F4F5]">Create Workspace</h1>
                <p className="mt-0.5 text-xs text-[#A1A1AA]">
                  Workspaces isolate projects, team members, and API keys.
                </p>
              </div>
              <Input
                id="orgName"
                label="Workspace Name"
                required
                placeholder="Acme Engineering"
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
              />
              <div className="flex justify-between pt-2">
                <Button type="button" variant="ghost" onClick={() => setStep(1)}>
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Back
                </Button>
                <Button type="submit" loading={loading}>
                  Continue
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </form>
          )}

          {step === 3 && (
            <form onSubmit={handleCreateProject} className="space-y-4">
              <div>
                <h1 className="text-base font-semibold text-[#F4F4F5]">Create Project & Select Platform</h1>
                <p className="mt-0.5 text-xs text-[#A1A1AA]">
                  Each project receives a dedicated ingest API key.
                </p>
              </div>

              {orgs.length > 1 && (
                <div className="space-y-1.5">
                  <label htmlFor="orgSelect" className="block text-xs font-medium text-[#A1A1AA]">
                    Workspace
                  </label>
                  <select
                    id="orgSelect"
                    value={selectedOrgId}
                    onChange={(e) => setSelectedOrgId(e.target.value)}
                    className="h-8 w-full rounded-md border border-[#272D38] bg-[#0B0D12] px-2.5 text-[13px] text-[#F4F4F5]"
                  >
                    {orgs.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <Input
                id="projectName"
                label="Project Name"
                required
                placeholder="checkout-api"
                value={projectName}
                onChange={(e) => setProjectName(e.target.value)}
              />

              <div className="space-y-1.5">
                <span className="block text-xs font-medium text-[#A1A1AA]">Platform</span>
                <div className="grid gap-2.5 sm:grid-cols-2">
                  {PLATFORMS.map((p) => {
                    const Icon = p.icon;
                    const selected = platform === p.id;
                    return (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => setPlatform(p.id)}
                        className={`flex items-start gap-3 rounded-md border p-3 text-left transition-colors ${
                          selected
                            ? "border-[#8B5CF6] bg-[rgba(139,92,246,0.12)]"
                            : "border-[#272D38] bg-[#11141B] hover:border-[#343C4A]"
                        }`}
                      >
                        <Icon
                          className={`mt-0.5 h-4 w-4 shrink-0 ${
                            selected ? "text-[#A78BFA]" : "text-[#71717A]"
                          }`}
                        />
                        <div>
                          <div className="text-xs font-medium text-[#F4F4F5]">{p.name}</div>
                          <div className="text-[11px] text-[#71717A]">{p.desc}</div>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="flex justify-between pt-2">
                <Button type="button" variant="ghost" onClick={() => setStep(1)}>
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Back
                </Button>
                <Button type="submit" loading={loading}>
                  Create Project
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </form>
          )}

          {step === 4 && createdKey && createdProjectId && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h1 className="text-base font-semibold text-[#F4F4F5]">Configure `@erris/sdk`</h1>
                  <p className="mt-0.5 text-xs text-[#A1A1AA]">
                    Install the SDK and send a test event to verify ingestion.
                  </p>
                </div>
                <Badge tone="success">Project Ready</Badge>
              </div>

              <div className="rounded-md border border-[#272D38] bg-[#0B0D12] p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-medium text-[#A1A1AA]">
                    Ingest API Key (shown once — store in <code className="text-[#F4F4F5]">ERRIS_API_KEY</code>)
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setRevealKey((v) => !v)}
                      className="inline-flex items-center gap-1 rounded border border-[#272D38] bg-[#202631] px-2 py-1 text-[11px] text-[#A1A1AA] hover:text-[#F4F4F5]"
                    >
                      {revealKey ? <EyeOff className="h-3 w-3" /> : <Eye className="h-3 w-3" />}
                      {revealKey ? "Mask" : "Reveal"}
                    </button>
                    <CopyButton value={createdKey} />
                  </div>
                </div>
                <div className="mt-2 truncate font-mono text-xs text-[#22C55E]">
                  {revealKey ? createdKey : maskedKey}
                </div>
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-[#A1A1AA]">1. Install package</span>
                  <CopyButton
                    value={
                      sdkTab === "python" || sdkTab === "fastapi"
                        ? "pip install erris-sdk"
                        : "npm install @erris/sdk"
                    }
                  />
                </div>
                <pre className="rounded-md border border-[#272D38] bg-[#0B0D12] px-3 py-2 text-xs text-[#F4F4F5]">
                  {sdkTab === "python" || sdkTab === "fastapi"
                    ? "pip install erris-sdk"
                    : "npm install @erris/sdk"}
                </pre>
              </div>

              <div className="space-y-2">
                <Tabs
                  activeId={sdkTab}
                  onChange={setSdkTab}
                  items={[
                    { id: "nextjs-app", label: "Next.js App Router" },
                    { id: "nextjs-pages", label: "Next.js Pages Router" },
                    { id: "node", label: "Node.js" },
                    { id: "python", label: "Python" },
                    { id: "fastapi", label: "FastAPI" },
                    { id: "browser", label: "Browser" },
                  ]}
                />
                <div className="relative">
                  <div className="absolute right-2 top-2">
                    <CopyButton value={snippetByTab[sdkTab] ?? ""} />
                  </div>
                  <pre className="overflow-x-auto rounded-md border border-[#272D38] bg-[#0B0D12] p-3 text-xs leading-relaxed text-[#F4F4F5]">
                    {snippetByTab[sdkTab]}
                  </pre>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
                <Button
                  type="button"
                  variant="secondary"
                  onClick={handleSendTestEvent}
                  loading={sendingTest}
                >
                  <Send className="h-3.5 w-3.5" />
                  Send Test Event
                </Button>
                <Button
                  type="button"
                  onClick={() => router.push(`/projects/${createdProjectId}`)}
                >
                  Skip to Dashboard
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          )}

          {step === 5 && createdProjectId && (
            <div className="space-y-4">
              <div className="flex items-center gap-2.5 text-[#22C55E]">
                <CheckCircle2 className="h-5 w-5" />
                <h1 className="text-base font-semibold text-[#F4F4F5]">Integration Verified</h1>
              </div>
              <p className="text-xs text-[#A1A1AA]">
                {testResult ?? "Your test event was accepted by the ingestion pipeline."} The async worker will group it into an issue momentarily.
              </p>
              <div className="flex justify-end pt-2">
                <Button onClick={() => router.push(`/projects/${createdProjectId}`)}>
                  Open Project Dashboard
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
