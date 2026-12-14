"use client";
/* eslint-disable @typescript-eslint/no-explicit-any -- admin tables render server-shaped JSON */
import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Eye, Loader2, ShieldCheck } from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Select, useErrorText } from "@/components/finance/ui";
import { PortalFrame } from "@/components/layout/portal-frame";
import { api } from "@/lib/api";
import { baisaToOmr } from "@/lib/finance";
import type { Bi } from "@/lib/portals";
import { cn } from "@/lib/utils";
import { useP5 } from "@/messages/p5";

const TABS = ["overview", "users", "businesses", "orgs", "subs", "ai", "feedback", "audit", "security", "flags", "settings", "perms"] as const;
type Tab = (typeof TABS)[number];
type AdminMe = { role: string; permissions: string[]; can_manage: boolean };

const AdminCtx = React.createContext<AdminMe | null>(null);
const useAdmin = () => React.useContext(AdminCtx)!;

function useA<T>(path: string) {
  return useQuery({ queryKey: ["admin", path], queryFn: () => api<T>(`/admin/${path}`) });
}
function useAct<B>(method: string, path: (x: any) => string, done?: () => void) {
  const qc = useQueryClient();
  const errText = useErrorText();
  const { t } = useP5();
  return useMutation({
    mutationFn: ({ x, body }: { x?: any; body?: B }) => api(`/admin/${path(x)}`, { method, body }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success(t.adm.changed); done?.(); },
    onError: (e) => toast.error(errText(e)),
  });
}

export default function AdminPage() {
  const { t } = useP5();
  return (
    <PortalFrame portal="admin" icon={ShieldCheck} title={t.adm.title} subtitle={t.adm.audited}>
      <Admin />
    </PortalFrame>
  );
}

function Admin() {
  const { t } = useP5();
  const errText = useErrorText();
  const me = useA<AdminMe>("me");
  const [tab, setTab] = React.useState<Tab>("overview");
  if (me.isError) return <Alert variant="danger">{errText(me.error)}</Alert>;
  if (!me.data) return <Skeleton className="h-96" />;
  return (
    <AdminCtx.Provider value={me.data}>
      {!me.data.can_manage && <Alert variant="info" data-testid="admin-readonly"><Eye className="me-1 inline size-4" />{t.adm.readOnly}</Alert>}
      <div className="grid gap-6 lg:grid-cols-[13rem_1fr]">
        <nav className="flex gap-1 overflow-x-auto lg:flex-col" role="tablist" aria-orientation="vertical">
          {TABS.map((k) => (
            <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} data-testid={`adm-tab-${k}`}
              className={cn("min-h-10 whitespace-nowrap rounded-xl px-3 text-start text-sm transition-colors", tab === k ? "bg-[#2b2f36] font-semibold text-white" : "text-muted hover:bg-muted-bg")}>
              {t.adm.tabs[k]}
            </button>
          ))}
        </nav>
        <section className="min-w-0 space-y-4" data-testid={`adm-panel-${tab}`}>
          {tab === "overview" && <Overview />}
          {tab === "users" && <Users />}
          {tab === "businesses" && <Businesses />}
          {tab === "orgs" && <Orgs />}
          {tab === "subs" && <Subs />}
          {tab === "ai" && <Ai />}
          {tab === "feedback" && <Feedback />}
          {tab === "audit" && <Audit />}
          {tab === "security" && <Security />}
          {tab === "flags" && <Flags />}
          {tab === "settings" && <Settings />}
          {tab === "perms" && <Perms />}
        </section>
      </div>
    </AdminCtx.Provider>
  );
}

function Loading<T>({ q, children }: { q: { data?: T; isError: boolean; error: unknown }; children: (d: T) => React.ReactNode }) {
  const errText = useErrorText();
  if (q.isError) return <Alert variant="danger">{errText(q.error)}</Alert>;
  if (!q.data) return <Skeleton className="h-64" />;
  return <>{children(q.data)}</>;
}
const sum = (o: Record<string, number> = {}) => Object.values(o).reduce((a, b) => a + b, 0);

function Tile({ label, value }: { label: string; value: React.ReactNode }) {
  return <div className="rounded-2xl border border-border bg-card p-4"><p className="text-xs text-muted">{label}</p><p className="mt-1 font-display text-2xl font-semibold tabular">{value}</p></div>;
}

