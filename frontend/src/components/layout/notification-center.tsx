"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertOctagon, AlertTriangle, Bell, FileBarChart2, Info, ShieldCheck, Sparkles } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { api } from "@/lib/api";
import { useBiz } from "@/lib/finance";
import { useI18n } from "@/lib/i18n";
import { bidiText, safeLink, useNotifications, type Notif } from "@/lib/intel";
import { cn } from "@/lib/utils";
import { useIntelT } from "@/messages/intel";

type Activity = { action: string; occurred_at: string };

const ICON = (n: Notif) =>
  n.type === "summary" ? Sparkles : n.type === "report" ? FileBarChart2 : n.severity === "critical" ? AlertOctagon
    : n.severity === "info" ? Info : AlertTriangle;
const TONE = { critical: "text-danger", serious: "text-warning", warning: "text-warning", info: "text-primary" } as const;

export function NotificationCenter() {
  const { m, locale } = useI18n();
  const { t, fmt } = useIntelT();
  const { base } = useBiz();
  const qc = useQueryClient();
  const router = useRouter();
  const [menuOpen, setMenuOpen] = React.useState(false);
  const activity = useQuery({ queryKey: ["activity"], queryFn: () => api<Activity[]>("/auth/me/activity") });
  const notif = useNotifications();
  const unread = notif.data?.unread ?? 0;
  const df = new Intl.DateTimeFormat(locale === "ar" ? "ar-OM" : "en-GB", { dateStyle: "medium", timeStyle: "short", numberingSystem: "latn" });

  async function open(n: Notif) {
    setMenuOpen(false); // close the menu before navigating (an open modal menu blocks the page underneath)
    if (!n.read) {
      await api(`${base}/intel/notifications/${n.id}/read`, { method: "POST", body: {} }).catch(() => undefined);
      void qc.invalidateQueries({ queryKey: ["intel", "notifications"] });
    }
    router.push(safeLink(n.link));
  }
  async function readAll() {
    await api(`${base}/intel/notifications/read-all`, { method: "POST", body: {} }).catch(() => undefined);
    void qc.invalidateQueries({ queryKey: ["intel", "notifications"] });
  }

  return (
    <DropdownMenu open={menuOpen} onOpenChange={setMenuOpen}>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" className="relative size-10" data-testid="notifications"
          aria-label={unread ? `${m.topbar.notifications} — ${fmt(t.notif.unread, { n: unread })}` : m.topbar.notifications}>
          <Bell />
          {unread > 0 && (
            <span data-testid="notif-badge" className="absolute -end-0.5 -top-0.5 grid min-w-5 place-items-center rounded-full bg-danger px-1 text-[10px] font-bold leading-5 text-white tabular">
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-[22rem] max-w-[calc(100vw-1rem)]">
        <div className="flex items-center justify-between gap-2 px-2 py-1.5">
          <DropdownMenuLabel className="p-0 font-display text-sm font-semibold text-foreground">{t.notif.title}</DropdownMenuLabel>
          {unread > 0 && <button type="button" onClick={readAll} className="text-xs text-primary hover:underline" data-testid="notif-read-all">{t.notif.markAll}</button>}
        </div>
        <ul className="max-h-80 overflow-y-auto px-1 pb-1" data-testid="notif-list">
          {notif.data?.items.length === 0 && <li className="rounded-xl border border-dashed border-border p-3 text-center text-sm text-muted">{t.notif.empty}</li>}
          {notif.data?.items.map((n) => {
            const Icon = ICON(n);
            return (
              <li key={n.id}>
                <button type="button" onClick={() => open(n)} data-testid="notif-item"
                  className={cn("flex w-full items-start gap-2.5 rounded-lg px-2 py-2 text-start hover:bg-muted-bg", !n.read && "bg-mint/50")}>
                  <Icon className={cn("mt-0.5 size-4 shrink-0", TONE[n.severity])} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <p className={cn("text-sm", !n.read && "font-semibold")}>{bidiText(n.title[locale] ?? n.title.ar)}</p>
                    <p className="text-xs text-muted"><bdi className="tabular">{df.format(new Date(n.created_at))}</bdi></p>
                  </div>
                  {!n.read && <span className="mt-1.5 size-2 shrink-0 rounded-full bg-primary" aria-hidden />}
                </button>
              </li>
            );
          })}
        </ul>
        <div className="px-2 pb-1"><Link href="/app/insights" onClick={() => setMenuOpen(false)} className="text-xs text-primary hover:underline">{t.notif.viewAll}</Link></div>
        <DropdownMenuSeparator />
        <DropdownMenuLabel>{m.topbar.accountActivity}</DropdownMenuLabel>
        <ul className="max-h-48 overflow-y-auto px-1 pb-1">
          {activity.isLoading && <li className="px-2 py-2 text-sm text-muted">{m.common.loading}</li>}
          {activity.data?.slice(0, 5).map((a, i) => (
            <li key={i} className="flex items-start gap-2.5 rounded-lg px-2 py-2">
              <ShieldCheck className={`mt-0.5 size-4 shrink-0 ${a.action.startsWith("security") || a.action.endsWith("failed") ? "text-danger" : "text-primary"}`} aria-hidden />
              <div className="min-w-0">
                <p className="text-sm">{m.topbar.activity[a.action] ?? a.action}</p>
                <p className="text-xs text-muted"><bdi className="tabular">{df.format(new Date(a.occurred_at))}</bdi></p>
              </div>
            </li>
          ))}
        </ul>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
