"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Bot, CheckCircle2, Circle, CircleDashed, Cpu, Loader2, MessageSquarePlus, Mic, Send, Trash2, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { Chip } from "@/components/ui/misc";
import { ResultCard, TxnPreview } from "@/components/ai/cards";
import { SpeakButton, VoiceInput } from "@/components/ai/voice";
import { useFlags } from "@/lib/portals";
import { demoEvent } from "@/lib/demo";
import { LivePulse } from "@/components/demo/live-pulse";
import { api } from "@/lib/api";
import { streamChat, type AiStatus, type Conversation, type ConversationDetail, type Engine, type Message, type StepEvent, type StepKey, type TxnPreviewCard } from "@/lib/ai";
import { useBiz } from "@/lib/finance";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { useA } from "@/messages/ai";

const STEPS: StepKey[] = ["understand", "records", "compute", "risks", "recommend"];
type StepState = Partial<Record<StepKey, StepEvent["status"]>>;

export default function AssistantPage() {
  return <React.Suspense><Assistant /></React.Suspense>;
}

function Assistant() {
  const { a, fmt } = useA();
  const { locale } = useI18n();
  const { base } = useBiz();
  const qc = useQueryClient();
  const router = useRouter();
  const sp = useSearchParams();
  const [convId, setConvId] = React.useState<string | null>(null);
  const [messages, setMessages] = React.useState<Message[]>([]);
  const [input, setInput] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [pending, setPending] = React.useState<{ text: string; channel: "text" | "voice" } | null>(null);
  const [steps, setSteps] = React.useState<StepState>({});
  const [engine, setEngine] = React.useState<Engine | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const endRef = React.useRef<HTMLDivElement>(null);
  const autoSent = React.useRef(false);

  const status = useQuery({ queryKey: ["ai-status"], queryFn: () => api<AiStatus>("/ai/status"), staleTime: 60_000 });
  const convs = useQuery({ queryKey: ["ai-convs", base], enabled: !!base, queryFn: () => api<Conversation[]>(`${base}/ai/conversations`) });

  const load = React.useCallback(async (id: string) => {
    if (!base) return;
    const d = await api<ConversationDetail>(`${base}/ai/conversations/${id}`);
    setConvId(id);
    setMessages(d.messages);
    return d;
    // keep the open conversation in the URL so a reload (or a shared tab) restores it
    if (new URLSearchParams(window.location.search).get("c") !== id) window.history.replaceState(null, "", `/app/assistant?c=${id}`);
  }, [base]);

  React.useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [messages, pending]);

  const send = React.useCallback(async (text: string, channel: "text" | "voice" = "text") => {
    const msg = text.trim();
    if (!msg || !base || busy) return;
    setBusy(true);
    setError(null);
    setInput("");
    setPending({ text: msg, channel });
    setSteps({});
    try {
      const res = await streamChat(base, { message: msg, conversation_id: convId, channel, lang: locale },
        (e) => setSteps((s) => ({ ...s, [e.key]: e.status })));
      setEngine(res.engine);
      const conv = await load(res.conversation_id);
      // report what really happened to the guided demo (if running): a preview to confirm, or an answer
      const last = conv?.messages.filter((x) => x.role === "assistant").at(-1);
      if (last) demoEvent(last.cards.some((c) => c.kind === "txn_preview") ? "preview" : "answered");
      qc.invalidateQueries({ queryKey: ["ai-convs", base] });
    } catch (e) {
      setError((e as { message_for?: (l: "ar" | "en") => string }).message_for?.(locale) ?? a.error);
      setSteps((s) => ({ ...s, recommend: "error" }));
    } finally {
      setPending(null);
      setBusy(false);
    }
  }, [base, busy, convId, locale, load, qc, a.error]);

  // /app/assistant?q=... (from the dashboard card) sends once.
  React.useEffect(() => {
    const c = sp.get("c");
    if (c && base && !convId && !autoSent.current) {
      autoSent.current = true;
      load(c).catch(() => router.replace("/app/assistant"));
    }
  }, [sp, base, convId, load, router]);

  React.useEffect(() => {
    const q = sp.get("q");
    if (q && base && !autoSent.current) {
      autoSent.current = true;
      router.replace("/app/assistant");
      void send(q);
    }
  }, [sp, base, send, router]);

  React.useEffect(() => {
    const on = (e: Event) => { void send((e as CustomEvent<string>).detail); };
    window.addEventListener("dafter:assistant-send", on);
    return () => window.removeEventListener("dafter:assistant-send", on);
  }, [send]);

  async function onActionChanged(saved?: { seq: number; id: string }) {
    if (convId) await load(convId);
    if (saved) {
      toast.success(fmt(a.preview.saved, { seq: saved.seq }));
      demoEvent("saved");
      // dashboard, transactions, parties, products: everything derived from the ledger
      qc.invalidateQueries({ predicate: (q) => !["me", "ai-status", "ai-convs"].includes(String(q.queryKey[0])) });
    }
  }

  function newChat() {
    window.history.replaceState(null, "", "/app/assistant");
    setConvId(null);
    setMessages([]);
    setSteps({});
    setEngine(null);
    setError(null);
  }

  async function removeConv(id: string) {
    if (!base) return;
    await api(`${base}/ai/conversations/${id}`, { method: "DELETE" });
    if (id === convId) newChat();
    qc.invalidateQueries({ queryKey: ["ai-convs", base] });
  }

  const st = status.data;
  const flags = useFlags();
  const modeLabel = engine?.mode === "llm" || st?.mode === "llm"
    ? fmt(a.mode.llmVia, { p: engine?.provider ?? st?.active_provider ?? "" }) : a.mode.rulesShort;

  return (
    <div className="grid gap-4 lg:grid-cols-[15rem_minmax(0,1fr)_17rem]" data-testid="assistant-page">
      {/* conversations */}
      <aside className="hidden lg:block">
        <Button className="w-full" variant="secondary" onClick={newChat} data-testid="new-chat"><MessageSquarePlus />{a.newChat}</Button>
        <p className="mb-2 mt-4 text-xs font-semibold text-muted">{a.conversations}</p>
        <ul className="space-y-1" data-testid="conv-list">
          {(convs.data ?? []).length === 0 && <li className="text-xs text-muted">{a.noConversations}</li>}
          {(convs.data ?? []).map((c) => (
            <li key={c.id} className={cn("group flex items-center gap-1 rounded-lg px-2 py-1.5 text-sm hover:bg-muted-bg", c.id === convId && "bg-mint text-brand")}>
              <button className="min-w-0 flex-1 truncate text-start" onClick={() => load(c.id)}>{c.title || "…"}</button>
              <button className="opacity-0 group-hover:opacity-100" onClick={() => removeConv(c.id)} aria-label="delete"><Trash2 className="size-3.5 text-muted" /></button>
            </li>
          ))}
        </ul>
      </aside>

      {/* chat */}
      <section className="flex min-h-[calc(100dvh-15rem)] lg:min-h-[calc(100dvh-9rem)] flex-col rounded-2xl border border-border bg-card shadow-sm">
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
          <div className="flex items-center gap-3">
            <span className="grid size-10 place-items-center rounded-xl bg-primary text-primary-fg"><Bot className="size-5" /></span>
            <div>
              <h1 className="font-display text-lg font-bold text-brand">{a.title}</h1>
              <p className="text-xs text-muted">{a.subtitle}</p>
            </div>
          </div>
          <Badge variant={engine?.mode === "llm" || st?.mode === "llm" ? "brand" : "gold"} title={a.mode.rules} data-testid="mode-badge">
            <Cpu className="size-3.5" />{modeLabel}
          </Badge>
        </header>

        <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4" data-testid="messages" aria-live="polite">
          {messages.length === 0 && !pending && (
            <div className="mx-auto max-w-lg py-8 text-center">
              <p className="text-sm text-muted">{a.empty}</p>
              <div className="mt-4 flex flex-wrap justify-center gap-2" data-testid="suggestions">
                {a.suggestions.map((s) => <Chip key={s} onClick={() => send(s)} disabled={busy}>{s}</Chip>)}
              </div>
            </div>
          )}
          {messages.map((m) => <Bubble key={m.id} m={m} base={base!} serverTts={!!st?.tts.server} onChanged={onActionChanged} onSuggest={send} busy={busy} />)}
          {pending && (
            <>
              <div className="flex justify-end"><div className="max-w-[85%] rounded-2xl rounded-ee-md bg-primary px-4 py-2.5 text-sm text-primary-fg whitespace-pre-line">
                {pending.channel === "voice" && <Mic className="me-1 inline size-3.5" />}{pending.text}</div></div>
              <div className="flex items-center gap-2 text-sm text-muted" data-testid="thinking"><Loader2 className="size-4 animate-spin" />{a.thinking}</div>
            </>
          )}
          {error && <p role="alert" className="rounded-xl bg-danger-bg px-3 py-2 text-sm text-danger">{error}</p>}
          <div ref={endRef} />
        </div>

        <form className="relative border-t border-border p-3" onSubmit={(e) => { e.preventDefault(); void send(input); }}>
          {base && <div className="flex items-end gap-2">
            {flags.data?.ai_voice !== false && <VoiceInput base={base} serverStt={!!st?.stt.configured} onSend={(t) => send(t, "voice")} disabled={busy} />}
            <Textarea value={input} onChange={(e) => setInput(e.target.value)} placeholder={a.placeholder} rows={1} dir="auto" maxLength={1000}
              className="max-h-40 min-h-11 flex-1 resize-none" data-testid="chat-input" aria-label={a.placeholder}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(input); } }} />
            <Button type="submit" size="icon" disabled={busy || !input.trim()} aria-label={a.send} data-testid="chat-send">
              {busy ? <Loader2 className="animate-spin" /> : <Send className="rtl:-scale-x-100" />}
            </Button>
          </div>}
        </form>
      </section>

      {/* activity */}
      <aside className="space-y-4 lg:sticky lg:top-20 lg:self-start">
        <LivePulse />
        <div className="rounded-2xl border border-border bg-card p-4 shadow-sm" data-testid="activity-panel">
          <p className="mb-3 font-display text-sm font-semibold text-brand">{a.activity.title}</p>
          {Object.keys(steps).length === 0 && !busy ? <p className="text-xs text-muted">{a.activity.idle}</p> : (
            <ol className="space-y-2.5">
              {STEPS.map((k) => {
                const s = steps[k];
                return (
                  <li key={k} className="flex items-center gap-2 text-sm" data-testid={`step-${k}`} data-status={s ?? "waiting"}>
                    {s === "done" ? <CheckCircle2 className="size-4 text-success" /> : s === "running" ? <Loader2 className="size-4 animate-spin text-primary" />
                      : s === "error" ? <XCircle className="size-4 text-danger" /> : s === "skipped" ? <CircleDashed className="size-4 text-muted" /> : <Circle className="size-4 text-border" />}
                    <span className={cn(!s && "text-muted", s === "skipped" && "text-muted line-through decoration-muted/40")}>{a.activity.steps[k]}</span>
                    {s && <span className="ms-auto text-[11px] text-muted">{a.activity.status[s]}</span>}
                  </li>
                );
              })}
            </ol>
          )}
          <p className="mt-3 border-t border-border pt-3 text-[11px] text-muted">{a.activity.note}</p>
        </div>
        <div className="rounded-2xl border border-border bg-card p-4 text-xs shadow-sm" data-testid="integration-status">
          <p className="mb-2 font-display text-sm font-semibold text-brand">{a.status.title}</p>
          <dl className="space-y-1.5">
            <div className="flex justify-between gap-2"><dt className="text-muted">{a.status.engine}</dt>
              <dd className="text-end">{st?.mode === "llm" ? `${st.active_provider} · ${st.active_model}` : a.mode.rulesShort}</dd></div>
            <div className="flex justify-between gap-2"><dt className="text-muted">{a.status.stt}</dt>
              <dd className="text-end">{st?.stt.configured ? `${st.stt.provider}` : `${a.status.none} → ${a.status.browser}`}</dd></div>
            <div className="flex justify-between gap-2"><dt className="text-muted">{a.status.tts}</dt>
              <dd className="text-end">{st?.tts.server ? st.tts.provider : a.status.browser}</dd></div>
          </dl>
          {st?.mode !== "llm" && <p className="mt-2 text-muted">{a.mode.rules}</p>}
        </div>
        <Link href="/app" className="block text-center text-xs text-primary hover:underline">{a.cards.openDashboard}</Link>
      </aside>
    </div>
  );
}