function Overview() {
  const { t, m } = useP5();
  return (
    <Loading q={useA<any>("overview")}>{(d) => (
      <>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4" data-testid="adm-stats">
          <Tile label={t.adm.stats.users} value={sum(d.stats.users_by_role)} />
          <Tile label={t.adm.stats.businesses} value={d.stats.businesses_total} />
          <Tile label={t.adm.stats.txns30} value={d.stats.transactions_30d} />
          <Tile label={t.adm.stats.logins7} value={d.stats.logins_7d} />
          <Tile label={t.adm.stats.passports} value={d.stats.passports} />
          <Tile label={t.adm.stats.grantsActive} value={d.stats.grants_active} />
          <Tile label={t.adm.stats.infoOpen} value={d.stats.info_requests_open} />
          <Tile label={t.adm.stats.recs} value={d.stats.recommendations_active} />
        </div>
        <div className="grid gap-4 md:grid-cols-3">
          <KV title={t.adm.users.role} rows={Object.entries(d.stats.users_by_role).map(([k, v]) => [m.topbar.role[k] ?? k, v])} />
          <KV title={t.adm.subs.plan} rows={Object.entries(d.stats.subscriptions).map(([k, v]) => [k, v])} />
          <KV title={t.adm.biz.wilayat} rows={Object.entries(d.stats.businesses_by_wilayat).map(([k, v]) => [m.wilayats[k] ?? k, v])} />
        </div>
        <HealthCard h={d.health} />
      </>
    )}</Loading>
  );
}

function KV({ title, rows }: { title: string; rows: [string, any][] }) {
  return (
    <Card><CardHeader className="pb-2"><CardTitle className="text-sm">{title}</CardTitle></CardHeader>
      <CardContent><ul className="space-y-1 text-sm">{rows.map(([k, v]) => <li key={k} className="flex justify-between gap-2"><span className="text-muted">{k}</span><span className="tabular">{String(v)}</span></li>)}</ul></CardContent></Card>
  );
}

