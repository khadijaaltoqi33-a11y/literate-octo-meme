"use client";
import { Bell, ShieldCheck } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { DropdownMenu, DropdownMenuContent, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

type Activity = { action: string; occurred_at: string };

export function NotificationCenter() {
  const { m, locale } = useI18n();
  const { data, isLoading } = useQuery({ queryKey: ["activity"], queryFn: () => api<Activity[]>("/auth/me/activity") });
  const fmt = new Intl.DateTimeFormat(locale === "ar" ? "ar-OM" : "en-GB", { dateStyle: "medium", timeStyle: "short", numberingSystem: "latn" });
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" className="size-10" aria-label={m.topbar.notifications} data-testid="notifications">
          <Bell />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-80">
        <DropdownMenuLabel className="font-display text-sm font-semibold text-foreground">{m.topbar.notifications}</DropdownMenuLabel>
        <div className="mx-1 mb-1 rounded-xl border border-dashed border-border p-3 text-center">
          <p className="text-sm">{m.topbar.noNotifications}</p>
          <Badge variant="outline" className="mt-1.5">{m.topbar.smartAlertsLater}</Badge>
        </div>
        <DropdownMenuSeparator />
        <DropdownMenuLabel>{m.topbar.accountActivity}</DropdownMenuLabel>
        <ul className="max-h-64 overflow-y-auto px-1 pb-1">
          {isLoading && <li className="px-2 py-2 text-sm text-muted">{m.common.loading}</li>}
          {data?.map((a, i) => (
            <li key={i} className="flex items-start gap-2.5 rounded-lg px-2 py-2">
              <ShieldCheck className={`mt-0.5 size-4 shrink-0 ${a.action.startsWith("security") || a.action.endsWith("failed") ? "text-danger" : "text-primary"}`} aria-hidden />
              <div className="min-w-0">
                <p className="text-sm">{m.topbar.activity[a.action] ?? a.action}</p>
                <p className="text-xs text-muted tabular">{fmt.format(new Date(a.occurred_at))}</p>
              </div>
            </li>
          ))}
        </ul>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
