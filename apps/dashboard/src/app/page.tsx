"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { api } from "@/lib/api";

export default function HomePage() {
  const router = useRouter();

  useEffect(() => {
    api
      .me()
      .then(async (res) => {
        if (res.organizations.length === 0) {
          router.replace("/onboarding");
          return;
        }
        const projects = await api.listProjects(res.organizations[0].id);
        if (projects.length === 0) {
          router.replace("/onboarding");
        } else {
          router.replace(`/projects/${projects[0].id}`);
        }
      })
      .catch(() => {
        router.replace("/login");
      });
  }, [router]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#FFFFFF] text-xs text-[#737373]">
      Loading Erris workspace...
    </div>
  );
}
