"use client";
import * as React from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { RotateCcw, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api, ApiError } from "@/lib/api";
import { useBiz } from "@/lib/finance";
import { setTour } from "@/lib/demo";
import { useDemoText } from "@/messages/demo";

/** Confirmed reset of the CURRENT demo business (server also requires {confirm: "RESET"} and a demo business). */
export function DemoResetDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { d, fmt, locale } = useDemoText();
  const { base, business, isDemo } = useBiz();
  const qc = useQueryClient();
  const router = useRouter();
  const [ack, setAck] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const close = () => { setAck(false); onOpenChange(false); };

  async function run() {
    if (!base) return;
    setBusy(true);
    try {
      const r = await api<{ transactions: number; recommendations?: number }>(`${base}/demo/reset`,
        { method: "POST", body: { confirm: "RESET" } });
      await qc.invalidateQueries();
      setTour((t) => (t ? { ...t, step: 0, done: [] } : t));
      toast.success(fmt(d.reset.done, { n: r.transactions, r: r.recommendations ?? 0 }));
      close();
      router.push("/app");
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message_for(locale) : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => { if (busy) return; if (o) onOpenChange(true); else close(); }}>
      <DialogContent closeLabel={d.reset.cancel} data-testid="demo-reset-dialog">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><RotateCcw className="size-5 text-danger" />{d.reset.title}</DialogTitle>
          {business && <DialogDescription>{fmt(d.reset.for, { b: business.name })}</DialogDescription>}
        </DialogHeader>
        {!base || !isDemo ? <p className="text-sm text-muted">{d.reset.ownerOnly}</p> : (
          <div className="space-y-3 text-sm">
            <p>{d.reset.body}</p>
            <ul className="list-disc space-y-1 ps-5 text-muted">{d.reset.items.map((i) => <li key={i}>{i}</li>)}</ul>
            <p className="flex items-start gap-2 rounded-xl bg-mint/60 px-3 py-2 text-brand"><ShieldCheck className="mt-0.5 size-4 shrink-0" />{d.reset.keep}</p>
            <label className="flex cursor-pointer items-start gap-2 rounded-xl border border-border p-3">
              <input type="checkbox" className="mt-1 size-4 accent-[var(--color-danger)]" checked={ack} onChange={(e) => setAck(e.target.checked)}
                data-testid="demo-reset-ack" disabled={busy} />
              <span>{d.reset.ack}</span>
            </label>
            {busy && <p className="text-xs text-muted" role="status">{d.reset.working}</p>}
          </div>
        )}
        <DialogFooter>
          <Button variant="secondary" onClick={close} disabled={busy}>{d.reset.cancel}</Button>
          <Button variant="danger" onClick={run} disabled={!ack || !base || !isDemo} loading={busy} data-testid="demo-reset-confirm">
            <RotateCcw />{d.reset.confirm}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
