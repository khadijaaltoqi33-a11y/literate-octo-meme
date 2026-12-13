"use client";
import * as React from "react";
import { Loader2, Mic, Pause, Play, Send, Square, Trash2, Volume2, VolumeX } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { ensureCsrf } from "@/lib/api";
import { transcribeAudio } from "@/lib/ai";
import { cn } from "@/lib/utils";
import { useA } from "@/messages/ai";

type Phase = "idle" | "recording" | "processing" | "review";
type Source = "server" | "browser" | "typed";
const MAX_SECONDS = 60;

// Minimal typing for the (prefixed) Web Speech API.
type Recognition = {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: (() => void) | null; start(): void; stop(): void;
};
function recognitionCtor(): (new () => Recognition) | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

/**
 * Voice input: records with MediaRecorder while drawing a live waveform (AnalyserNode). The transcript comes from
 * the server STT when configured, else from the browser's speech recognition (ar-OM) when available, else the
 * user types it while listening to the recording. The transcript is always editable before it is sent.
 */
export function VoiceInput({ base, serverStt, onSend, disabled }: {
  base: string; serverStt: boolean; onSend: (text: string) => void; disabled?: boolean;
}) {
  const { a, locale } = useA();
  const [phase, setPhase] = React.useState<Phase>("idle");
  const [seconds, setSeconds] = React.useState(0);
  const [text, setText] = React.useState("");
  const [source, setSource] = React.useState<Source>("typed");
  const [error, setError] = React.useState<string | null>(null);
  const [audioUrl, setAudioUrl] = React.useState<string | null>(null);
  const [playing, setPlaying] = React.useState(false);
  const canvas = React.useRef<HTMLCanvasElement>(null);
  const audioEl = React.useRef<HTMLAudioElement>(null);
  const live = React.useRef<{ stream?: MediaStream; rec?: MediaRecorder; ctx?: AudioContext; raf?: number; timer?: number;
    chunks: Blob[]; recog?: Recognition; recogText: string }>({ chunks: [], recogText: "" });

  const cleanup = React.useCallback(() => {
    const l = live.current;
    if (l.raf) cancelAnimationFrame(l.raf);
    if (l.timer) clearInterval(l.timer);
    l.stream?.getTracks().forEach((t) => t.stop());
    l.ctx?.close().catch(() => undefined);
    try { l.recog?.stop(); } catch { /* already stopped */ }
    live.current = { chunks: [], recogText: l.recogText };
  }, []);
  React.useEffect(() => () => { cleanup(); }, [cleanup]);
  React.useEffect(() => () => { if (audioUrl) URL.revokeObjectURL(audioUrl); }, [audioUrl]);

  function draw(analyser: AnalyserNode) {
    const el = canvas.current;
    if (!el) return;
    const g = el.getContext("2d");
    if (!g) return;
    const data = new Uint8Array(analyser.fftSize);
    const color = getComputedStyle(el).color || "#0f766e";
    const loop = () => {
      analyser.getByteTimeDomainData(data);
      const { width: w, height: h } = el;
      g.clearRect(0, 0, w, h);
      const bars = 48;
      const step = Math.floor(data.length / bars);
      g.fillStyle = color;
      for (let i = 0; i < bars; i++) {
        let peak = 0;
        for (let j = 0; j < step; j++) peak = Math.max(peak, Math.abs(data[i * step + j] - 128));
        const bh = Math.max(3, (peak / 128) * h * 1.6);
        const x = (i * w) / bars;
        g.beginPath();
        g.roundRect(x + 1, (h - Math.min(h, bh)) / 2, w / bars - 3, Math.min(h, bh), 2);
        g.fill();
      }
      live.current.raf = requestAnimationFrame(loop);
    };
    loop();
  }

  async function start() {
    setError(null);
    setText("");
    if (audioUrl) { URL.revokeObjectURL(audioUrl); setAudioUrl(null); }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setError(a.voice.unsupported);
      return;
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch {
      setError(a.voice.noMic);
      return;
    }
    const l = live.current;
    l.stream = stream;
    l.chunks = [];
    l.recogText = "";
    const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg", "audio/mp4"].find((m) => MediaRecorder.isTypeSupported?.(m));
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    rec.ondataavailable = (e) => { if (e.data.size) l.chunks.push(e.data); };
    rec.onstop = () => finish(new Blob(l.chunks, { type: rec.mimeType || "audio/webm" }));
    l.rec = rec;
    const ctx = new AudioContext();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    ctx.createMediaStreamSource(stream).connect(analyser);
    l.ctx = ctx;
    // Browser recognition runs alongside the recording when the server has no STT.
    const Ctor = !serverStt ? recognitionCtor() : null;
    if (Ctor) {
      try {
        const r = new Ctor();
        r.lang = locale === "ar" ? "ar-OM" : "en-US";
        r.interimResults = true;
        r.continuous = true;
        r.onresult = (e) => {
          let s = "";
          for (let i = 0; i < e.results.length; i++) s += e.results[i][0].transcript;
          l.recogText = s;
          setText(s);
        };
        r.onerror = () => undefined;
        r.start();
        l.recog = r;
      } catch { /* recognition unavailable: typed fallback */ }
    }
    rec.start(250);
    setSeconds(0);
    setPhase("recording");
    const t0 = Date.now();
    l.timer = window.setInterval(() => {
      const s = Math.floor((Date.now() - t0) / 1000);
      setSeconds(s);
      if (s >= MAX_SECONDS) stop();
    }, 250);
    requestAnimationFrame(() => draw(analyser));
  }

  function stop() {
    const l = live.current;
    if (l.rec && l.rec.state !== "inactive") l.rec.stop();
    if (l.raf) cancelAnimationFrame(l.raf);
    if (l.timer) clearInterval(l.timer);
    try { l.recog?.stop(); } catch { /* noop */ }
  }

  async function finish(blob: Blob) {
    const recogText = live.current.recogText;
    cleanup();
    setAudioUrl(URL.createObjectURL(blob));
    if (serverStt) {
      setPhase("processing");
      try {
        const r = await transcribeAudio(base, blob);
        setText(r.text);
        setSource("server");
      } catch (e) {
        setError((e as { message_for?: (l: "ar" | "en") => string }).message_for?.(locale) ?? a.voice.noStt);
        setSource("typed");
      }
    } else if (recogText.trim()) {
      setText(recogText.trim());
      setSource("browser");
    } else {
      setSource("typed");
      setError(a.voice.noStt);
    }
    setPhase("review");
  }

  function discard() {
    setPhase("idle");
    setText("");
    setError(null);
    if (audioUrl) { URL.revokeObjectURL(audioUrl); setAudioUrl(null); }
  }

  function togglePlay() {
    const el = audioEl.current;
    if (!el) return;
    if (el.paused) { el.play().catch(() => undefined); setPlaying(true); } else { el.pause(); setPlaying(false); }
  }

  if (phase === "idle") {
    return (
      <div className="flex flex-col items-center">
        <Button type="button" variant="soft" size="icon" onClick={start} disabled={disabled} aria-label={a.voice.start} title={a.voice.start} data-testid="mic-start">
          <Mic />
        </Button>
        {error && <p role="alert" className="sr-only">{error}</p>}
      </div>
    );
  }

  return (
    <div className="absolute inset-x-0 bottom-full z-10 mb-2 rounded-2xl border border-border bg-card p-3 shadow-lg" data-testid="voice-panel">
      {phase === "recording" && (
        <div className="flex items-center gap-3">
          <span className="relative flex size-3"><span className="absolute inline-flex size-full animate-ping rounded-full bg-danger opacity-60" /><span className="relative inline-flex size-3 rounded-full bg-danger" /></span>
          <canvas ref={canvas} width={480} height={48} className="h-12 min-w-0 flex-1 text-primary" data-testid="waveform" aria-hidden />
          <bdi className="tabular text-sm text-muted" data-testid="rec-timer">{`0:${String(seconds).padStart(2, "0")}`}</bdi>
          <Button type="button" variant="danger" size="icon" onClick={stop} aria-label={a.voice.stop} data-testid="mic-stop"><Square /></Button>
        </div>
      )}
      {phase === "recording" && <p className="mt-2 text-xs text-muted" aria-live="polite">{recognitionCtor() && !serverStt ? a.voice.listening : a.voice.recording}{text && <span className="ms-2 text-foreground">{text}</span>}</p>}
      {phase === "processing" && <p className="flex items-center gap-2 text-sm text-muted" aria-live="polite"><Loader2 className="size-4 animate-spin" />{a.voice.processing}</p>}
      {phase === "review" && (
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="transcript" className="text-xs font-semibold text-muted">{a.voice.transcript}</label>
            <span className="text-[11px] text-muted">{source === "server" ? a.voice.serverStt : source === "browser" ? a.voice.browserStt : a.voice.typed}</span>
          </div>
          <Textarea id="transcript" value={text} onChange={(e) => setText(e.target.value)} rows={2} dir="auto" data-testid="transcript" maxLength={1000} />
          {error && <p className="text-xs text-warning" role="status">{error}</p>}
          <div className="flex flex-wrap items-center gap-2">
            {audioUrl && (
              <>
                <audio ref={audioEl} src={audioUrl} onEnded={() => setPlaying(false)} className="hidden" />
                <Button type="button" size="sm" variant="secondary" onClick={togglePlay} data-testid="play-recording">{playing ? <Pause /> : <Play />}{a.voice.play}</Button>
              </>
            )}
            <Button type="button" size="sm" variant="ghost" onClick={discard}><Trash2 />{a.voice.discard}</Button>
            <Button type="button" size="sm" className="ms-auto" disabled={!text.trim()} data-testid="transcript-send"
              onClick={() => { onSend(text.trim()); discard(); }}><Send className="rtl:-scale-x-100" />{a.voice.send}</Button>
          </div>
          <p className="text-[11px] text-muted">{a.voice.sttNote}</p>
        </div>
      )}
    </div>
  );
}