function HealthCard({ h }: { h: any }) {
  const { t, date } = useP5();
  return (
    <Card data-testid="adm-health">
      <CardHeader className="pb-2"><CardTitle className="text-base">{t.adm.tabs.health}</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap gap-2 text-sm">
          <Badge variant={h.database === "ok" ? "success" : "danger"}>{t.adm.health.db}: {h.database}</Badge>
          <Badge variant="neutral">{t.adm.health.latency}: {h.db_latency_ms} ms</Badge>
          <Badge variant="neutral">{t.adm.health.migration}: {h.migration}</Badge>
          <Badge variant="neutral">{t.adm.health.size}: {h.db_size_mb} MB</Badge>
          <Badge variant="neutral">{t.adm.health.env}: {h.app_env}</Badge>
          <Badge variant={h.scheduler_enabled ? "success" : "neutral"}>{t.adm.health.scheduler}: {String(h.scheduler_enabled)}</Badge>
          <Badge variant={h.cookie_secure ? "success" : "warning"}>{t.adm.health.cookie}: {String(h.cookie_secure)}</Badge>
        </div>
        {h.jobs?.length > 0 && (
          <Table><THead><TR><TH>{t.adm.health.jobs}</TH><TH>run</TH><TH>{t.common.status}</TH><TH>{t.adm.audit.when}</TH></TR></THead>
            <TBody>{h.jobs.map((j: any) => <TR key={j.job + j.run_key}><TD>{j.job}</TD><TD className="font-mono text-xs">{j.run_key}</TD><TD><Badge variant={j.status === "ok" ? "success" : "warning"}>{j.status}</Badge></TD><TD>{date(j.finished_at ?? j.started_at, true)}</TD></TR>)}</TBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function Users() {
  const { t, date, m, L } = useP5();
  const { can_manage } = useAdmin();
  const [q, setQ] = React.useState("");
  const [term, setTerm] = React.useState("");
  const users = useA<any>(`users?q=${encodeURIComponent(term)}`);
  const orgs = useA<any>("organizations");
  const patch = useAct<any>("PATCH", (id) => `users/${id}`);
  const [roleFor, setRoleFor] = React.useState<any>(null);
  return (
    <Card>
      <CardHeader>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setTerm(q); }}>
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t.common.search} className="h-9 max-w-xs" />
          <Button size="sm" variant="secondary" type="submit">{t.common.search}</Button>
        </form>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <Loading q={users}>{(d) => (
          <Table data-testid="adm-users">
            <THead><TR><TH>{t.adm.users.name}</TH><TH>{t.adm.users.email}</TH><TH>{t.adm.users.role}</TH><TH>{t.adm.users.org}</TH><TH>{t.adm.users.status}</TH><TH>{t.adm.users.lastLogin}</TH>{can_manage && <TH>{t.common.actions}</TH>}</TR></THead>
            <TBody>{d.items.map((u: any) => (
              <TR key={u.id}>
                <TD className="max-w-48 truncate">{u.full_name}{u.is_demo && <Badge variant="gold" className="ms-1">{t.common.demo}</Badge>}</TD>
                <TD className="font-mono text-xs" dir="ltr">{u.email ?? u.phone}</TD>
                <TD>{m.topbar.role[u.role] ?? u.role}</TD>
                <TD className="text-xs">{u.organization ? L(u.organization.name) : "—"}</TD>
                <TD><Badge variant={u.status === "active" ? "success" : "danger"}>{u.status}</Badge>{u.locked && <Badge variant="warning" className="ms-1">{t.adm.users.locked}</Badge>}</TD>
                <TD className="whitespace-nowrap text-xs">{date(u.last_login_at, true)}</TD>
                {can_manage && (
                  <TD className="whitespace-nowrap">
                    <div className="flex gap-1">
                      <Button size="sm" variant={u.status === "active" ? "ghost" : "secondary"} disabled={patch.isPending}
                        onClick={() => patch.mutate({ x: u.id, body: { status: u.status === "active" ? "suspended" : "active" } })}>
                        {u.status === "active" ? t.adm.users.suspend : t.adm.users.activate}</Button>
                      {u.locked && <Button size="sm" variant="ghost" onClick={() => patch.mutate({ x: u.id, body: { unlock: true } })}>{t.adm.users.unlock}</Button>}
                      <Button size="sm" variant="ghost" onClick={() => setRoleFor({ ...u, newRole: u.role, org: u.organization?.id ?? "" })}>{t.adm.users.changeRole}</Button>
                    </div>
                  </TD>
                )}
              </TR>
            ))}</TBody>
          </Table>
        )}</Loading>
      </CardContent>
      <Dialog open={!!roleFor} onOpenChange={(o) => !o && setRoleFor(null)}>
        <DialogContent closeLabel={t.common.close}>
          <DialogHeader><DialogTitle>{t.adm.users.changeRole} — {roleFor?.full_name}</DialogTitle></DialogHeader>
          {roleFor && (
            <div className="space-y-3">
              <Select value={roleFor.newRole} onChange={(e) => setRoleFor({ ...roleFor, newRole: e.target.value })}>
                {["owner", "financier", "econ_analyst", "support", "admin"].map((r) => <option key={r} value={r}>{m.topbar.role[r] ?? r}</option>)}
              </Select>
              {["financier", "econ_analyst"].includes(roleFor.newRole) && (
                <Select value={roleFor.org} onChange={(e) => setRoleFor({ ...roleFor, org: e.target.value })}>
                  <option value="">—</option>
                  {orgs.data?.items.filter((o: any) => o.type === (roleFor.newRole === "financier" ? "financier" : "economic_dev"))
                    .map((o: any) => <option key={o.id} value={o.id}>{L(o.name)}</option>)}
                </Select>
              )}
            </div>
          )}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRoleFor(null)}>{t.common.cancel}</Button>
            <Button disabled={patch.isPending} onClick={() => patch.mutate({ x: roleFor.id, body: { role: roleFor.newRole, organization_id: roleFor.org || null } }, { onSuccess: () => setRoleFor(null) })}>{t.common.save}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}

function Businesses() {
  const { t, date, m } = useP5();
  const { can_manage } = useAdmin();
  const patch = useAct<any>("PATCH", (id) => `businesses/${id}`);
  return (
    <Card>
      <CardHeader><CardDescription>{t.adm.biz.note}</CardDescription></CardHeader>
      <CardContent className="overflow-x-auto">
        <Loading q={useA<any>("businesses")}>{(d) => (
          <Table data-testid="adm-businesses">
            <THead><TR><TH>{t.adm.biz.name}</TH><TH>{t.adm.biz.category}</TH><TH>{t.adm.biz.wilayat}</TH><TH>{t.adm.biz.members}</TH><TH>{t.adm.biz.txns}</TH><TH>{t.adm.biz.plan}</TH><TH>{t.common.status}</TH><TH>{t.adm.users.lastLogin}</TH>{can_manage && <TH />}</TR></THead>
            <TBody>{d.items.map((b: any) => (
              <TR key={b.id}>
                <TD>{b.name}{b.is_demo && <Badge variant="gold" className="ms-1">{t.common.demo}</Badge>}</TD>
                <TD className="text-xs">{m.categories[b.category] ?? b.category}</TD><TD className="text-xs">{m.wilayats[b.wilayat] ?? b.wilayat}</TD>
                <TD className="tabular">{b.members}</TD><TD className="tabular">{b.transactions}</TD>
                <TD className="text-xs">{b.plan} · {b.plan_state}</TD>
                <TD><Badge variant={b.status === "active" ? "success" : "danger"}>{b.status}</Badge></TD>
                <TD className="whitespace-nowrap text-xs">{date(b.last_activity, true)}</TD>
                {can_manage && <TD><Button size="sm" variant="ghost" disabled={patch.isPending}
                  onClick={() => patch.mutate({ x: b.id, body: { status: b.status === "active" ? "suspended" : "active", reason: "admin" } })}>
                  {b.status === "active" ? t.adm.users.suspend : t.adm.users.activate}</Button></TD>}
              </TR>
            ))}</TBody>
          </Table>
        )}</Loading>
      </CardContent>
    </Card>
  );
}

function Orgs() {
  const { t, L, date, fmt } = useP5();
  const { can_manage } = useAdmin();
  const q = useA<any>("organizations");
  const plans = useA<any>("subscriptions");
  const [edit, setEdit] = React.useState<any>(null);
  const [neo, setNeo] = React.useState({ name_ar: "", name_en: "", type: "financier" });
  const create = useAct<any>("POST", () => "organizations", () => setNeo({ name_ar: "", name_en: "", type: "financier" }));
  const lic = useAct<any>("PUT", (id) => `organizations/${id}/license`, () => setEdit(null));
  const fl: Record<string, Bi> = plans.data?.feature_labels ?? {};
  return (
    <>
      <Card>
        <CardContent className="overflow-x-auto pt-6">
          <Loading q={q}>{(d) => (
            <Table data-testid="adm-orgs">
              <THead><TR><TH>{t.adm.biz.name}</TH><TH>{t.adm.orgs.type}</TH><TH>{t.adm.orgs.members}</TH><TH>{t.adm.orgs.license}</TH><TH>{t.adm.orgs.features}</TH>{can_manage && <TH />}</TR></THead>
              <TBody>{d.items.map((o: any) => (
                <TR key={o.id}>
                  <TD>{L(o.name)}</TD><TD>{t.adm.orgs.types[o.type] ?? o.type}</TD><TD className="tabular">{o.members}</TD>
                  <TD><Badge variant={o.license.active ? "success" : "neutral"}>{o.license.active ? fmt(t.common.until, { d: date(o.license.current_period_end) }) : o.license.reason}</Badge>
                    {o.license.seats && <span className="ms-1 text-xs text-muted">{fmt(t.fin.seats, { n: o.license.seats })}</span>}</TD>
                  <TD className="text-xs">{o.license.features.map((f: string) => L(fl[f]) || f).join("، ")}</TD>
                  {can_manage && <TD><Button size="sm" variant="ghost" onClick={() => setEdit({ id: o.id, name: L(o.name), active: o.license.active || true, seats: o.license.seats ?? 5, cycle: o.license.cycle ?? "annual", features: o.license.features, days: 365, all: d.license_features })}>{t.adm.orgs.editLicense}</Button></TD>}
                </TR>
              ))}</TBody>
            </Table>
          )}</Loading>
        </CardContent>
      </Card>
      {can_manage && (
        <Card>
          <CardHeader><CardTitle className="text-base">{t.adm.orgs.newOrg}</CardTitle></CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-[1fr_1fr_12rem_auto] sm:items-end">
            <Field id="org-ar" label={t.adm.orgs.nameAr}><Input id="org-ar" value={neo.name_ar} onChange={(e) => setNeo({ ...neo, name_ar: e.target.value })} /></Field>
            <Field id="org-en" label={t.adm.orgs.nameEn}><Input id="org-en" dir="ltr" value={neo.name_en} onChange={(e) => setNeo({ ...neo, name_en: e.target.value })} /></Field>
            <Field id="org-type" label={t.adm.orgs.type}><Select id="org-type" value={neo.type} onChange={(e) => setNeo({ ...neo, type: e.target.value })}>
              <option value="financier">{t.adm.orgs.types.financier}</option><option value="economic_dev">{t.adm.orgs.types.economic_dev}</option></Select></Field>
            <Button disabled={neo.name_ar.length < 2 || neo.name_en.length < 2 || create.isPending} onClick={() => create.mutate({ body: neo })}>{t.adm.orgs.create}</Button>
          </CardContent>
        </Card>
      )}
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)}>
        <DialogContent closeLabel={t.common.close}>
          <DialogHeader><DialogTitle>{t.adm.orgs.editLicense} — {edit?.name}</DialogTitle></DialogHeader>
          {edit && (
            <div className="space-y-3 text-sm">
              <label className="flex items-center gap-2"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} />{t.adm.orgs.active}</label>
              <div className="grid grid-cols-3 gap-2">
                <Field id="l-seats" label={t.adm.orgs.seats}><Input id="l-seats" inputMode="numeric" value={edit.seats} onChange={(e) => setEdit({ ...edit, seats: e.target.value.replace(/\D/g, "") })} /></Field>
                <Field id="l-cycle" label={t.adm.subs.cycle}><Select id="l-cycle" value={edit.cycle} onChange={(e) => setEdit({ ...edit, cycle: e.target.value })}><option value="monthly">{t.sub.monthly}</option><option value="annual">{t.sub.annual}</option></Select></Field>
                <Field id="l-days" label={t.adm.orgs.days}><Input id="l-days" inputMode="numeric" value={edit.days} onChange={(e) => setEdit({ ...edit, days: e.target.value.replace(/\D/g, "") })} /></Field>
              </div>
              <div className="flex flex-wrap gap-3">{edit.all.map((f: string) => (
                <label key={f} className="flex items-center gap-2"><input type="checkbox" checked={edit.features.includes(f)}
                  onChange={() => setEdit({ ...edit, features: edit.features.includes(f) ? edit.features.filter((x: string) => x !== f) : [...edit.features, f] })} />{L(fl[f]) || f}</label>
              ))}</div>
            </div>
          )}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setEdit(null)}>{t.common.cancel}</Button>
            <Button disabled={lic.isPending} onClick={() => lic.mutate({ x: edit.id, body: { active: edit.active, seats: Number(edit.seats), cycle: edit.cycle, features: edit.features, days: Number(edit.days) } })}>{t.common.save}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

