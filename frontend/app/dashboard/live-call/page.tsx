"use client";

import clsx from "clsx";
import {
  AlertTriangle, Bot, Info, Mic, MicOff, PhoneCall, PhoneOff, Send, User,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { useVoiceCall, type Turn } from "@/hooks/useVoiceCall";
import { api } from "@/lib/api";

const QUICK_SCRIPTS = [
  { label: "Power failure (ML)", text: "എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല." },
  { label: "Consumer number", text: "1180077712345" },
  { label: "Location + scope", text: "തലശ്ശേരി, എല്ലാ വീടുകളിലും കറണ്ട് ഇല്ല" },
  { label: "Confirm", text: "അതെ" },
  { label: "Bill enquiry (EN)", text: "I want to know my bill amount for consumer number 1150012345678" },
  { label: "Complaint status", text: "What is the status of KSEB-260101-000001" },
];

export default function LiveCallPage() {
  const call = useVoiceCall();
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);

  // Text mode: reuse the same REST conversation endpoint for typed testing.
  const [textSession, setTextSession] = useState<string | null>(null);
  const [textTurns, setTextTurns] = useState<Turn[]>([]);
  const log = [...call.turns, ...textTurns];

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight, behavior: "smooth" });
  }, [log.length]);

  async function sendText() {
    const message = text.trim();
    if (!message || sending) return;
    setSending(true);
    try {
      let session = textSession;
      if (!session) {
        const started = await api.startCall("+919999000012");
        session = started.call_reference;
        setTextSession(session);
      }
      const res = await fetch(`/api/backend/conversation/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, session_reference: session }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail ?? "Chat failed");
      setTextTurns((prev) => [
        ...prev,
        { role: "user", text: message, at: Date.now() },
        { role: "agent", text: body.reply, state: body.state, latency: body.latency_ms, at: Date.now() },
      ]);
      setText("");
    } catch (err) {
      alert(err instanceof Error ? err.message : "Chat failed");
    } finally {
      setSending(false);
    }
  }

  const providerBadges = call.providers
    ? Object.entries(call.providers).map(([k, v]) => {
        const mock = String(v).includes("MOCK") || v === "mock";
        return (
          <span
            key={k}
            className={clsx(
              "badge ring-1 ring-inset",
              mock
                ? "bg-amber-50 text-amber-700 ring-amber-200"
                : "bg-emerald-50 text-emerald-700 ring-emerald-200",
            )}
          >
            {k}: {v}
          </span>
        );
      })
    : null;

  return (
    <div className="space-y-4">
      <div className="card p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Live call simulator</h2>
            <p className="text-xs text-slate-500">
              Speak into your microphone — audio is streamed to the real STT → agent → TTS pipeline.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">{providerBadges}</div>
        </div>
        {call.providers && (
          <div className="mt-3 flex items-start gap-2 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
            <p>
              MOCK providers do not speak real speech. Mock TTS returns a test tone and mock STT is
              scripted, so type messages below for a full dialogue test. Add{" "}
              <code className="rounded bg-white px-1">SARVAM_API_KEY</code> for genuine
              Malayalam/English speech.
            </p>
          </div>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card flex h-[540px] flex-col lg:col-span-2">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <div className="flex items-center gap-2 text-sm font-medium text-slate-700">
              <PhoneCall className="h-4 w-4 text-brand-600" />
              {call.callReference ?? "No active call"}
            </div>
            <span className={clsx("badge ring-1 ring-inset", {
              "bg-slate-100 text-slate-600 ring-slate-200": call.phase === "idle",
              "bg-amber-50 text-amber-700 ring-amber-200": call.phase === "connecting",
              "bg-emerald-50 text-emerald-700 ring-emerald-200": call.phase === "connected",
              "bg-red-50 text-red-700 ring-red-200": call.phase === "error",
            })}>
              {call.phase} · {call.state}
            </span>
          </div>

          <div ref={logRef} className="flex-1 space-y-3 overflow-y-auto p-4">
            {log.length === 0 && (
              <div className="flex h-full flex-col items-center justify-center gap-2 text-center text-slate-400">
                <Bot className="h-8 w-8" />
                <p className="text-sm">Start a call to begin the conversation.</p>
              </div>
            )}
            {log.map((t, i) => (
              <div
                key={i}
                className={clsx("flex gap-2.5", t.role === "user" ? "flex-row-reverse" : "flex-row")}
              >
                <div className={clsx("mt-0.5 rounded-full p-1.5", {
                  "bg-brand-100 text-brand-700": t.role === "user",
                  "bg-slate-100 text-slate-600": t.role === "agent",
                  "bg-red-100 text-red-600": t.role === "system",
                })}>
                  {t.role === "user" ? <User className="h-3.5 w-3.5" /> : <Bot className="h-3.5 w-3.5" />}
                </div>
                <div className={clsx("max-w-[80%] rounded-xl px-3 py-2 text-sm", {
                  "bg-brand-600 text-white": t.role === "user",
                  "bg-slate-100 text-slate-800": t.role === "agent",
                  "bg-red-50 text-red-700": t.role === "system",
                })}>
                  <p className="whitespace-pre-wrap font-malayalam">{t.text}</p>
                  <div className="mt-1 flex flex-wrap gap-2 text-[10px] opacity-70">
                    {t.state && <span>state: {t.state}</span>}
                    {t.latency && Object.entries(t.latency).map(([k, v]) => (
                      <span key={k}>{k}: {Math.round(Number(v))}ms</span>
                    ))}
                  </div>
                </div>
              </div>
            ))}
          </div>

          <div className="border-t border-slate-200 p-3">
            <div className="flex items-center gap-2">
              {call.phase !== "connected" ? (
                <button type="button" className="btn-primary flex-1" onClick={call.startCall}>
                  <PhoneCall className="h-4 w-4" /> Start call
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    className={clsx("btn flex-1", call.listening ? "bg-red-600 text-white" : "bg-slate-900 text-white")}
                    onClick={call.listening ? call.stopListening : call.startListening}
                    disabled={call.speaking}
                  >
                    {call.listening ? <><MicOff className="h-4 w-4" /> Stop & send</> : <><Mic className="h-4 w-4" /> Hold to speak</>}
                  </button>
                  <button type="button" className="btn-danger" onClick={call.endCall}>
                    <PhoneOff className="h-4 w-4" /> End
                  </button>
                </>
              )}
            </div>
            {call.error && (
              <p className="mt-2 flex items-start gap-1.5 text-xs text-red-600">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {call.error}
              </p>
            )}
          </div>
        </div>

        <div className="card flex h-[540px] flex-col p-4">
          <h3 className="text-sm font-semibold text-slate-900">Typed test mode</h3>
          <p className="mt-1 text-xs text-slate-500">
            Fastest way to validate the dialogue logic without a microphone.
          </p>

          <div className="mt-3 flex flex-wrap gap-1.5">
            {QUICK_SCRIPTS.map((q) => (
              <button key={q.label} type="button" onClick={() => setText(q.text)}
                className="rounded-full border border-slate-200 px-2.5 py-1 text-[11px] text-slate-600 hover:bg-slate-50">
                {q.label}
              </button>
            ))}
          </div>

          <textarea
            className="input mt-3 min-h-[92px] flex-1 resize-none"
            placeholder="Type what the caller would say…"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void sendText();
              }
            }}
          />
          <button type="button" className="btn-primary mt-2 w-full" onClick={sendText} disabled={sending || !text.trim()}>
            <Send className="h-4 w-4" /> {sending ? "Sending…" : "Send message"}
          </button>
          {textSession && (
            <p className="mt-2 truncate font-mono text-[10px] text-slate-400">session: {textSession}</p>
          )}
        </div>
      </div>
    </div>
  );
}
