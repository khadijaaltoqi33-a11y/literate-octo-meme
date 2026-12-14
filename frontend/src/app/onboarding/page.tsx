"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion } from "framer-motion";
import { Pencil, Plus, Send, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Logo, LogoMark } from "@/components/brand/logo";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { Chip } from "@/components/ui/misc";
import { Alert } from "@/components/ui/alert";
import { RequireAuth } from "@/components/auth/require-auth";
import { useAuth } from "@/components/auth/auth-provider";
import { PreferenceToggles } from "@/components/layout/preference-toggles";
import { api, ApiError, type Business } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { formatBaisa, normalizeOmrInput } from "@/lib/money";
import { cn } from "@/lib/utils";
import { Money } from "@/components/ui/money";

const CATEGORIES = ["sweets_bakery", "home_food", "perfume_incense", "clothing_fashion", "handicrafts", "cafe", "small_store", "agriculture", "services", "other"];
const WILAYATS = ["ibra", "al_mudhaibi", "bidiyah", "al_qabil", "wadi_bani_khalid", "dima_wa_attaiyin", "sinaw", "other"];
const RECORDING = ["paper_notebook", "excel", "phone_notes", "whatsapp", "memory", "app", "none"];
const PAYMENTS = ["cash", "bank_transfer", "credit"];

type Expense = { label: string; amount: string };
type Answers = {
  name?: string; category?: string; products?: string; wilayat?: string; recording?: string;
  hasFixed?: boolean; fixed?: Expense[]; payments?: string[]; consent?: boolean;
};
type StepKey = "name" | "category" | "products" | "wilayat" | "recording" | "fixed" | "fixedList" | "payments" | "consent";

/** baisa computed from a validated "12.500"-style string without floating point */
function toBaisa(s: string): number {
  const [i, f = ""] = s.split(".");
  return Number(i) * 1000 + Number(f.padEnd(3, "0"));
}

function steps(a: Answers): StepKey[] {
  const s: StepKey[] = ["name", "category", "products", "wilayat", "recording", "fixed"];
  if (a.hasFixed) s.push("fixedList");
  s.push("payments", "consent");
  return s;
}
const MAIN_QUESTIONS: StepKey[] = ["name", "category", "wilayat", "recording", "fixed", "payments"];

function isAnswered(k: StepKey, a: Answers) {
  switch (k) {
    case "name": return !!a.name;
    case "category": return !!a.category;
    case "products": return !!a.products;
    case "wilayat": return !!a.wilayat;
    case "recording": return !!a.recording;
    case "fixed": return a.hasFixed !== undefined;
    case "fixedList": return !!a.fixed?.length;
    case "payments": return !!a.payments?.length;
    case "consent": return a.consent !== undefined;
  }
}

