"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";

export interface Turn {
  role: "user" | "agent" | "system";
  text: string;
  state?: string;
  latency?: Record<string, number>;
  provider?: string;
  at: number;
}

export type CallPhase = "idle" | "connecting" | "connected" | "error";

/**
 * Live voice call hook.
 *
 * Audio path (all browser-native, no client-side API keys):
 *   mic → MediaRecorder(webm/opus, 1s chunks) → base64 → backend WS
 *   backend WS → STT → conversation engine → TTS → base64 WAV → <audio> playback
 *
 * The backend WS URL is same-origin so it works through the preview proxy.
 */
export function useVoiceCall() {
  const [phase, setPhase] = useState<CallPhase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [providers, setProviders] = useState<Record<string, string> | null>(null);
  const [callReference, setCallReference] = useState<string | null>(null);
  const [state, setState] = useState<string>("initial");
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const audioQueueRef = useRef<string[]>([]);
  const playingRef = useRef(false);
  const shouldReconnectRef = useRef(false);

  const playNextInQueue = useCallback(async () => {
    if (playingRef.current) return;
    const next = audioQueueRef.current.shift();
    if (!next) {
      setSpeaking(false);
      return;
    }
    playingRef.current = true;
    setSpeaking(true);
    try {
      // Browsers only allow audio playback after a user gesture; startCall()
      // runs inside the click handler so this is unlocked already.
      const audio = new Audio(`data:audio/wav;base64,${next}`);
      audioRef.current = audio;
      await audio.play();
      await new Promise<void>((resolve) => {
        audio.onended = () => resolve();
        audio.onerror = () => resolve();
      });
    } catch {
      /* Autoplay may be blocked until first interaction. */
    } finally {
      playingRef.current = false;
      setSpeaking(false);
      void playNextInQueue();
    }
  }, []);

  const enqueueAudio = useCallback(
    (base64: string) => {
      audioQueueRef.current.push(base64);
      void playNextInQueue();
    },
    [playNextInQueue],
  );

  const connectWs = useCallback(
    (reference: string) => {
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      const ws = new WebSocket(
        `${proto}//${window.location.host}/api/backend/conversation/ws/${reference}`,
      );
      wsRef.current = ws;

      ws.onopen = () => setPhase("connected");

      ws.onmessage = (event) => {
        let msg: Record<string, unknown>;
        try {
          msg = JSON.parse(event.data as string);
        } catch {
          return;
        }
        const type = msg.type as string;
        if (type === "ready") {
          setProviders(msg.providers as Record<string, string>);
          setState((msg.state as string) ?? "initial");
        } else if (type === "transcript") {
          setTurns((t) => [
            ...t,
            { role: "user", text: (msg.text as string) ?? "", at: Date.now(), provider: msg.provider as string },
          ]);
        } else if (type === "reply") {
          setTurns((t) => [
            ...t,
            {
              role: "agent",
              text: (msg.text as string) ?? "",
              state: msg.state as string,
              latency: msg.latency_ms as Record<string, number>,
              provider: msg.provider as string,
              at: Date.now(),
            },
          ]);
          setState((msg.state as string) ?? "initial");
          if (msg.audio_base64) enqueueAudio(msg.audio_base64 as string);
        } else if (type === "error") {
          setTurns((t) => [...t, { role: "system", text: `Error: ${msg.detail}`, at: Date.now() }]);
        } else if (type === "ended") {
          setPhase("idle");
        }
      };

      ws.onerror = () => {
        setError("Live connection failed. Is the backend running?");
        setPhase("error");
      };

      ws.onclose = () => {
        if (shouldReconnectRef.current) return;
        setPhase((p) => (p === "error" ? p : "idle"));
        setListening(false);
      };
    },
    [enqueueAudio],
  );

  const startCall = useCallback(async () => {
    setError(null);
    setTurns([]);
    setPhase("connecting");
    shouldReconnectRef.current = true;
    try {
      // Ask for the mic inside the click handler (needed for autoplay + permission).
      streamRef.current = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      });
      const started = await api.startCall("+919999000011");
      setCallReference(started.call_reference);
      setTurns([
        { role: "agent", text: started.greeting, at: Date.now(), provider: "greeting" },
      ]);
      connectWs(started.call_reference);
      // Greeting is displayed from REST response; audio comes with the WS loop.
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not start the call (microphone permission denied?)",
      );
      setPhase("error");
      shouldReconnectRef.current = false;
    }
  }, [connectWs]);

  const startListening = useCallback(() => {
    if (!streamRef.current || !wsRef.current) return;
    const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
      ? "audio/webm;codecs=opus"
      : MediaRecorder.isTypeSupported("audio/webm")
        ? "audio/webm"
        : "";
    const recorder = new MediaRecorder(streamRef.current, mime ? { mimeType: mime } : undefined);
    const chunks: Blob[] = [];

    recorder.ondataavailable = (e) => {
      if (e.data.size > 0) chunks.push(e.data);
    };

    recorder.onstop = () => {
      const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
      const reader = new FileReader();
      reader.onloadend = () => {
        const dataUrl = reader.result as string;
        const base64 = dataUrl.split(",")[1] ?? "";
        if (base64 && wsRef.current?.readyState === WebSocket.OPEN) {
          wsRef.current.send(JSON.stringify({ type: "audio", audio_base64: base64, mime: blob.type }));
        }
      };
      reader.readAsDataURL(blob);
    };

    mediaRecorderRef.current = recorder;
    recorder.start();
    setListening(true);
    // Push-to-talk: the caller stops recording by clicking again (or auto-stop).
    window.setTimeout(() => {
      if (recorder.state === "recording") {
        recorder.stop();
        setListening(false);
      }
    }, 8000);
  }, []);

  const stopListening = useCallback(() => {
    const rec = mediaRecorderRef.current;
    if (rec && rec.state === "recording") {
      rec.stop();
    }
    setListening(false);
  }, []);

  const endCall = useCallback(async () => {
    shouldReconnectRef.current = false;
    try {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: "end" }));
      }
    } catch {
      /* ignore */
    }
    wsRef.current?.close();
    wsRef.current = null;
    mediaRecorderRef.current?.stop();
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    audioQueueRef.current = [];
    audioRef.current?.pause();
    if (callReference) {
      try {
        await api.endCall(callReference);
      } catch {
        /* session may already be closed */
      }
    }
    setPhase("idle");
    setListening(false);
  }, [callReference]);

  useEffect(() => {
    return () => {
      mediaRecorderRef.current?.stop();
      streamRef.current?.getTracks().forEach((t) => t.stop());
      wsRef.current?.close();
    };
  }, []);

  return {
    phase, error, turns, providers, callReference, state, listening, speaking,
    startCall, startListening, stopListening, endCall,
  };
}
