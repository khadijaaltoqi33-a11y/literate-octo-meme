"use client";
import Link from "next/link";
import { useState } from "react";
import { usePathname } from "next/navigation";
import { LayoutGrid, Mic } from "lucide-react";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { NAV, MOBILE_NAV, navByKey } from "@/lib/nav";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { isActive, NavLink } from "@/components/layout/sidebar";

export function BottomNav() {
  const { m } = useI18n();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const items = MOBILE_NAV.map((k) => navByKey(k)!);
  return (
    <>
      <nav aria-label={m.common.menu}
        className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-card/95 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden">
        <ul className="mx-auto grid h-16 max-w-md grid-cols-5 items-center">
          {items.slice(0, 2).map((it) => <Tab key={it.key} href={it.href} label={m.nav[it.key === "dashboard" ? "home" : it.key]} icon={it.icon} active={isActive(pathname, it.href)} />)}
          <li className="flex justify-center">
            <Link href="/app/assistant" aria-label={m.nav.assistant}
              className="-mt-7 grid size-14 place-items-center rounded-full border-4 border-background bg-primary text-primary-fg shadow-lg">
              <Mic className="size-6" />
            </Link>
          </li>
          {items.slice(3, 4).map((it) => <Tab key={it.key} href={it.href} label={m.nav[it.key]} icon={it.icon} active={isActive(pathname, it.href)} />)}
          <li>
            <button onClick={() => setOpen(true)} className="flex h-16 w-full flex-col items-center justify-center gap-0.5 text-[0.7rem] text-muted" data-testid="more-menu">
              <LayoutGrid className="size-5" aria-hidden />{m.common.more}
            </button>
          </li>
        </ul>
      </nav>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent side="bottom" className="bg-sidebar border-0" closeLabel={m.common.close}>
          <DialogTitle className="mb-3 text-white">{m.common.menu}</DialogTitle>
          <div className="grid gap-0.5">{NAV.map((n) => <NavLink key={n.key} item={n} onNavigate={() => setOpen(false)} />)}</div>
        </DialogContent>
      </Dialog>
    </>
  );
}

function Tab({ href, label, icon: Icon, active }: { href: string; label: string; icon: React.ElementType; active: boolean }) {
  return (
    <li>
      <Link href={href} aria-current={active ? "page" : undefined}
        className={cn("flex h-16 flex-col items-center justify-center gap-0.5 text-[0.7rem]", active ? "font-semibold text-primary" : "text-muted")}>
        <Icon className="size-5" aria-hidden />{label}
      </Link>
    </li>
  );
}
