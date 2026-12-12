#!/usr/bin/env python3
"""CLI call simulator — drive a full voice-agent call from the terminal.

Usage:
    python scripts/test_call.py                      # interactive
    python scripts/test_call.py --scripted           # run the flagship demo scenario
    python scripts/test_call.py --url http://127.0.0.1:8000

It talks to the running backend's WebSocket endpoint, so it exercises the same
STT → conversation engine → TTS path the phone pipeline uses.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import re
import sys
import urllib.request
import wave
from io import BytesIO
from pathlib import Path

try:
    import websockets
except ImportError:
    sys.exit("Install websockets: pip install websockets")

SCRIPTED = [
    "എന്റെ വീട്ടിൽ ഇന്നലെ രാത്രി മുതൽ കറണ്ട് ഇല്ല.",
    "1180077712345",
    "തലശ്ശേരി, എല്ലാ വീടുകളിലും കറണ്ട് ഇല്ല",
    "അതെ",
]


def start_call(base: str) -> dict:
    req = urllib.request.Request(
        f"{base}/api/v1/conversation/calls",
        data=json.dumps({"caller_number": "+919999000011"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    return json.load(urllib.request.urlopen(req, timeout=15))


def save_wav(data: bytes, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with wave.open(BytesIO(data)) as src:
            path.write_bytes(data)
    except wave.Error:
        path.write_bytes(data)


async def run(base: str, scripted: bool, out_dir: Path) -> int:
    call = start_call(base)
    ref = call["call_reference"]
    ws_url = base.replace("http://", "ws://").replace("https://", "wss://")
    print(f"\n☎  Call reference: {ref}")
    print(f"🤖 Agent: {call['greeting']}\n")

    async with websockets.connect(f"{ws_url}/api/v1/conversation/ws/{ref}") as ws:
        ready = json.loads(await ws.recv())
        p = ready["providers"]
        print(f"   providers → stt={p['stt']} tts={p['tts']} llm={p['llm']}")
        if "MOCK" in (p["stt"] + p["tts"] + p["llm"]):
            print("   ⚠  MOCK mode: no SARVAM_API_KEY. Audio is a test tone, STT is scripted.\n")
        else:
            print("   ✅ LIVE Sarvam providers\n")

        turns = list(SCRIPTED) if scripted else None
        i = 0
        pending_otp = None
        while True:
            if pending_otp is not None:
                text = pending_otp
                pending_otp = None
            elif turns is not None:
                if i >= len(turns):
                    break
                text = turns[i]
                i += 1
            else:
                try:
                    text = input("👤 You: ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if text.lower() in {"exit", "quit", "bye"}:
                    break
            print(f"👤 You: {text}")
            await ws.send(json.dumps({"type": "text", "text": text}))
            reply = json.loads(await ws.recv())
            print(f"🤖 Agent [{reply['state']}]: {reply['text']}")
            # In DEV console OTP mode the code is spoken back ("OTP കോഡ് 123456").
            m = re.search(r"\b(\d{6})\b", reply["text"])
            if m and ("ഒടിപി" in reply["text"] or "OTP" in reply["text"] or "demo" in reply["text"].lower()):
                pending_otp = m.group(1)
                print(f"   (using demo OTP {pending_otp})")
            print(f"   latency: {reply['latency_ms']}")
            audio = base64.b64decode(reply.get("audio_base64") or "")
            if audio:
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / f"reply_{i:02d}.wav").write_bytes(audio)
            if reply["state"] == "end_call":
                break

        await ws.send(json.dumps({"type": "end"}))
        print("\n📴 Call ended. Audio saved to", out_dir)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--scripted", action="store_true", help="run the demo scenario non-interactively")
    ap.add_argument("--out", default="audio_out")
    args = ap.parse_args()
    return asyncio.run(run(args.url.rstrip("/"), args.scripted, Path(args.out)))


if __name__ == "__main__":
    raise SystemExit(main())