function Subs() {
  const { t, L, date } = useP5();
  const { can_manage } = useAdmin();
  const q = useA<any>("subscriptions");
  const [prices, setPrices] = React.useState<any>(null);
  const planPatch = useAct<any>("PATCH", (code) => `plans/${code}`, () => setPrices(null));
  const subPatch = useAct<any>("PATCH", (id) => `subscriptions/${id}`);
  return (
    <Loading q={q}>{(d) => (
      <>
        <Alert variant="warning">{t.sub.demo}</Alert>
        <div className="grid gap-3 md:grid-cols-3" data-testid="adm-plans">
          {d.plans.map((p: any) => (
            <Card key={p.code}><CardContent className="space-y-2 p-4">
              <p className="font-display font-semibold">{L(p.name)} <Badge variant="outline">{t.sub.illustrative}</Badge></p>
              <p className="text-sm"><Money baisa={p.monthly_price_baisa} /> {t.sub.perMonth} · <Money baisa={p.annual_price_baisa} /> {t.sub.perYear}</p>
              {can_manage && p.code !== "free" && <Button size="sm" variant="ghost" onClick={() => setPrices({ code: p.code, name: L(p.name), monthly_price: baisaToOmr(p.monthly_price_baisa), annual_price: baisaToOmr(p.annual_price_baisa) })}>{t.adm.subs.editPrices}</Button>}
            </CardContent></Card>
          ))}
        </div>
        <Card><CardContent className="overflow-x-auto pt-6">
          <Table data-testid="adm-subs">
            <THead><TR><TH>{t.adm.subs.business}</TH><TH>{t.adm.subs.plan}</TH><TH>{t.adm.subs.state}</TH><TH>{t.adm.subs.cycle}</TH><TH>{t.adm.subs.ends}</TH>{can_manage && <TH>{t.adm.subs.setPlan}</TH>}</TR></THead>
            <TBody>{d.items.map((s: any) => (
              <TR key={s.business_id}>
                <TD>{s.business}</TD><TD>{s.effective_plan}{s.plan_code !== s.effective_plan && <span className="text-xs text-muted"> ({s.plan_code})</span>}</TD>
                <TD><Badge variant={s.state === "active" ? "success" : s.state === "trial" ? "gold" : "neutral"}>{t.sub.state[s.state] ?? s.state}</Badge></TD>
                <TD className="text-xs">{s.cycle}</TD><TD className="whitespace-nowrap text-xs">{date(s.trial_ends_at ?? s.current_period_end)}</TD>
                {can_manage && <TD>
                  <Select className="h-8 text-xs" value="" disabled={subPatch.isPending} onChange={(e) => {
                    const [plan_code, status] = e.target.value.split(":");
                    if (plan_code) subPatch.mutate({ x: s.business_id, body: { plan_code, status, days: 30 } });
                  }}>
                    <option value="">—</option>
                    <option value="professional:active">professional · active</option>
                    <option value="professional:trial">professional · trial</option>
                    <option value="free:active">free · active</option>
                    <option value="professional:expired">professional · expired</option>
                  </Select>
                </TD>}
              </TR>
            ))}</TBody>
          </Table>
        </CardContent></Card>
        <Dialog open={!!prices} onOpenChange={(o) => !o && setPrices(null)}>
          <DialogContent closeLabel={t.common.close}>
            <DialogHeader><DialogTitle>{t.adm.subs.editPrices} — {prices?.name}</DialogTitle></DialogHeader>
            {prices && <div className="grid grid-cols-2 gap-3">
              <Field id="p-m" label={t.adm.subs.monthly}><Input id="p-m" dir="ltr" inputMode="decimal" value={prices.monthly_price} onChange={(e) => setPrices({ ...prices, monthly_price: e.target.value })} /></Field>
              <Field id="p-a" label={t.adm.subs.annual}><Input id="p-a" dir="ltr" inputMode="decimal" value={prices.annual_price} onChange={(e) => setPrices({ ...prices, annual_price: e.target.value })} /></Field>
            </div>}
            <DialogFooter>
              <Button variant="ghost" onClick={() => setPrices(null)}>{t.common.cancel}</Button>
              <Button disabled={planPatch.isPending} onClick={() => planPatch.mutate({ x: prices.code, body: { monthly_price: prices.monthly_price, annual_price: prices.annual_price } })}>{t.common.save}</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </>
    )}</Loading>
  );
}

