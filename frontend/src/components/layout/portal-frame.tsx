"use client";
import { useQuery } from "@tanstack/react-query";
import { BadgeCheck, type LucideIcon } from "lucide-react";
import { RequireAuth } from "@/components/auth/require-auth";
import { Topbar } from "@/components/layout/topbar";
import { api, type Me } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export type PortalKey = "financier" | "economy" | "admin";
const ROLES: Record<PortalKey, Me["role"][]> = { financier: ["financier"], economy: ["econ_analyst"], admin: ["admin", "support"] };
const ACCENT: Record<PortalKey, string> = { financier: "bg-[#1d4f6b]", economy: "bg-[#5b4a1f]", admin: "bg-[#2b2f36]" };

function Verified({ portal }: { portal: PortalKey }) {
  const { m } = useI18n();
  // Server-side RBAC check: 403 unless the session's role may use this portal.
  const q = useQuery({ queryKey: ["portal", portal], queryFn: () => api<{ allowed: boolean }>(`/portals/${portal}/access`) });
  if (!q.data?.allowed) return null;
  return (
    <span data-testid="portal-verified" className="inline-flex items-center gap-1 rounded-full bg-success-bg px-2.5 py-0.5 text-xs text-success">
      <BadgeCheck className="size-3.5" />{m.portals.verified}
    </span>
  );
}

/** Shared chrome for the institutional portals (financier, economy, admin). */
export function PortalFrame({ portal, icon: Icon, title, subtitle, actions, children }: {
  portal: PortalKey; icon: LucideIcon; title: string; subtitle?: string; actions?: React.ReactNode; children: React.ReactNode;
}) {
  return (
    <RequireAuth roles={ROLES[portal]}>
      <div className="min-h-dvh">
        <div className={cn("h-1.5", ACCENT[portal])} />
        <Topbar />
        <main className="mx-auto max-w-7xl space-y-6 px-4 py-8 md:px-8">
          <header className="flex flex-wrap items-start gap-4">
            <span className={cn("grid size-12 shrink-0 place-items-center rounded-2xl text-white", ACCENT[portal])}><Icon className="size-6" /></span>
            <div className="min-w-0 flex-1">
              <h1 className="text-2xl font-bold text-brand">{title}</h1>
              {subtitle && <p className="mt-1 max-w-3xl text-sm text-muted">{subtitle}</p>}
              <div className="mt-2"><Verified portal={portal} /></div>
            </div>
            {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
          </header>
          {children}
        </main>
      </div>
    </RequireAuth>
  );
}
