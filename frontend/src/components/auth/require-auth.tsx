"use client";
import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { LogoMark } from "@/components/brand/logo";
import { homeFor, useAuth } from "@/components/auth/auth-provider";
import type { Me } from "@/lib/api";

/** Client-side guard. The server enforces every permission independently; this only routes the UI. */
export function RequireAuth({ roles, requireBusiness = false, children }: {
  roles: Me["role"][]; requireBusiness?: boolean; children: React.ReactNode;
}) {
  const { user, status } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const allowed = !!user && roles.includes(user.role) &&
    (!requireBusiness || user.businesses.some((b) => b.onboarding_completed));

  useEffect(() => {
    if (status === "anonymous") router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    else if (status === "authenticated" && user && !allowed) router.replace(homeFor(user));
  }, [status, user, allowed, router, pathname]);

  if (!allowed) {
    return (
      <div className="grid min-h-dvh place-items-center" aria-busy="true">
        <LogoMark className="size-12 animate-pulse" />
      </div>
    );
  }
  return <>{children}</>;
}