function Onboarding() {
  const { m, t, locale } = useI18n();
  const { reload } = useAuth();
  const router = useRouter();
  const [a, setA] = useState<Answers>({});
  const [editing, setEditing] = useState<StepKey | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const all = steps(a);
  const current: StepKey | null = editing ?? all.find((k) => !isAnswered(k, a)) ?? null;
  const done = all.filter((k) => isAnswered(k, a) && k !== current);
  const mainIndex = current ? MAIN_QUESTIONS.indexOf(current) : -1;
  const answeredMain = MAIN_QUESTIONS.filter((k) => isAnswered(k, a)).length;

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [current, a]);

  const answer = (patch: Partial<Answers>) => { setA((p) => ({ ...p, ...patch })); setEditing(null); };

  const question = (k: StepKey) => m.onboarding.q[k as keyof typeof m.onboarding.q];
  const display = (k: StepKey): string => {
    switch (k) {
      case "name": return a.name!;
      case "category": return m.categories[a.category!];
      case "products": return a.products!;
      case "wilayat": return m.wilayats[a.wilayat!];
      case "recording": return m.recording[a.recording!];
      case "fixed": return a.hasFixed ? m.common.yes : m.common.no;
      case "fixedList": return a.fixed!.map((e) => `${e.label}: ${formatBaisa(toBaisa(e.amount), locale)}`).join("، ");
      case "payments": return a.payments!.map((p) => m.payments[p]).join(locale === "ar" ? "، " : ", ");
      case "consent": return a.consent ? m.onboarding.consentYes : m.onboarding.consentNo;
    }
  };

  const submit = async () => {
    setSaving(true); setError(null);
    try {
      await api<Business>("/businesses", {
        method: "POST",
        body: {
          name: a.name, category: a.category, products_description: a.products, wilayat: a.wilayat,
          recording_method: a.recording, has_fixed_expenses: !!a.hasFixed,
          fixed_expenses: a.hasFixed ? (a.fixed ?? []).map((e) => ({ label: e.label, monthly_amount: e.amount })) : [],
          payment_methods: a.payments, aggregate_consent: !!a.consent,
        },
      });
      await reload();
      toast.success(m.onboarding.saved);
      router.replace("/app");
    } catch (e) {
      setError(e instanceof ApiError ? e.message_for(locale) : m.common.unknownError);
      setSaving(false);
    }
  };

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-10 border-b border-border bg-background/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-2xl items-center justify-between px-4">
          <Logo markClassName="size-8" />
          <PreferenceToggles />
        </div>
        <div className="mx-auto max-w-2xl px-4 pb-3">
          <div className="flex items-center justify-between text-xs text-muted">
            <span className="font-display font-semibold text-foreground">{m.onboarding.title}</span>
            {mainIndex >= 0 && <span>{t("onboarding.progress", { i: mainIndex + 1, n: MAIN_QUESTIONS.length })}</span>}
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted-bg" role="progressbar" aria-valuemin={0} aria-valuemax={6} aria-valuenow={answeredMain}>
            <motion.div className="h-full rounded-full bg-primary" animate={{ width: `${(answeredMain / MAIN_QUESTIONS.length) * 100}%` }} />
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-2xl flex-1 space-y-4 px-4 py-6" aria-live="polite">
        <Bot>{m.onboarding.intro}</Bot>
        {done.map((k) => (
          <div key={k} className="space-y-3">
            <Bot>{question(k)}</Bot>
            <UserBubble onEdit={() => setEditing(k)} editLabel={m.common.edit}>{display(k)}</UserBubble>
          </div>
        ))}

        <AnimatePresence mode="wait">
          {current ? (
            <motion.div key={current} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="space-y-3">
              <Bot>{question(current)}</Bot>
              {current === "consent" && <p className="ms-11 text-xs text-muted">{m.onboarding.consentNote}</p>}
              <div className="ms-11" data-testid={`step-${current}`}>
                <StepInput k={current} a={a} onAnswer={answer} />
              </div>
            </motion.div>
          ) : (
            <motion.div key="summary" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="space-y-3">
              <Bot>{m.onboarding.summaryTitle}</Bot>
              <div className="ms-11 rounded-2xl border-2 border-primary/40 bg-card p-5" data-testid="onboarding-summary">
                <dl className="space-y-2.5 text-sm">
                  {all.map((k) => (
                    <div key={k} className="flex items-start justify-between gap-3 border-b border-border pb-2 last:border-0">
                      <dt className="text-muted">{question(k).replace(/[؟?].*$/, "")}</dt>
                      <dd className="flex items-center gap-2 text-end font-medium">
                        <span>{display(k)}</span>
                        <button onClick={() => setEditing(k)} className="grid size-8 place-items-center rounded-lg text-muted hover:bg-muted-bg" aria-label={m.common.edit}>
                          <Pencil className="size-3.5" />
                        </button>
                      </dd>
                    </div>
                  ))}
                </dl>
                {error && <Alert variant="danger" className="mt-4">{error}</Alert>}
                <Button size="lg" className="mt-5 w-full" loading={saving} onClick={submit} data-testid="onboarding-submit">
                  {m.onboarding.saveAndContinue}
                </Button>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
        <div ref={endRef} />
      </main>
    </div>
  );
}