function Bubble({ m, base, serverTts, onChanged, onSuggest, busy }: {
  m: Message; base: string; serverTts: boolean; onChanged: (saved?: { seq: number; id: string }) => void;
  onSuggest: (t: string) => void; busy: boolean;
}) {
  const { a } = useA();
  if (m.role === "user") {
    return (
      <div className="flex justify-end" data-testid="msg-user">
        <div className="max-w-[85%] whitespace-pre-line rounded-2xl rounded-ee-md bg-primary px-4 py-2.5 text-sm text-primary-fg">
          {m.channel === "voice" && <Mic className="me-1 inline size-3.5" />}{m.content}
        </div>
      </div>
    );
  }
  return (
    <div className="flex gap-2" data-testid="msg-assistant">
      <span className="mt-1 grid size-8 shrink-0 place-items-center rounded-lg bg-mint text-primary"><Bot className="size-4" /></span>
      <div className="min-w-0 max-w-[92%] flex-1">
        <div className="whitespace-pre-line rounded-2xl rounded-ss-md bg-muted-bg/70 px-4 py-2.5 text-sm leading-7">{m.content}</div>
        {m.cards.map((c, i) => c.kind === "txn_preview"
          ? <TxnPreview key={i} card={c as TxnPreviewCard} base={base} onChanged={onChanged} />
          : c.kind === "suggestions"
            ? <div key={i} className="mt-2 flex flex-wrap gap-1.5">{a.suggestions.slice(0, 4).map((s) => <Chip key={s} onClick={() => onSuggest(s)} disabled={busy}>{s}</Chip>)}</div>
            : <ResultCard key={i} card={c} />)}
        <div className="mt-1 flex items-center gap-2">
          <SpeakButton text={m.content} base={base} serverTts={serverTts} />
          {m.mode && <span className="text-[11px] text-muted">{m.mode === "llm" ? `${a.mode.llm}${m.provider ? ` · ${m.provider}` : ""}` : a.mode.rulesShort}</span>}
        </div>
      </div>
    </div>
  );
}