function Ai() {
  const { t } = useP5();
  return (
    <Loading q={useA<any>("ai")}>{(d) => (
      <>
        <Card><CardContent className="grid gap-3 pt-6 text-sm sm:grid-cols-2 lg:grid-cols-4" data-testid="adm-ai">
          <Tile label={t.adm.ai.mode} value={d.models.mode} />
          <Tile label={t.adm.ai.provider} value={d.models.active_provider ?? "—"} />
          <Tile label={t.adm.ai.latency} value={`${d.usage.latency_ms.avg ?? "—"} / p95 ${d.usage.latency_ms.p95 ?? "—"} ms`} />
          <Tile label={t.adm.ai.stt} value={d.models.stt.configured ? d.models.stt.provider : t.adm.ai.notConfigured} />
        </CardContent></Card>
        <Card><CardHeader className="pb-2"><CardTitle className="text-base">{t.adm.ai.order}: <span className="font-mono text-sm">{d.models.provider_order}</span></CardTitle>
          <CardDescription>{t.adm.ai.keys}</CardDescription></CardHeader>
          <CardContent className="overflow-x-auto">
            <Table><THead><TR><TH>provider</TH><TH>model</TH><TH>{t.common.status}</TH><TH>cloud</TH></TR></THead>
              <TBody>{d.models.providers.map((p: any) => <TR key={p.name}><TD>{p.name}</TD><TD className="font-mono text-xs">{p.model ?? "—"}</TD>
                <TD><Badge variant={p.configured ? "success" : "neutral"}>{p.configured ? t.adm.ai.configured : t.adm.ai.notConfigured}</Badge></TD><TD>{String(p.cloud)}</TD></TR>)}</TBody>
            </Table>
          </CardContent>
        </Card>
        <div className="grid gap-4 md:grid-cols-2">
          <KV title={t.adm.ai.intents} rows={Object.entries(d.usage.intents)} />
          <KV title={t.adm.ai.tools} rows={d.usage.tools.map((x: any) => [x.tool, `${x.calls} · ${x.avg_ms} ms · ✗${x.failures}`])} />
        </div>
        <KV title={t.adm.ai.messages} rows={d.usage.messages_by_day.map((x: any) => [x.day, `${x.user_messages} (rules ${x.rules} · llm ${x.llm} · voice ${x.voice})`])} />
      </>
    )}</Loading>
  );
}