/** Reads a reply aloud: server TTS when configured, else the browser's speechSynthesis (Arabic voice if any). */
export function SpeakButton({ text, base, serverTts }: { text: string; base: string; serverTts: boolean }) {
  const { a, locale } = useA();
  const [speaking, setSpeaking] = React.useState(false);
  const audio = React.useRef<HTMLAudioElement | null>(null);
  const supported = serverTts || (typeof window !== "undefined" && "speechSynthesis" in window);
  if (!supported || !text) return null;

  async function toggle() {
    if (speaking) {
      window.speechSynthesis?.cancel();
      audio.current?.pause();
      setSpeaking(false);
      return;
    }
    setSpeaking(true);
    if (serverTts) {
      try {
        const res = await fetch(`/api/v1${base}/ai/voice/speak`, {
          method: "POST", credentials: "same-origin",
          headers: { "content-type": "application/json", "x-csrf-token": await ensureCsrf() },
          body: JSON.stringify({ text: text.slice(0, 1000) }),
        });
        if (res.ok) {
          const url = URL.createObjectURL(await res.blob());
          audio.current = new Audio(url);
          audio.current.onended = () => { setSpeaking(false); URL.revokeObjectURL(url); };
          await audio.current.play();
          return;
        }
      } catch { /* fall back to the browser voice */ }
    }
    const u = new SpeechSynthesisUtterance(text);
    u.lang = locale === "ar" ? "ar-SA" : "en-US";
    const voices = window.speechSynthesis.getVoices();
    const v = voices.find((x) => x.lang.toLowerCase().startsWith("ar-om")) ?? voices.find((x) => x.lang.toLowerCase().startsWith(locale));
    if (v) u.voice = v;
    u.onend = () => setSpeaking(false);
    u.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(u);
  }

  return (
    <button type="button" onClick={toggle} className={cn("inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs text-muted hover:bg-muted-bg", speaking && "text-primary")}
      aria-label={speaking ? a.voice.stopSpeak : a.voice.speak} data-testid="speak">
      {speaking ? <VolumeX className="size-3.5" /> : <Volume2 className="size-3.5" />}{speaking ? a.voice.stopSpeak : a.voice.speak}
    </button>
  );
}
