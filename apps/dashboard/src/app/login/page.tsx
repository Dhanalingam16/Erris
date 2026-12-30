"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, API_BASE, ApiError, setStoredToken } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/FormControls";
import { ErrorState } from "@/components/ui/Feedback";
import { Card } from "@/components/ui/Surface";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.login({ email, password });
      setStoredToken(res.access_token);
      router.push("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to sign in");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#FAFAFA] px-4">
      <Card className="w-full max-w-[380px] p-6 shadow-xs">
        <div className="flex items-center gap-2.5">
          <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-[#635BFF] text-xs font-bold text-white">
            E
          </span>
          <div>
            <h1 className="text-[15px] font-semibold text-[#171717]">Sign in to Erris</h1>
            <p className="text-xs text-[#737373]">Application error intelligence</p>
          </div>
        </div>

        <div className="mt-5 grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => window.location.assign(`${API_BASE}/api/v1/auth/oauth/google/start`)}
            className="inline-flex h-8 items-center justify-center rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-3 text-xs font-medium text-[#171717] transition-colors duration-150 hover:bg-[#F7F7F8]"
          >
            Google
          </button>
          <button
            type="button"
            onClick={() => window.location.assign(`${API_BASE}/api/v1/auth/oauth/github/start`)}
            className="inline-flex h-8 items-center justify-center rounded-md border border-[#EAEAEA] bg-[#FFFFFF] px-3 text-xs font-medium text-[#171717] transition-colors duration-150 hover:bg-[#F7F7F8]"
          >
            GitHub
          </button>
        </div>

        <div className="my-4 flex items-center gap-2">
          <div className="h-px flex-1 bg-[#EAEAEA]" />
          <span className="text-[10px] font-medium uppercase tracking-wider text-[#A3A3A3]">or</span>
          <div className="h-px flex-1 bg-[#EAEAEA]" />
        </div>

        {error && (
          <div className="mb-4">
            <ErrorState message={error} />
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <Input
            id="email"
            label="Email"
            type="email"
            required
            placeholder="you@company.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <Input
            id="password"
            label="Password"
            type="password"
            required
            placeholder="••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <Button type="submit" loading={loading} className="w-full">
            {loading ? "Signing in..." : "Sign in"}
          </Button>
        </form>

        <p className="mt-4 text-center text-xs text-[#737373]">
          Don&apos;t have an account?{" "}
          <Link href="/signup" className="font-medium text-[#635BFF] hover:text-[#5146E5]">
            Create one
          </Link>
        </p>
      </Card>
    </div>
  );
}