function Bot({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-3">
      <LogoMark className="size-8" title="" />
      <div className="max-w-[85%] rounded-2xl rounded-ss-md border border-border bg-card px-4 py-2.5 shadow-sm">{children}</div>
    </div>
  );
}

function UserBubble({ children, onEdit, editLabel }: { children: React.ReactNode; onEdit: () => void; editLabel: string }) {
  return (
    <div className="flex items-center justify-end gap-2">
      <button onClick={onEdit} className="grid size-8 place-items-center rounded-lg text-muted hover:bg-muted-bg" aria-label={editLabel}>
        <Pencil className="size-3.5" />
      </button>
      <div className="max-w-[80%] rounded-2xl rounded-se-md bg-primary px-4 py-2.5 text-primary-fg">{children}</div>
    </div>
  );
}

function TextStep({ initial, placeholder, multiline, onSubmit, min = 2, max }: {
  initial?: string; placeholder: string; multiline?: boolean; onSubmit: (v: string) => void; min?: number; max: number;
}) {
  const { m } = useI18n();
  const [v, setV] = useState(initial ?? "");
  const ok = v.trim().length >= min && v.trim().length <= max && !/[<>{}]/.test(v);
  const Comp = multiline ? Textarea : Input;
  return (
    <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (ok) onSubmit(v.trim()); }}>
      <Comp autoFocus value={v} maxLength={max} placeholder={placeholder} aria-label={placeholder}
        onChange={(e: React.ChangeEvent<HTMLInputElement & HTMLTextAreaElement>) => setV(e.target.value)} className={multiline ? "min-h-20" : ""} />
      <Button type="submit" size="icon" disabled={!ok} aria-label={m.onboarding.send}><Send className="rtl:-scale-x-100" /></Button>
    </form>
  );
}

function StepInput({ k, a, onAnswer }: { k: StepKey; a: Answers; onAnswer: (p: Partial<Answers>) => void }) {
  const { m } = useI18n();
  switch (k) {
    case "name":
      return <TextStep initial={a.name} placeholder={m.onboarding.namePlaceholder} max={120} onSubmit={(name) => onAnswer({ name })} />;
    case "products":
      return <TextStep initial={a.products} placeholder={m.onboarding.productsPlaceholder} max={500} multiline onSubmit={(products) => onAnswer({ products })} />;
    case "category":
      return <Choices options={CATEGORIES} labels={m.categories} value={a.category} onPick={(category) => onAnswer({ category })} />;
    case "wilayat":
      return <Choices options={WILAYATS} labels={m.wilayats} value={a.wilayat} onPick={(wilayat) => onAnswer({ wilayat })} />;
    case "recording":
      return <Choices options={RECORDING} labels={m.recording} value={a.recording} onPick={(recording) => onAnswer({ recording })} />;
    case "fixed":
      return (
        <div className="flex gap-2">
          <Chip selected={a.hasFixed === true} onClick={() => onAnswer({ hasFixed: true })}>{m.common.yes}</Chip>
          <Chip selected={a.hasFixed === false} onClick={() => onAnswer({ hasFixed: false, fixed: [] })}>{m.common.no}</Chip>
        </div>
      );
    case "fixedList":
      return <ExpenseEditor initial={a.fixed} onDone={(fixed) => onAnswer({ fixed })} />;
    case "payments":
      return <MultiChoices options={PAYMENTS} labels={m.payments} initial={a.payments} onDone={(payments) => onAnswer({ payments })} />;
    case "consent":
      return (
        <div className="flex flex-wrap gap-2">
          <Chip selected={a.consent === true} onClick={() => onAnswer({ consent: true })}>{m.onboarding.consentYes}</Chip>
          <Chip selected={a.consent === false} onClick={() => onAnswer({ consent: false })}>{m.onboarding.consentNo}</Chip>
        </div>
      );
  }
}