function Feedback() {
  const { t, date } = useP5();
  const { can_manage } = useAdmin();
  const review = useAct<any>("POST", (id) => `feedback/${id}/review`);
  return (
    <Loading q={useA<any>("feedback")}>{(d) => d.items.length === 0 ? <Card><CardContent className="p-6 text-sm text-muted">{t.adm.feedback.empty}</CardContent></Card> : (
      <>
        <p className="text-xs text-muted">{t.adm.feedback.note}</p>
        <Card><CardContent className="overflow-x-auto pt-6">
          <Table><THead><TR><TH>{t.adm.feedback.code}</TH><TH>{t.adm.feedback.useful}</TH><TH>{t.adm.feedback.notUseful}</TH><TH>{t.adm.feedback.reasons}</TH></TR></THead>
            <TBody>{d.by_code.map((x: any) => <TR key={x.code}><TD className="font-mono text-xs">{x.code}</TD><TD>{x.useful}</TD><TD>{x.not_useful}</TD><TD className="text-xs">{Object.entries(x.reasons).map(([k, v]) => `${k}: ${v}`).join(" · ")}</TD></TR>)}</TBody>
          </Table>
        </CardContent></Card>
        <Card><CardContent className="overflow-x-auto pt-6">
          <Table><THead><TR><TH>{t.adm.feedback.code}</TH><TH /><TH>{t.adm.feedback.reasons}</TH><TH>{t.adm.audit.when}</TH><TH /></TR></THead>
            <TBody>{d.items.map((x: any) => (
              <TR key={x.recommendation_id}><TD className="font-mono text-xs">{x.code}</TD><TD><Badge variant={x.feedback === "useful" ? "success" : "warning"}>{x.feedback}</Badge></TD>
                <TD className="text-xs">{x.reason ?? ""} {x.note ?? ""}</TD><TD className="text-xs">{date(x.feedback_at, true)}</TD>
                <TD>{x.reviewed_at ? <Badge variant="neutral">{t.adm.feedback.review}</Badge> : can_manage && <Button size="sm" variant="ghost" onClick={() => review.mutate({ x: x.recommendation_id, body: { note: "" } })}>{t.adm.feedback.markReviewed}</Button>}</TD></TR>
            ))}</TBody>
          </Table>
        </CardContent></Card>
      </>
    )}</Loading>
  );
}

