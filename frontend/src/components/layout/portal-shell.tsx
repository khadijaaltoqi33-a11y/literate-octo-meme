"use client";
import { useQuery } from "@tanstack/react-query";
import { Building2, Construction, Landmark, ShieldCheck } from "lucide-react";
import { Logo } from "@/components/brand/logo";
import { Card, CardContent } from "@/components/ui/card";
import { StatusBadge } from "@/components/dashboard/status";
import { Alert } from "@/components/ui/alert";
import { RequireAuth } from "@/components/auth/require-auth";
import { Topbar } from "@/components/layout/topbar";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { Me } from "@/lib/api";

const CONFIG = {
  financier: { role: "financier" as Me["role"], icon: Landmark, accent: "bg-[#1d4f6b]" },
  economy: { role: "econ_analyst" as Me["role"], icon: Building2, accent: "bg-[#5b4a1f]" },
  admin: { role: "admin" as Me["role"], icon: ShieldCheck, accent: "bg-[#2b2f36]" },
};

function PortalBody({ portal }: { portal: keyof typeof CONFIG }) {
  const { m } = useI18n();
  const { icon: Icon, accent } = CONFIG[portal];
  // Server-side RBAC check: this endpoint returns 403 unless the session's role matches.
  const access = useQuery({ queryKey: ["portal", portal], queryFn: () => api<{ allowed: boolean }>(`/portals/${portal}/access`) });
  return (
    <div className="min-h-dvh">
      <div className={`h-1.5 ${accent}`} />
      <Topbar />
      <main className="mx-auto max-w-4xl px-4 py-10 md:px-8">
        <div className="mb-8 flex items-center gap-4">
          <span className={`grid size-14 place-items-center rounded-2xl text-white ${accent}`}><Icon className="size-7" /></span>
          <div>
            <h1 className="text-2xl font-bold text-brand">{m.portals[portal]}</h1>
            <div className="mt-1"><StatusBadge phase={5} /></div>
          </div>
        </div>
        {access.data?.allowed && (
          <Alert variant="success" className="mb-4" data-testid="portal-verified">{m.portals.verified}</Alert>
        )}
        <Card className="border-dashed">
          <CardContent className="flex items-start gap-3 p-6">
            <Construction className="mt-0.5 size-5 text-warning" />
            <div>
              <p className="font-display font-semibold">{m.modules.placeholderTitle}</p>
              <p className="mt-1 text-sm text-muted">{m.portals.phase5} {m.modules.placeholderBody}</p>
            </div>
          </CardContent>
        </Card>
        <div className="mt-10 flex justify-center opacity-60"><Logo /></div>
      </main>
    </div>
  );
}

export function PortalShell({ portal }: { portal: keyof typeof CONFIG }) {
  return <RequireAuth roles={[CONFIG[portal].role]}><PortalBody portal={portal} /></RequireAuth>;
}