function Choices({ options, labels, value, onPick }: { options: string[]; labels: Record<string, string>; value?: string; onPick: (v: string) => void }) {
  return <div className="flex flex-wrap gap-2">{options.map((o) => <Chip key={o} selected={value === o} onClick={() => onPick(o)}>{labels[o]}</Chip>)}</div>;
}

function MultiChoices({ options, labels, initial, onDone }: { options: string[]; labels: Record<string, string>; initial?: string[]; onDone: (v: string[]) => void }) {
  const { m } = useI18n();
  const [sel, setSel] = useState<string[]>(initial ?? []);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        {options.map((o) => (
          <Chip key={o} selected={sel.includes(o)} onClick={() => setSel((s) => (s.includes(o) ? s.filter((x) => x !== o) : [...s, o]))}>{labels[o]}</Chip>
        ))}
      </div>
      <Button disabled={!sel.length} onClick={() => onDone(options.filter((o) => sel.includes(o)))}>{m.onboarding.done}</Button>
    </div>
  );
}

function ExpenseEditor({ initial, onDone }: { initial?: Expense[]; onDone: (v: Expense[]) => void }) {
  const { m } = useI18n();
  const [rows, setRows] = useState<Expense[]>(initial?.length ? initial : [{ label: "", amount: "" }]);
  const parsed = rows.map((r) => ({ label: r.label.trim(), amount: normalizeOmrInput(r.amount) }));
  const valid = parsed.every((r) => r.label.length >= 1 && r.amount !== null && toBaisa(r.amount) > 0);
  const total = useMemo(() => parsed.reduce((s, r) => s + (r.amount ? toBaisa(r.amount) : 0), 0), [parsed]);
  const update = (i: number, patch: Partial<Expense>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <div className="space-y-2 rounded-2xl border border-border bg-card p-3">
      {rows.map((r, i) => {
        const bad = r.amount !== "" && normalizeOmrInput(r.amount) === null;
        return (
          <div key={i} className="flex items-start gap-2">
            <Input value={r.label} maxLength={60} placeholder={m.onboarding.expenseLabel} aria-label={m.onboarding.expenseLabel}
              onChange={(e) => update(i, { label: e.target.value })} className="flex-[1.3]" />
            <div className="flex-1">
              <Input value={r.amount} inputMode="decimal" dir="ltr" placeholder="0.000" aria-label={m.onboarding.expenseAmount}
                aria-invalid={bad} onChange={(e) => update(i, { amount: e.target.value })} className="text-start tabular" />
              {bad && <p className="mt-1 text-xs text-danger">{m.onboarding.invalidAmount}</p>}
            </div>
            <Button variant="ghost" size="icon" aria-label={m.common.remove} disabled={rows.length === 1}
              onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}><Trash2 /></Button>
          </div>
        );
      })}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        <Button variant="soft" size="sm" disabled={rows.length >= 10} onClick={() => setRows((rs) => [...rs, { label: "", amount: "" }])}>
          <Plus />{m.onboarding.addExpense}
        </Button>
        <span className={cn("text-sm", total ? "font-semibold" : "text-muted")}>
          {m.onboarding.total}: <Money baisa={total} />
        </span>
      </div>
      <Button className="w-full" disabled={!valid} onClick={() => onDone(parsed.map((r) => ({ label: r.label, amount: r.amount! })))}>{m.onboarding.done}</Button>
    </div>
  );
}

function OnboardingGate() {
  const { user } = useAuth();
  const router = useRouter();
  const hasBusiness = !!user?.businesses.some((b) => b.onboarding_completed);
  useEffect(() => { if (hasBusiness) router.replace("/app"); }, [hasBusiness, router]);
  return hasBusiness ? null : <Onboarding />;
}

export default function OnboardingPage() {
  return <RequireAuth roles={["owner"]}><OnboardingGate /></RequireAuth>;
}
