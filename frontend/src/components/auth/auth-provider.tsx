"use client";
import { createContext, useCallback, useContext } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, type Me } from "@/lib/api";

type AuthState = {
  user: Me | null; status: "loading" | "authenticated" | "anonymous";
  reload: () => Promise<Me | null>; setUser: (u: Me | null) => void; logout: () => Promise<void>;
};
const AuthContext = createContext<AuthState | null>(null);
const ME_KEY = ["auth", "me"];

async function fetchMe(): Promise<Me | null> {
  try {
    return await api<Me>("/auth/me");
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null;
    throw e;
  }
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const qc = useQueryClient();
  const router = useRouter();
  const q = useQuery({ queryKey: ME_KEY, queryFn: fetchMe, staleTime: 60_000, retry: false });
  const user = q.data ?? null;
  const status: AuthState["status"] = q.isPending ? "loading" : user ? "authenticated" : "anonymous";

  const reload = useCallback(async () => (await q.refetch()).data ?? null, [q]);
  const setUser = useCallback((u: Me | null) => qc.setQueryData(ME_KEY, u), [qc]);
  const logout = useCallback(async () => {
    try { await api<void>("/auth/logout", { method: "POST" }); } finally {
      qc.clear();
      qc.setQueryData(ME_KEY, null);
      router.replace("/login");
    }
  }, [qc, router]);

  return <AuthContext.Provider value={{ user, status, reload, setUser, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

export const ROLE_HOME: Record<Me["role"], string> = {
  owner: "/app", financier: "/financier", econ_analyst: "/economy", admin: "/admin", support: "/admin",
};

/** Where a signed-in user belongs: owners without a business go to onboarding first. */
export function homeFor(u: Me): string {
  if (u.role === "owner" && !u.businesses.some((b) => b.onboarding_completed)) return "/onboarding";
  return ROLE_HOME[u.role];
}