function Audit() {
  const { t, fmt, date } = useP5();
  const [action, setAction] = React.useState("");
  const [term, setTerm] = React.useState("");
  const q = useA<any>(`audit?action=${encodeURIComponent(term)}&limit=100`);
  return (
    <Card>
      <CardHeader>
        <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); setTerm(action); }}>
          <Input value={action} onChange={(e) => setAction(e.target.value)} placeholder={t.adm.audit.filter} dir="ltr" className="h-9 max-w-xs font-mono text-xs" data-testid="audit-filter" />
          <Button size="sm" variant="secondary" type="submit">{t.common.search}</Button>
          {q.data && <span className="text-xs text-muted">{fmt(t.adm.audit.total, { n: q.data.total })}</span>}
        </form>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <Loading q={q}>{(d) => (
          <Table data-testid="adm-audit">
            <THead><TR><TH>{t.adm.audit.when}</TH><TH>{t.adm.audit.action}</TH><TH>{t.adm.audit.actor}</TH><TH>{t.adm.audit.target}</TH></TR></THead>
            <TBody>{d.items.map((a: any) => (
              <TR key={a.id}><TD className="whitespace-nowrap text-xs">{date(a.occurred_at, true)}</TD>
                <TD><code className={cn("text-xs", a.action.startsWith("security.") && "text-danger")}>{a.action}</code></TD>
                <TD className="text-xs" dir="ltr">{a.actor ?? a.actor_type}</TD>
                <TD className="text-xs" dir="ltr">{a.target_type}{a.target_id ? `:${String(a.target_id).slice(0, 12)}` : ""}</TD></TR>
            ))}</TBody>
          </Table>
        )}</Loading>
      </CardContent>
    </Card>
  );
}

function Security() {
  const { t, L, date } = useP5();
  return (
    <Loading q={useA<any>("security")}>{(d) => (
      <>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <Tile label={t.adm.security.failedLogins} value={d.summary.failed_logins} />
          {(["critical", "serious", "warning", "info"] as const).map((s) => <Tile key={s} label={t.adm.severity[s]} value={d.summary.by_severity[s] ?? 0} />)}
        </div>
        <Card><CardContent className="overflow-x-auto pt-6">
          {d.alerts.length === 0 ? <p className="text-sm text-muted">{t.adm.security.empty}</p> : (
            <Table data-testid="adm-security">
              <THead><TR><TH>{t.common.status}</TH><TH>{t.adm.audit.action}</TH><TH>{t.adm.security.count}</TH><TH>{t.adm.audit.actor}</TH><TH>{t.adm.security.last}</TH></TR></THead>
              <TBody>{d.alerts.map((a: any, i: number) => (
                <TR key={i}><TD><Badge variant={a.severity === "critical" || a.severity === "serious" ? "danger" : a.severity === "warning" ? "warning" : "neutral"}>{t.adm.severity[a.severity] ?? a.severity}</Badge></TD>
                  <TD>{L(a.title)}<div className="font-mono text-[10px] text-muted">{a.kind}</div></TD><TD className="tabular">{a.count}</TD>
                  <TD className="text-xs" dir="ltr">{a.actor ?? "—"}</TD><TD className="whitespace-nowrap text-xs">{date(a.last_at, true)}</TD></TR>
              ))}</TBody>
            </Table>
          )}
        </CardContent></Card>
      </>
    )}</Loading>
  );
}

