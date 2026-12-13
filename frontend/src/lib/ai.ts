"use client";
// Client for the AI assistant API (backend/app/ai/router.py). The chat endpoint streams NDJSON:
// {"type":"step",...} events for the activity panel, then one {"type":"result"} (or {"type":"error"}).
import { ApiError, ensureCsrf, refreshSession } from "@/lib/api";

export type StepKey = "understand" | "records" | "compute" | "risks" | "recommend";
export type StepEvent = { type: "step"; key: StepKey; status: "running" | "done" | "skipped" | "error"; intent?: string; mode?: string };
export type Engine = { mode: "llm" | "rules"; provider: string | null; model: string | null; notice: string | null };
export type Card = { kind: string; [k: string]: unknown };
export type Preview = {
  type: string; txn_date: string; subtotal_baisa: number; discount_baisa: number; total_baisa: number;
  paid_baisa: number; outstanding_baisa: number; payment_method: string; quantity?: string; unit_price_baisa?: number;
  party_name: string | null; party_new: boolean; product_name: string | null; product_matched: boolean;
  category_name_ar?: string; category_name_en?: string; assumptions: string[]; notes: string[];
  draft?: Record<string, string | null>;
};
export type TxnPreviewCard = Card & {
  kind: "txn_preview"; action_id: string; status: "pending" | "confirmed" | "cancelled" | "expired";
  preview: Preview; warnings: string[]; engine: "llm" | "rules"; expires_at: string; transaction_id?: string | null;
};
export type Message = {
  id: string; role: "user" | "assistant"; channel: "text" | "voice"; content: string; cards: Card[];
  intent: string | null; mode: "llm" | "rules" | null; provider: string | null; model: string | null; created_at: string;
};
export type ChatResult = { type: "result"; conversation_id: string; message: Message; engine: Engine };
export type Conversation = { id: string; title: string; updated_at: string };
export type ConversationDetail = { id: string; title: string; pending_question: string | null; messages: Message[] };
export type AiStatus = {
  mode: "llm" | "rules"; configured_setting: string; active_provider: string | null; active_model: string | null;
  providers: { name: string; model: string; configured: boolean; cloud: boolean }[];
  stt: { provider: string; configured: boolean; model: string | null; browser_fallback: boolean };
  tts: { provider: "browser" | "openai"; server: boolean };
};

export async function streamChat(
  base: string,
  body: { message: string; conversation_id?: string | null; channel: "text" | "voice"; lang: "ar" | "en" },
  onStep: (e: StepEvent) => void,
  retry = true,
): Promise<ChatResult> {
  const res = await fetch(`/api/v1${base}/ai/chat`, {
    method: "POST", credentials: "same-origin",
    headers: { "content-type": "application/json", accept: "application/x-ndjson", "x-csrf-token": await ensureCsrf() },
    body: JSON.stringify(body),
  });
  if (res.status === 401 && retry && (await refreshSession())) return streamChat(base, body, onStep, false);
  if (!res.ok || !res.body) {
    const data = await res.json().catch(() => null);
    throw new ApiError(res.status, data?.error ?? { code: "network_error", message_ar: "تعذّر الاتصال بالخادم", message_en: "Could not reach the server" });
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let result: ChatResult | null = null;
  const handle = (line: string) => {
    if (!line.trim()) return;
    const ev = JSON.parse(line);
    if (ev.type === "step") onStep(ev as StepEvent);
    else if (ev.type === "result") result = ev as ChatResult;
    else if (ev.type === "error") throw new ApiError(500, { code: ev.code, message_ar: ev.message_ar, message_en: ev.message_en });
  };
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n")) >= 0) {
      handle(buf.slice(0, i));
      buf = buf.slice(i + 1);
    }
  }
  handle(buf);
  if (!result) throw new ApiError(500, { code: "no_result", message_ar: "لم يصل رد", message_en: "No response" });
  return result;
}

/** Multipart audio upload to the server STT (only used when the server reports STT as configured). */
export async function transcribeAudio(base: string, blob: Blob): Promise<{ text: string; provider: string }> {
  const fd = new FormData();
  const ext = blob.type.includes("ogg") ? "ogg" : blob.type.includes("mp4") ? "m4a" : "webm";
  fd.append("audio", new File([blob], `voice.${ext}`, { type: blob.type.split(";")[0] || "audio/webm" }));
  const res = await fetch(`/api/v1${base}/ai/voice/transcribe`, {
    method: "POST", body: fd, credentials: "same-origin", headers: { "x-csrf-token": await ensureCsrf() },
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.error ?? { code: "stt_failed", message_ar: "تعذّر تحويل الصوت", message_en: "Transcription failed" });
  return data;
}
