"use client";
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { Field } from "@/components/ui/field";
import { Alert } from "@/components/ui/alert";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, useErrorText } from "@/components/finance/ui";
import { api } from "@/lib/api";
import { useBiz, type Party } from "@/lib/finance";
import { useF } from "@/messages/finance";

export function PartyDialog({ open, onOpenChange, party }: { open: boolean; onOpenChange: (o: boolean) => void; party?: Party }) {
  const { f } = useF();
  const { base } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const [v, setV] = React.useState({ name: "", kind: "customer", phone: "", notes: "" });
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [wasOpen, setWasOpen] = React.useState(false);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (open) { setV({ name: party?.name ?? "", kind: party?.kind ?? "customer", phone: party?.phone ?? "", notes: party?.notes ?? "" }); setError(null); }
  }
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    try {
      const body = { ...v, phone: v.phone || null };
      if (party) await api(`${base}/parties/${party.id}`, { method: "PUT", body });
      else await api(`${base}/parties`, { method: "POST", body });
      qc.invalidateQueries({ queryKey: ["parties"] }); qc.invalidateQueries({ queryKey: ["party"] });
      onOpenChange(false);
    } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent closeLabel={f.common.close}>
        <DialogHeader><DialogTitle>{party ? f.common.edit : f.party.add}</DialogTitle></DialogHeader>
        <form onSubmit={submit} className="mt-4 space-y-3">
          <Field id="pt-name" label={f.party.name}><Input id="pt-name" value={v.name} maxLength={120} required onChange={(e) => setV({ ...v, name: e.target.value })} data-testid="pt-name" /></Field>
          <Field id="pt-kind" label={f.party.kind}>
            <Select id="pt-kind" value={v.kind} onChange={(e) => setV({ ...v, kind: e.target.value })}>
              {Object.entries(f.party.kinds).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </Select>
          </Field>
          <Field id="pt-phone" label={`${f.party.phone} (${f.common.optional})`}><Input id="pt-phone" dir="ltr" inputMode="tel" value={v.phone} onChange={(e) => setV({ ...v, phone: e.target.value })} /></Field>
          <Field id="pt-notes" label={`${f.party.notes} (${f.common.optional})`}><Textarea id="pt-notes" value={v.notes} maxLength={1000} onChange={(e) => setV({ ...v, notes: e.target.value })} className="min-h-16" /></Field>
          {error && <Alert variant="danger">{error}</Alert>}
          <DialogFooter>
            <Button type="button" variant="secondary" onClick={() => onOpenChange(false)}>{f.common.cancel}</Button>
            <Button type="submit" loading={busy} disabled={!v.name.trim()} data-testid="pt-save">{f.common.save}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