function Flags() {
  const { t, L } = useP5();
  const { can_manage } = useAdmin();
  const patch = useAct<any>("PATCH", (k) => `flags/${k}`);
  return (
    <Loading q={useA<any>("flags")}>{(d) => (
      <Card><CardContent className="divide-y divide-border pt-2" data-testid="adm-flags">
        {d.items.map((f: any) => (
          <div key={f.key} className="flex items-center gap-3 py-3">
            <div className="min-w-0 flex-1"><p className="font-mono text-sm">{f.key}</p><p className="text-xs text-muted">{L(f.description)}</p></div>
            <Badge variant={f.enabled ? "success" : "neutral"}>{f.enabled ? t.adm.flags.on : t.adm.flags.off}</Badge>
            {can_manage && <Button size="sm" variant="secondary" disabled={patch.isPending} data-testid={`flag-${f.key}`} onClick={() => patch.mutate({ x: f.key, body: { enabled: !f.enabled } })}>
              {patch.isPending && patch.variables?.x === f.key ? <Loader2 className="size-4 animate-spin" /> : f.enabled ? t.adm.flags.off : t.adm.flags.on}</Button>}
          </div>
        ))}
      </CardContent></Card>
    )}</Loading>
  );
}

function Settings() {
  const { t } = useP5();
  const { can_manage } = useAdmin();
  const patch = useAct<any>("PATCH", (k) => `settings/${k}`);
  const [vals, setVals] = React.useState<Record<string, string>>({});
  return (
    <Loading q={useA<any>("settings")}>{(d) => (
      <Card><CardContent className="overflow-x-auto pt-6">
        <Table data-testid="adm-settings">
          <THead><TR><TH>key</TH><TH>{t.adm.settings.value}</TH><TH>{t.adm.settings.default}</TH><TH>{t.adm.settings.range}</TH>{can_manage && <TH />}</TR></THead>
          <TBody>{d.items.map((s: any) => (
            <TR key={s.key}><TD className="font-mono text-xs">{s.key}</TD>
              <TD>{can_manage ? <Input className="h-8 w-24" inputMode="numeric" value={vals[s.key] ?? String(s.value)} onChange={(e) => setVals({ ...vals, [s.key]: e.target.value.replace(/[^\d]/g, "") })} /> : <span className="tabular">{s.value}</span>}</TD>
              <TD className="tabular">{s.default}</TD><TD className="tabular text-xs">{s.min} – {s.max}</TD>
              {can_manage && <TD><Button size="sm" variant="ghost" disabled={patch.isPending || vals[s.key] === undefined || vals[s.key] === String(s.value)}
                onClick={() => patch.mutate({ x: s.key, body: { value: Number(vals[s.key]) } })}>{t.common.save}</Button></TD>}
            </TR>
          ))}</TBody>
        </Table>
      </CardContent></Card>
    )}</Loading>
  );
}

function Perms() {
  const { t, m } = useP5();
  return (
    <Loading q={useA<any>("permissions")}>{(d) => (
      <>
        <Card><CardContent className="overflow-x-auto pt-6">
          <Table data-testid="adm-perms">
            <THead><TR><TH>permission</TH>{Object.keys(d.roles).map((r) => <TH key={r}>{m.topbar.role[r] ?? r}</TH>)}</TR></THead>
            <TBody>{d.all_permissions.map((p: string) => (
              <TR key={p}><TD className="font-mono text-xs">{p}</TD>{Object.keys(d.roles).map((r) => <TD key={r}>{d.roles[r].includes(p) ? "✓" : <span className="text-muted">—</span>}</TD>)}</TR>
            ))}</TBody>
          </Table>
        </CardContent></Card>
        <KV title={t.adm.perms.portal} rows={Object.entries(d.portal_matrix).map(([r, v]) => [m.topbar.role[r] ?? r, (v as string[]).join(", ")])} />
      </>
    )}</Loading>
  );
}
