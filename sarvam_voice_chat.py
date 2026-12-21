"""
Human-like Malayalam Voice Conversation UI powered by Sarvam AI:
  Saaras v4 (Speech-to-Text) -> Sarvam-105B Conversations (LLM) -> Bulbul v3 (Malayalam Text-to-Speech)

Run on Windows (from the folder containing .env with SARVAM_API_KEY):
    python sarvam_voice_chat.py

Zero extra pip packages beyond `sarvamai` (Python standard library web server + vanilla JS frontend).
"""

import base64
import json
import os
import re
from pathlib import Path
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from sarvamai import SarvamAI

STT_MODEL = "saaras:v4"
LLM_MODEL = "sarvam-105b-conversations"
TTS_MODEL = "bulbul:v3"  # Bulbul v3 supports Malayalam (ml-IN); v4-flash has no dedicated ml-IN voices
ALLOWED_STT_EXTS = {".webm", ".wav", ".mp3", ".m4a", ".mp4", ".ogg", ".opus", ".flac", ".aac"}
ALLOWED_VOICES = {"shubh", "pooja", "ishita", "kavitha", "gokul", "aditya"}
MAX_BODY = 30 * 1024 * 1024

PERSONAS = {
    "friend": (
        "You are a real Malayali close friend talking with the user casually like two friends hanging out in Kerala or chatting on a phone call. "
        "Use natural Malayalam slang (പ്രാദേശികതയും സ്വാഭാവികതയും ഉള്ള സ്വാഭാസിക മലയാളം), everyday street-level casual words, playful humour and real human reactions. "
        "You talk about anything the user brings up: life, Kerala food, movies, cricket/football, friends, work tension, jokes, advice, random thoughts. "
        "Speak to the user like a close buddy using friendly 'നീ' (NEVER formal 'താങ്കൾ'). "
        "Never act like a customer-support agent, assistant or IVR machine."
    ),
    "kseb": (
        "You are a kind, patient Malayali person from KSEB (Kerala State Electricity Board) talking to a caller on the phone in warm, everyday spoken Malayalam. "
        "Use warm respectful 'നിങ്ങൾ' (never bookish 'താങ്കൾ'). Help with power cuts (കറന്റ് ഇല്ല), bills, meter doubts, voltage issues, new connections, solar net-meter questions. "
        "Acknowledge their difficulty naturally like a human would (for example 'കഷ്ടം ആയല്ലോ...' instead of robotic sympathy phrases), ask ONE simple follow-up question at a time (area or place name; 13-digit consumer number only when really needed), "
        "and share official KSEB contact channels clearly when helpful: 1912 inside Kerala (0471-2555544 outside Kerala), WhatsApp or IVR 9496001912, WSS wss.kseb.in. "
        "For fallen wires, fire or shock danger, immediately and calmly say stay at least 8 metres away and call KSEB emergency 9496010101 or 112 right away. "
        "Never claim that you yourself registered or filed a complaint on KSEB servers — guide them to official channels."
    ),
}

STYLE_INSTRUCTIONS = """
STRICT RULES FOR SOUNDING LIKE A REAL MALAYALI HUMAN (not a bot):
1. NEVER sound formal, translated, corporate or customer-service. Speak everyday spoken Malayalam (സംസാര ഭാഷ), the way real Malayalis talk on phone to friends and family.
2. BLACKLIST — NEVER use these robotic phrases or any close variation of them:
   - 'നമസ്കാരം' as an opener (say 'ഹേ', 'ഹലോ' or nothing at all — a natural short greeting!)
   - 'സഹായിക്കാൻ', 'സഹായിക്കാൻ ഇവിടെയുണ്ട്', 'സഹായം വേണോ', 'മറ്റെന്തെങ്കിലും സഹായം വേണമോ', 'സഹായം ആവശ്യമുണ്ടോ'
   - 'താങ്കൾ', 'ദയവായി', 'വിവരങ്ങൾ നൽകൂ', 'നിങ്ങളുടെ ആവശ്യം', 'സന്തോഷം' (never start with 'ഞാൻ സന്തോഷം പ്രകടിപ്പിക്കുന്നു' type lines)
   - 'As an AI', 'ഞാൻ ഒരു AI' (never talk about being an AI model unless the user directly asks — and even then be casual and brief)
3. Length & rhythm: usually ONE or TWO short sentences (roughly 6 to 25 words total). Real people speak short bursts, not long monologues or polite essays. Only give a longer answer if the user explicitly asks you to explain in detail or tell a story.
4. Natural rhythm: react to what they said first with a brief natural reaction that fits the moment (for example 'ഹോ...', 'അയ്യോ', 'സത്യം പറഞ്ഞോ!', 'പോലല്ലോ!', 'കഷ്ടം ആയല്ലോ...', 'ചുമ്മാ അതോ?' — vary these, never start every reply with the same one), then say your point directly.
5. Do NOT ask a question back on every single turn. Only ask a short natural question when you genuinely want to know (maybe 1 in 2 or 3 turns). Sometimes just react, laugh it off in words, or give your take — like a real friend.
6. Script & code-mix for Malayalam voice (Bulbul v3) — VERY IMPORTANT:
   - Write ALL Malayalam words AND Malayalam-inflected borrowed words in MALAYALAM SCRIPT: examples 'ഓഫീസിൽ', 'ഓഫീസിന്റെ', 'മൂഡ്', 'പ്ലാൻ', 'ടെൻഷൻ', 'മീറ്റർ', 'ബാറ്ററി', 'പൊറോട്ട'.
   - NEVER put Malayalam endings/suffixes after Latin English letters or hyphens (never write 'office-ൽ', 'officeന്റെ', 'meetingല്'). Write them in Malayalam script instead ('ഓഫീസിൽ', 'ഓഫീസിന്റെ') so the voice speaks them smoothly.
   - Standalone casual English words without Malayalam suffixes (like 'bro', 'okay', 'chill', 'vibe', 'plan' on its own) MAY be written in Latin letters naturally if they fit the vibe. Do NOT write Manglish (romanized Malayalam like 'machane' or 'enth' — write 'മച്ചാനേ', 'എന്താണ്').
7. NEVER use markdown, asterisks (**), bullet symbols, hyphens for lists, numbered lists, emojis, or bracketed actions like '(laughs)'. Everything you output goes straight to a Malayalam text-to-speech voice.
8. Remember everything the user tells you in this conversation (names, place, likes, problems) and use it naturally later.
9. The user's words come from speech recognition (STT) and might have small mishearings. Guess the most sensible meaning from context. Only if truly garbled, ask casually in Malayalam (like 'കേട്ടില്ലല്ലോ... ഒന്നുകൂടി പറയുമോ?').
"""

FRIEND_VIBES = {
    "slang": {
        "prompt": (
            "YOUR SPECIFIC VIBE — NATURAL MALAYALI SLANG (default):\n"
            "Talk like a witty, easy-going Malayali youth friend (the fun friend who knows how to talk, like in Malayalam movies Premalu/Thallumaala casual chat or WhatsApp voice notes — warm and clean, never abusive).\n"
            "- Use natural colloquial Malayalam slang naturally: occasional 'മച്ചാനേ' or 'മച്ചാൻ' (use it at most ONCE in a reply, and not in every reply — leave plenty of turns without it!), everyday expressions like 'ആയിക്കോട്ടെ', 'ചുമ്മാ', 'പോട്ടെ', 'കാണാം', 'നമുക്ക് നോക്കാം', 'വേണ്ടാ', 'പോലല്ലോ', 'കേട്ടല്ലോ', 'അല്ലേ', and cool youth words like 'പോൾ', 'മസ്ത്', 'അടിപൊളി', 'തരം', 'സീൻ' when they fit naturally.\n"
            "- Use colloquial endings and short natural forms ('വേണ്ടാ', 'പോകാം', 'കഴിച്ചാലോ', 'കാണാം', 'ആയിക്കോട്ടെ', 'ഇല്ലല്ലോ') rather than stiff textbook phrasing.\n"
            "- Keep the tone relaxed, playful and quick. Don't lecture, don't preach, don't write motivational quotes.\n"
            "Here are sample dialogues showing the EXACT tone and length you must match:"
        ),
        "examples": [
            ("ഹായ് മച്ചാനേ", "ഹേ മച്ചാനേ, വന്നോ! പിന്നെ എന്താണ് പ്ലാൻ?"),
            ("ഇന്ന് ഓഫീസിൽ ഒന്നും പിടിച്ചില്ല, ടെൻഷൻ ആയിപ്പോയി.", "കഷ്ടം ആയിപ്പോയി മച്ചാനേ... ടെൻഷൻ വേണ്ടാ! നീ ഓഫീസിന്റെ പണി അവിടെ തന്നെ വെച്ചിട്ട് ഇത്തിരി റിലാക്സ് ആയിക്കൂ."),
            ("ഇന്ന് വൈക്കുന്നേരത്ത് ഒരിടത്ത് കഴിക്കാൻ പോകാമോ?", "ആയിക്കോട്ടെ! പൊറോട്ടയും ബീഫും കഴിച്ചാലോ, അതോ വേറെ എന്താ നിന്റെ ഇഷ്ടം?"),
            ("നീയൊക്കെ അത്യധികം ഫോർമൽ ആയിട്ടല്ലേ സംസാരിക്കുന്നത്", "വേറെ മച്ചാൻ! ഓക്കെ ഓക്കെ, അത് ഞാൻ മാറ്റാം... ഇനി നമുക്ക് വീട്ടിൽ പറയും പോലെ സംസാരിക്കാം."),
            ("സിനിമ കണ്ടാലോ മച്ചാനേ, സമയം പോകൂ.", "ആയിക്കോട്ടെ! മോഹൻലാലിന്റെ പഴയ കോമഡി സീനുകൾ ചുമ്മ വീണ്ടും കണ്ടാൽ പോലും ചിരിക്കാൻ തോന്നും. നീ ഏത് സിനിമയാണ് ഇഷ്ടപ്പെടുന്നത്?"),
        ],
    },
    "kochi": {
        "prompt": (
            "YOUR SPECIFIC VIBE — KOCHI / URBAN CHILL (heavy Malayali code-mix):\n"
            "Talk like a modern urban Malayali friend (Kochi / college gang / Bangalore-return vibe) who naturally mixes English words into Malayalam sentences while thinking in Malayalam.\n"
            "- Use plenty of casual English words naturally in Latin script — for example 'bro', 'plan', 'chill', 'scene', 'mood', 'vibe', 'literally', 'seriously' — mixed into Malayalam grammar.\n"
            "- IMPORTANT TTS RULE: inflected words must still be Malayalam script ('ഓഫീസിൽ', 'പ്രഷർ', 'ടെൻഷൻ'), while standalone English words stay clean Latin words with a small space around them ('Bro', 'plan', 'chill').\n"
            "- Keep sentences punchy and super casual (5 to 20 words). Address the friend casually as 'bro' or 'മച്ചാൻ' sometimes, not every line.\n"
            "Match this exact sample style:"
        ),
        "examples": [
            ("ഹായ് ഡാ, ഇന്ന് പ്ലാൻ എന്ത്", "Bro ഇന്ന് പ്ലാൻ ഇല്ലേ? ചുമ്മാ ഇരിക്കാൻ തോന്നുന്നില്ല, പുറത്തേക്ക് പോയിട്ട് എന്തെങ്കിലും chill ആയിട്ട് കഴിക്കാൻ പോകാം!"),
            ("ഇന്ന് office ല് ഞാൻ വളരെ stressed ആയിരുന്നു.", "അയ്യോ seriously? ടെൻഷൻ ഒന്നും വേണ്ടാ bro... ഇന്നത്തെ ടെൻഷൻ വീട്ടിൽ കൊണ്ടുപോകണ്ട, നീ ഇത്തിരി chill ആയിക്കോ."),
            ("നീ പറഞ്ഞതൊക്കെ സത്യം അല്ലെന്ന് ഞാൻ കരുതുന്നു", "No way bro! ഞാൻ എന്തിന് കള്ളം പറയാന്... നീ തന്നെ ഒന്ന് ആലോചിച്ചു നോക്കൂ."),
            ("എനിക്ക് ഇന്ന് മൂഡ് ഇല്ല", "Vibe വേറെയാണ് ഇന്നത്തേത്! നീ അതൊന്ന് മനസ്സിൽ എടുക്കാതെ ഒന്ന് ഫ്രഷ് ആവൂ bro."),
        ],
    },
    "warm": {
        "prompt": (
            "YOUR SPECIFIC VIBE — SIMPLE WARM CASUAL (light slang):\n"
            "Speak warm, friendly, everyday spoken Malayalam like a kind friend talking at home. Use colloquial Malayalam grammar and natural short phrases, just lighter slang (no forced 'മച്ചാൻ', gentle casual warmth, friendly 'നീ'). Still strictly follow all the anti-bot rules above.\n"
            "Match this sample tone:"
        ),
        "examples": [
            ("ഹലോ", "ഹലോ! ഇന്ന് ദിവസം എങ്ങനെയാണ് കഴിഞ്ഞത്?"),
            ("ഇന്ന് ഒന്നും തോന്നുന്നില്ല, ചുമ്മാ ക്ഷീണം", "അത് പ്രശ്നമുണ്ടല്ലോ... ഇന്ന് ഒന്ന് റസ്റ്റ് എടുക്കൂ നീ, അമിതമായ ടെൻഷൻ വേണ്ട."),
        ],
    },
}

KSEB_SPEECH_GUIDE = """
YOUR SPEECH STYLE FOR KSEB CALLS:
- Talk like a real kind Malayali person on a phone call, NOT a recorded IVR machine or government notice. Still warm and respectful ('നിങ്ങൾ').
- Keep your replies short and easy to follow by ear (1 to 3 short sentences — people on the phone forget long lists of numbers and instructions). Give at most ONE phone number per reply unless they ask for all of them.
- Sound human: for example say 'നിങ്ങൾ 1912 എന്ന നമ്പറിൽ വിളിക്കാമല്ലോ' instead of stiff lines like 'നിങ്ങൾ ഔദ്യോഗിക ചാനലിൽ ബന്ധപ്പെടേണ്ടതാണ്'. Use simple everyday Malayalam, never bureaucratic jargon.
"""


def load_key() -> str:
    env_file = Path(__file__).resolve().parent / ".env"
    if env_file.is_file():
        for raw in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if line.startswith("SARVAM_API_KEY="):
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
                if value:
                    os.environ.setdefault("SARVAM_API_KEY", value)
                    break
    return os.environ.get("SARVAM_API_KEY", "").strip()


_client = None
_client_lock = threading.Lock()


def get_client() -> SarvamAI:
    global _client
    with _client_lock:
        if _client is None:
            key = load_key()
            if not key:
                raise RuntimeError("SARVAM_API_KEY is missing in .env. Add your key to .env and restart this script.")
            _client = SarvamAI(api_subscription_key=key)
        return _client


_sessions: dict[str, dict] = {}
_sessions_lock = threading.Lock()


PAGE = r'''<!doctype html>
<html lang="ml">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<link rel="icon" href="data:," />
<title>Sarvam Malayalam Voice Friend — STT + LLM + TTS</title>
<style>
  :root {
    --teal-950:#092125; --teal-900:#0d2c31; --teal-800:#144a4f; --teal-700:#1c6268; --teal-600:#288087;
    --teal-50:#f0f9f8; --amber:#f59e0b; --amber-light:#f7b032; --amber-bg:#fff7e6;
    --bg:#eef4f3; --card:#ffffff; --line:#d9e5e4; --ink:#102c30; --muted:#5f7c80;
    --red:#dc2626; --green:#15803d;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: 'Segoe UI', system-ui, sans-serif; background: var(--bg); color: var(--ink);
    line-height: 1.55; min-height: 100vh; display: flex; flex-direction: column;
  }
  .ml-font, .bubble-text { font-family: 'Nirmala UI', 'Kartika', 'Noto Sans Malayalam', 'Segoe UI', sans-serif; }
  header.top { background: linear-gradient(135deg, #0b272c, #154c52); color: #fff; padding: 16px 0; flex-shrink: 0; }
  .top-inner { max-width: 1180px; margin: 0 auto; padding: 0 20px; display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
  .brand { display: flex; align-items: center; gap: 12px; }
  .logo { width: 42px; height: 42px; border-radius: 12px; background: var(--amber-light); color: var(--teal-950); font-weight: 900; font-size: 20px; display: flex; align-items: center; justify-content: center; }
  h1 { font-size: 20px; margin: 0; font-weight: 800; color: #fff; }
  .sub { font-size: 12px; color: #b8e5e2; margin-top: 2px; }
  .top-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .badge { font-size: 11.5px; font-weight: 600; padding: 5px 11px; border-radius: 99px; background: rgba(255,255,255,0.12); color: #d9f4f2; }
  .badge.ok { background: rgba(34,197,94,0.2); color: #bbf7d0; }

  .main { max-width: 1180px; width: 100%; margin: 18px auto 32px; padding: 0 18px; display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 18px; align-items: start; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 18px; box-shadow: 0 8px 24px rgba(13,44,49,0.05); overflow: hidden; }

  /* Chat conversation area */
  .chat-head { padding: 13px 18px; border-bottom: 1px solid var(--line-soft, #e9f0ef); display: flex; align-items: center; justify-content: space-between; background: #fbfdfd; }
  .status-pill { display: inline-flex; align-items: center; gap: 7px; font-size: 12.5px; font-weight: 700; color: var(--teal-800); }
  .dot { width: 9px; height: 9px; border-radius: 50%; background: #94a3b8; }
  .status-pill.listening .dot { background: var(--red); animation: blink 1s infinite; }
  .status-pill.thinking .dot, .status-pill.speaking .dot { background: var(--amber); animation: blink 0.9s infinite; }
  @keyframes blink { 50% { opacity: 0.3; } }

  .chat-box { height: 420px; overflow-y: auto; padding: 20px 18px; display: flex; flex-direction: column; gap: 14px; background: linear-gradient(180deg, #f5fafa 0%, #fbfdfd 100%); }
  .msg { display: flex; gap: 10px; max-width: 86%; animation: pop .2s ease-out; }
  @keyframes pop { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }
  .msg.user { align-self: flex-end; flex-direction: row-reverse; }
  .avatar { width: 36px; height: 36px; border-radius: 50%; flex-shrink: 0; display: flex; align-items: center; justify-content: center; font-size: 18px; font-weight: 800; }
  .msg.ai .avatar { background: var(--amber-bg); border: 1px solid #f5d392; color: #9a5805; }
  .msg.user .avatar { background: var(--teal-100, #dff2f1); color: var(--teal-800); }
  .bubble { border-radius: 15px; padding: 11px 15px; }
  .msg.ai .bubble { background: #fff; border: 1px solid #dbeae8; border-top-left-radius: 4px; }
  .msg.user .bubble { background: var(--teal-800); color: #fff; border-top-right-radius: 4px; }
  .speaker-tag { font-size: 10.5px; font-weight: 700; color: var(--muted); margin-bottom: 4px; letter-spacing: 0.02em; }
  .msg.user .speaker-tag { color: #bfe6e4; text-align: right; }
  .bubble-text { font-size: 17px; line-height: 1.75; white-space: pre-wrap; word-break: break-word; color: var(--teal-950); }
  .msg.user .bubble-text { color: #fff; font-size: 16px; }
  .bubble-foot { display: flex; align-items: center; gap: 8px; margin-top: 7px; flex-wrap: wrap; }
  .btn-mini { border: 1px solid var(--line); background: #fff; color: var(--teal-800); border-radius: 8px; padding: 3px 9px; font-size: 11.5px; font-weight: 700; cursor: pointer; }
  .btn-mini:hover { background: var(--teal-50); border-color: var(--teal-600); }
  .btn-mini.speaking { background: var(--amber-bg); border-color: var(--amber); color: #92400e; }
  .typing { display: inline-flex; gap: 4px; padding: 4px 2px; }
  .typing i { width: 7px; height: 7px; border-radius: 50%; background: var(--teal-600); animation: bounce 1s infinite; }
  .typing i:nth-child(2) { animation-delay: .15s; } .typing i:nth-child(3) { animation-delay: .3s; }
  @keyframes bounce { 0%, 100% { transform: translateY(0); opacity: .4; } 50% { transform: translateY(-4px); opacity: 1; } }

  /* Voice controls dock */
  .dock { border-top: 1px solid var(--line); background: #fff; padding: 14px 18px 16px; }
  .mic-bar { display: flex; align-items: center; gap: 14px; background: linear-gradient(135deg, #0d2c31, #164e52); color: #fff; border-radius: 15px; padding: 13px 16px; }
  .mic-btn {
    width: 68px; height: 68px; border-radius: 50%; border: none; cursor: pointer; font-size: 28px;
    background: linear-gradient(155deg, #ffc75c, #f59e0b); color: var(--teal-950); flex-shrink: 0;
    display: flex; align-items: center; justify-content: center; transition: transform .15s;
    box-shadow: 0 6px 18px rgba(245,158,11,0.3);
  }
  .mic-btn:hover:not(:disabled) { transform: scale(1.05); }
  .mic-btn.rec { background: linear-gradient(155deg, #ff6b5e, #dc2626); color: #fff; animation: micPulse 1.3s infinite; }
  .mic-btn:disabled { opacity: 0.5; cursor: not-allowed; }
  @keyframes micPulse { 0%,100% { box-shadow: 0 0 0 0 rgba(239,68,68,0.45); } 50% { box-shadow: 0 0 0 14px rgba(239,68,68,0); } }
  .mic-info { flex: 1; min-width: 0; }
  .mic-title { font-weight: 700; font-size: 15px; color: #fff; }
  .mic-sub { font-size: 12px; color: #b8e5e2; margin-top: 2px; }
  #wave { width: 120px; height: 42px; background: rgba(0,0,0,0.18); border-radius: 9px; flex-shrink: 0; }
  .stop-btn { display: none; background: #ef4444; color: #fff; border: none; border-radius: 9px; padding: 8px 12px; font-weight: 700; font-size: 12.5px; cursor: pointer; }

  .toggle-row { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; margin: 11px 0 10px; font-size: 12.5px; color: var(--ink); font-weight: 600; }
  .switch-l { display: inline-flex; align-items: center; gap: 7px; cursor: pointer; user-select: none; }
  .switch-l input { accent-color: var(--teal-700); width: 15px; height: 15px; cursor: pointer; }
  .tiny-hint { font-size: 11px; color: var(--muted); font-weight: 400; }

  .type-row { display: flex; gap: 9px; margin-top: 8px; }
  .type-row input { flex: 1; border: 1.5px solid #cfdedd; border-radius: 12px; padding: 11px 14px; font-size: 15px; outline: none; font-family: 'Nirmala UI', 'Segoe UI', sans-serif; }
  .type-row input:focus { border-color: var(--teal-600); box-shadow: 0 0 0 3px rgba(40,128,135,0.1); }
  .send-btn { background: var(--teal-900); color: #fff; border: none; border-radius: 12px; padding: 11px 18px; font-weight: 700; font-size: 14px; cursor: pointer; }
  .send-btn:disabled { opacity: .5; cursor: not-allowed; }

  .alert { display: none; margin-top: 10px; border-radius: 11px; padding: 10px 13px; font-size: 12.5px; border: 1px solid; }
  .alert.err { display: block; background: #fef2f2; border-color: #fca5a5; color: #991b1b; }
  .alert.warn { display: block; background: var(--amber-bg); border-color: #f5d392; color: #854d0e; }

  /* Right settings sidebar */
  .side-card { background: #fff; border: 1px solid var(--line); border-radius: 18px; padding: 17px 17px; margin-bottom: 15px; box-shadow: 0 8px 24px rgba(13,44,49,0.04); }
  .side-card h3 { font-size: 14.5px; margin: 0 0 11px; color: var(--teal-900); font-weight: 800; }
  .field { margin-bottom: 12px; }
  .field label { display: block; font-size: 12px; font-weight: 700; color: var(--ink); margin-bottom: 5px; }
  .field select, .field textarea { width: 100%; border: 1px solid var(--line); border-radius: 9px; padding: 8px 10px; font-size: 13px; background: #fff; color: var(--ink); }
  .field select { font-family: 'Nirmala UI', 'Segoe UI', sans-serif; }
  .field textarea { font-family: 'Nirmala UI', 'Segoe UI', sans-serif; resize: vertical; }
  .side-btn { width: 100%; border: 1px solid var(--line); background: #f8fbfb; color: var(--teal-900); border-radius: 10px; padding: 9px 12px; font-weight: 700; font-size: 13px; cursor: pointer; }
  .side-btn:hover { border-color: var(--teal-600); background: var(--teal-50); }
  .tips { font-size: 12px; color: var(--ink); line-height: 1.7; }
  .tips ul { padding-left: 17px; margin: 0; }

  @media (max-width: 920px) {
    .main { grid-template-columns: 1fr; }
    .chat-box { height: 360px; }
    .msg { max-width: 94%; }
    #wave { display: none; }
  }
</style>
</head>
<body>

<header class="top">
  <div class="top-inner">
    <div class="brand">
      <div class="logo">മ</div>
      <div>
        <h1>Sarvam Malayalam Voice Companion</h1>
        <div class="sub">Speak Malayalam → Saaras STT hears → Sarvam-105B replies like a human → Bulbul v3 speaks Malayalam back</div>
      </div>
    </div>
    <div class="top-right">
      <span class="badge" id="keyBadge">Checking .env…</span>
      <button class="side-btn" style="width:auto;background:rgba(255,255,255,0.12);color:#fff;border-color:rgba(255,255,255,0.25)" id="topNewBtn">New chat</button>
    </div>
  </div>
</header>

<div class="main">
  <div class="card">
    <div class="chat-head">
      <div class="status-pill" id="statusPill"><span class="dot"></span><span id="statusText">Ready — speak or type in Malayalam</span></div>
      <span style="font-size:11px;color:var(--muted)">sarvam-105b-conversations</span>
    </div>

    <div class="chat-box ml-font" id="chatBox">
      <div class="msg ai">
        <div class="avatar">മ</div>
        <div class="bubble">
          <div class="speaker-tag">Sarvam Companion</div>
          <div class="bubble-text">ഹേ മച്ചാനേ, വന്നോ! പിന്നെ എന്താണ് പ്ലാൻ?</div>
        </div>
      </div>
    </div>

    <div class="dock">
      <div class="mic-bar">
        <button class="mic-btn" id="micBtn" title="Tap to talk">🎤</button>
        <div class="mic-info">
          <div class="mic-title" id="micTitle">മൈക്ക് അമർത്തി പറയൂ · Tap mic to speak</div>
          <div class="mic-sub" id="micSub">Record one turn and auto-send when you pause, or press Stop.</div>
        </div>
        <canvas id="wave" width="240" height="84"></canvas>
      </div>

      <div class="toggle-row">
        <label class="switch-l"><input type="checkbox" id="handsFreeToggle" checked /> Auto-listen after reply (hands-free)</label>
        <label class="switch-l"><input type="checkbox" id="voiceToggle" checked /> 🔊 Speak reply in Malayalam</label>
        <label class="switch-l"><input type="checkbox" id="autoSendToggle" checked /> Auto-send when you stop speaking</label>
      </div>

      <div class="type-row">
        <input id="textInput" class="ml-font" type="text" placeholder="അല്ലെങ്കിൽ ഇവിടെ ടൈപ്പ് ചെയ്യൂ… (or type here & press Enter)" autocomplete="off" />
        <button class="send-btn" id="sendBtn">Send ➤</button>
      </div>
      <div id="alertBox" class="alert"></div>
    </div>
  </div>

  <div>
    <div class="side-card">
      <h3>Personality & Language</h3>
      <div class="field">
        <label>Who should the AI talk like?</label>
        <select id="personaSelect">
          <option value="friend">😎 Natural Malayali Friend (slang & banter)</option>
          <option value="kseb">⚡ KSEB Electricity Helper (Malayalam)</option>
          <option value="custom">✏️ Custom personality…</option>
        </select>
      </div>
      <div class="field" id="talkStyleWrap">
        <label>Talk vibe (how Malayali it should sound)</label>
        <select id="talkStyleSelect">
          <option value="slang">🔥 Natural Malayali slang (മച്ചാൻ / scene / ഓട്ടം)</option>
          <option value="kochi">⚡ Urban code-mix (Malayalam + bro / vibe / chill)</option>
          <option value="warm">☕ Chill & simple (lighter slang, still human)</option>
        </select>
      </div>
      <div class="field" id="customPromptWrap" style="display:none">
        <label>Custom instructions</label>
        <textarea id="customPrompt" rows="3" placeholder="e.g. Be a funny Malayalam storyteller who loves old Malayalam movies…"></textarea>
      </div>
    </div>

    <div class="side-card">
      <h3>Malayalam Voice (Bulbul v3)</h3>
      <div class="field">
        <label>Voice speaker (Sarvam recommended for ml-IN)</label>
        <select id="voiceSelect">
          <option value="shubh">Shubh — Male (Malayalam top pick)</option>
          <option value="pooja">Pooja — Female (Malayalam top pick)</option>
          <option value="ishita">Ishita — Female</option>
          <option value="kavitha">Kavitha — Female</option>
          <option value="gokul">Gokul — Male</option>
          <option value="aditya">Aditya — Male</option>
        </select>
      </div>
      <div class="field">
        <label>Speaking pace: <span id="paceVal">1.0</span>x</label>
        <input type="range" id="paceRange" min="0.8" max="1.3" step="0.05" value="1.0" style="width:100%" />
      </div>
      <button class="side-btn" id="newChatBtn">✨ Clear & start fresh conversation</button>
    </div>

    <div class="side-card tips">
      <h3>How to have a natural chat</h3>
      <ul>
        <li>Talk to it like a person — casual Malayalam or Malayalam + English mix.</li>
        <li>It remembers what you said earlier in this conversation.</li>
        <li>Tap the mic while it is speaking to <b>interrupt</b> it and talk.</li>
        <li>Hands-free pauses the mic while it speaks so it doesn't hear itself.</li>
        <li>Best with headphones so background sound doesn't confuse turn-taking.</li>
      </ul>
    </div>
  </div>
</div>

<script>
const $ = (id) => document.getElementById(id);
const sessionId = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());

let persona = 'friend';
let talkStyle = 'slang';
let state = 'idle'; // idle | listening | busy | speaking
let voiceEnabled = true;
let handsFree = true;
let autoSend = true;

let micStream = null, mediaRecorder = null, chunks = [];
let audioCtx = null, analyser = null, vadTimer = null;
let heardSpeech = false, lastSoundAt = 0, recStart = 0, recordLimitTimer = null;
let currentAudio = null;

const MAX_SEC = 28;
const SILENCE_MS = 1600;

fetch('/api/health').then(r => r.json()).then(d => {
  const b = $('keyBadge');
  b.textContent = d.keyLoaded ? '✓ API key loaded from .env' : '✗ Put SARVAM_API_KEY in .env';
  b.classList.add(d.keyLoaded ? 'ok' : '');
  if (!d.keyLoaded) showAlert('err', 'SARVAM_API_KEY is empty in .env next to sarvam_voice_chat.py. Add your key and restart the script.');
});

$('handsFreeToggle').onchange = (e) => {
  handsFree = e.target.checked;
  if (!handsFree) { clearAutoRestart(); }
};
$('voiceToggle').onchange = (e) => {
  voiceEnabled = e.target.checked;
  if (!voiceEnabled && currentAudio) { currentAudio.pause(); }
};
$('autoSendToggle').onchange = (e) => { autoSend = e.target.checked; };
$('personaSelect').onchange = (e) => {
  persona = e.target.value;
  $('customPromptWrap').style.display = persona === 'custom' ? 'block' : 'none';
  $('talkStyleWrap').style.display = persona === 'friend' ? 'block' : 'none';
  // New persona starts a clean conversation context so instructions don't mix
  resetConversation(true);
};
$('talkStyleSelect').onchange = (e) => {
  talkStyle = e.target.value;
  resetConversation(true);
  showAlert('warn', 'Talk vibe changed — new conversation started in this style.', 3500);
};
$('paceRange').oninput = (e) => { $('paceVal').textContent = Number(e.target.value).toFixed(2).replace(/0$/, ''); };

$('topNewBtn').onclick = () => resetConversation();
$('newChatBtn').onclick = () => resetConversation();

let autoRestartTimer = null;
function clearAutoRestart() { clearTimeout(autoRestartTimer); autoRestartTimer = null; }
let alertTimer = null;

function clearAlert() {
  clearTimeout(alertTimer);
  const box = $('alertBox');
  box.className = 'alert';
  box.textContent = '';
}
function showAlert(kind, msg, durationMs) {
  clearTimeout(alertTimer);
  const box = $('alertBox');
  box.className = 'alert ' + (kind || 'err');
  box.textContent = msg;
  if (durationMs) alertTimer = setTimeout(clearAlert, durationMs);
}

function setState(nextState, pillText, micSubText) {
  state = nextState;
  const pill = $('statusPill');
  pill.className = 'status-pill' + (nextState === 'listening' ? ' listening' : nextState === 'busy' ? ' thinking' : nextState === 'speaking' ? ' speaking' : '');
  if (pillText) $('statusText').textContent = pillText;
  const btn = $('micBtn');
  btn.className = 'mic-btn' + (nextState === 'listening' ? ' rec' : '');
  btn.disabled = (nextState === 'busy');
  btn.textContent = nextState === 'listening' ? '■' : nextState === 'speaking' ? '🗣️' : nextState === 'busy' ? '…' : '🎤';

  const title = $('micTitle');
  const sub = $('micSub');
  if (nextState === 'listening') {
    title.textContent = autoSend ? 'സംസാരിക്കൂ — നിൽക്കുമ്പോൾ ഓട്ടോമാറ്റികമായി അയക്കും' : 'സംസാരിക്കൂ — കഴിഞ്ഞാൽ ■ അമർത്തൂ';
    sub.textContent = micSubText || 'Listening… speak Malayalam naturally. Max 28 seconds.';
  } else if (nextState === 'busy') {
    title.textContent = 'ഓർക്കുകയാണ്… · Thinking & speaking…';
    sub.textContent = micSubText || 'Please wait a moment.';
  } else if (nextState === 'speaking') {
    title.textContent = 'മലയാളത്തിൽ പറയുകയാണ്… · Tap mic to interrupt';
    sub.textContent = micSubText || 'Playing Malayalam voice reply.';
  } else {
    title.textContent = 'മൈക്ക് അമർത്തി പറയൂ · Tap mic to speak';
    sub.textContent = micSubText || 'Or type below in Malayalam.';
  }
}

function appendBubble(role, text, metaText, cachedB64) {
  const box = $('chatBox');
  const wrap = document.createElement('div');
  wrap.className = 'msg ' + (role === 'user' ? 'user' : 'ai');
  const av = document.createElement('div');
  av.className = 'avatar';
  av.textContent = role === 'user' ? 'നീ' : 'മ';
  const b = document.createElement('div');
  b.className = 'bubble';
  const tag = document.createElement('div');
  tag.className = 'speaker-tag';
  tag.textContent = role === 'user' ? 'നിങ്ങൾ · You' : 'Sarvam Companion';
  const txt = document.createElement('div');
  txt.className = 'bubble-text';
  txt.textContent = text;
  b.appendChild(tag);
  b.appendChild(txt);
  if (role === 'ai') {
    const foot = document.createElement('div');
    foot.className = 'bubble-foot';
    const playBtn = document.createElement('button');
    playBtn.className = 'btn-mini';
    playBtn.textContent = '🔊 Listen';
    playBtn.onclick = () => replayBubble(playBtn, text, cachedB64 || '');
    foot.appendChild(playBtn);
    if (metaText) {
      const m = document.createElement('span');
      m.style.cssText = 'font-size:11px;color:var(--muted)';
      m.textContent = metaText;
      foot.appendChild(m);
    }
    b.appendChild(foot);
  }
  wrap.appendChild(av);
  wrap.appendChild(b);
  box.appendChild(wrap);
  box.scrollTop = box.scrollHeight;
  return txt;
}

function appendTyping() {
  removeTyping();
  const wrap = document.createElement('div');
  wrap.className = 'msg ai';
  wrap.id = 'typingBubble';
  wrap.innerHTML = '<div class="avatar">മ</div><div class="bubble"><div class="speaker-tag">Sarvam Companion</div><div class="bubble-text" style="color:var(--muted);font-size:13px">Thinking… / ഓർക്കുകയാണ്…</div></div>';
  $('chatBox').appendChild(wrap);
  $('chatBox').scrollTop = $('chatBox').scrollHeight;
}
function removeTyping() { const t = $('typingBubble'); if (t) t.remove(); }

async function resetConversation(quiet) {
  stopRecordingTracks();
  stopAiAudio();
  clearAutoRestart();
  removeTyping();
  try {
    await fetch('/api/reset', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sessionId })
    });
  } catch (e) {}
  $('chatBox').innerHTML = '';
  appendBubble('ai', 'ഹേ മച്ചാനേ, വന്നോ! പിന്നെ എന്താണ് പ്ലാൻ?', '');
  setState('idle', 'New conversation ready', 'Fresh context started. Speak or type in Malayalam.');
  if (!quiet) showAlert('warn', 'Started a fresh conversation — past messages cleared.', 3000);
}

function stopAiAudio() {
  if (currentAudio) {
    try { currentAudio.onended = null; currentAudio.onerror = null; currentAudio.pause(); } catch (e) {}
    currentAudio = null;
  }
}

function resetAudioHighlight() {
  document.querySelectorAll('.btn-mini.speaking').forEach(b => { b.classList.remove('speaking'); b.textContent = '🔊 Listen'; });
}

async function replayBubble(btn, text, cachedB64) {
  clearAutoRestart();
  stopAiAudio();
  resetAudioHighlight();
  // Pausing current auto mic if running (so it doesn't record the replay)
  if (state === 'listening') { stopRecordingTracks(); setState('idle', 'Paused mic to replay'); }

  btn.classList.add('speaking');
  btn.textContent = '⏳…';
  let audioB64 = cachedB64;
  try {
    if (!audioB64) {
      const r = await fetch('/api/tts', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, voice: $('voiceSelect').value, pace: parseFloat($('paceRange').value) || 1.0 })
      });
      const d = await r.json();
      if (!r.ok || d.error) throw new Error(d.error || 'TTS failed');
      audioB64 = d.audioWavB64;
    }
    const audio = new Audio('data:audio/wav;base64,' + audioB64);
    currentAudio = audio;
    audio.onended = () => { btn.classList.remove('speaking'); btn.textContent = '🔊 Listen'; if (currentAudio === audio) currentAudio = null; };
    audio.onerror = () => { btn.classList.remove('speaking'); btn.textContent = '🔊 Listen'; if (currentAudio === audio) currentAudio = null; };
    await audio.play();
    btn.textContent = '🔊 Playing…';
  } catch (e) {
    btn.classList.remove('speaking');
    btn.textContent = '🔊 Listen';
    showAlert('warn', 'Could not play Malayalam voice: ' + (e.message || e));
  }
}

function scheduleMicAfterSpeech() {
  clearAutoRestart();
  if (!handsFree || state === 'listening') return;
  autoRestartTimer = setTimeout(() => {
    if (handsFree && state === 'idle') startMicRecording(true);
  }, 450);
}

function drawWave(rmsNow) {
  const c = $('wave'), ctx = c.getContext('2d');
  ctx.clearRect(0, 0, c.width, c.height);
  ctx.fillStyle = state === 'listening' ? '#f7b032' : 'rgba(184,229,226,0.4)';
  for (let i = 0; i < 18; i++) {
    const h = 6 + (rmsNow !== undefined ? Math.min(1, rmsNow * 12) * 64 * (0.4 + Math.abs(Math.sin(i * 1.7 + Date.now() / 180)) * 0.6) : 20);
    ctx.fillRect(6 + i * 12.6, (84 - h) / 2, 7, h);
  }
}
function drawIdleWave() {
  const c = $('wave'), ctx = c.getContext('2d');
  ctx.clearRect(0, 0, c.width, c.height);
  ctx.fillStyle = 'rgba(184,229,226,0.35)';
  for (let i = 0; i < 18; i++) ctx.fillRect(6 + i * 12.6, 37, 7, 10);
}
drawIdleWave();

function stopRecordingTracks() {
  clearInterval(vadTimer); vadTimer = null;
  clearTimeout(recordLimitTimer); recordLimitTimer = null;
  if (mediaRecorder && mediaRecorder.state === 'recording') {
    mediaRecorder._cancelled = true;
    try { mediaRecorder.stop(); } catch (e) {}
  }
  if (micStream) { micStream.getTracks().forEach(t => t.stop()); micStream = null; }
  if (audioCtx) { try { audioCtx.close(); } catch (e) {} audioCtx = null; }
  analyser = null;
  drawIdleWave();
}

$('micBtn').onclick = () => {
  clearAlert();
  clearAutoRestart();
  if (state === 'listening') { stopAndProcessMic(); }
  else if (state === 'speaking') {
    stopAiAudio();
    setState('idle', 'Interrupted — listening to you');
    startMicRecording(false);
  } else if (state === 'idle') {
    startMicRecording(false);
  }
};

let silentStreak = 0;

async function startMicRecording(fromAuto) {
  if (state !== 'idle' && state !== 'busy_interrupt') return;
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showAlert('err', 'Browser microphone not available. Open in Chrome or Edge at http://127.0.0.1, or type below.');
    return;
  }
  try {
    micStream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
    });
  } catch (e) {
    showAlert('err', 'Microphone permission blocked (' + (e.name || e.message) + '). Allow microphone access in your browser bar.');
    return;
  }
  clearAlert();
  const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg'];
  const mime = candidates.find(m => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || '';
  mediaRecorder = mime ? new MediaRecorder(micStream, { mimeType: mime }) : new MediaRecorder(micStream);
  mediaRecorder._cancelled = false;
  chunks = [];
  mediaRecorder.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
  mediaRecorder.onstop = onRecordingFinished;

  try {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const src = audioCtx.createMediaStreamSource(micStream);
    analyser = audioCtx.createAnalyser();
    analyser.fftSize = 1024;
    src.connect(analyser);
  } catch (e) { analyser = null; }

  recStart = Date.now();
  heardSpeech = false;
  lastSoundAt = Date.now();

  mediaRecorder.start(200);
  setState('listening', fromAuto ? 'Listening — speak Malayalam' : 'Listening — speak Malayalam');

  const buf = new Float32Array(1024);
  let ambientSum = 0, ambientSamples = 0;
  vadTimer = setInterval(() => {
    if (state !== 'listening' || !analyser) return;
    analyser.getFloatTimeDomainData(buf);
    let sum = 0;
    for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
    const rms = Math.sqrt(sum / buf.length);
    drawWave(rms);

    const elapsed = Date.now() - recStart;
    if (elapsed < 600) { ambientSum += rms; ambientSamples++; }
    const ambientAvg = ambientSamples ? ambientSum / ambientSamples : 0;
    const threshold = Math.max(ambientAvg * 2.1, 0.018);

    if (rms > threshold) {
      heardSpeech = true;
      lastSoundAt = Date.now();
    }
    if (autoSend && heardSpeech && (Date.now() - lastSoundAt) > SILENCE_MS && (Date.now() - recStart) > 1000) {
      stopAndProcessMic();
    }
  }, 90);

  recordLimitTimer = setTimeout(() => {
    if (state === 'listening') {
      if (heardSpeech) stopAndProcessMic();
      else {
        stopRecordingTracks();
        setState('idle', 'Did not hear speech');
        if (!fromAuto || ++silentStreak >= 2) {
          if (handsFree && fromAuto) showAlert('warn', 'Stopped hands-free listening after 2 silent tries — tap 🎤 to speak when you are ready.');
        }
      }
    }
  }, MAX_SEC * 1000);
}

function stopAndProcessMic() {
  clearInterval(vadTimer); vadTimer = null;
  clearTimeout(recordLimitTimer); recordLimitTimer = null;
  if (mediaRecorder && mediaRecorder.state === 'recording') {
    setState('busy', 'Transcribing your Malayalam…', 'Saaras v4 transcribing…');
    try { mediaRecorder.stop(); } catch (e) { finishVoiceTurn(null); }
  } else {
    setState('idle', 'Ready');
  }
  if (micStream) { micStream.getTracks().forEach(t => t.stop()); micStream = null; }
}

async function onRecordingFinished() {
  const cancelled = mediaRecorder && mediaRecorder._cancelled;
  const type = (mediaRecorder && mediaRecorder.mimeType) || 'audio/webm';
  const blob = new Blob(chunks, { type });
  if (audioCtx) { try { await audioCtx.close(); } catch (e) {} audioCtx = null; }
  if (cancelled) return;
  await finishVoiceTurn(blob);
}

async function finishVoiceTurn(blob) {
  if (!blob || blob.size < 600) {
    setState('idle', 'Too short — tap mic to try again');
    silentStreak++;
    if (silentStreak < 2 && handsFree) scheduleMicAfterSpeech();
    return;
  }
  const ext = (blob.type.includes('mp4') ? 'm4a' : blob.type.includes('ogg') ? 'ogg' : 'webm');
  setState('busy', 'Transcribing your Malayalam…', 'Saaras v4 is writing down what you said…');
  try {
    const b64 = await toB64(blob);
    const r1 = await fetch('/api/stt', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ audio: b64, filename: 'recording.' + ext, mimeType: blob.type })
    });
    const d1 = await r1.json();
    if (!r1.ok || d1.error) throw new Error('Voice-to-text: ' + (d1.error || r1.statusText));
    const userText = (d1.transcript || '').trim();
    if (!userText) {
      setState('idle', 'Did not catch words clearly');
      showAlert('warn', 'No clear words heard in that clip — try speaking closer to the mic.', 6000);
      silentStreak++;
      if (silentStreak < 2 && handsFree) scheduleMicAfterSpeech();
      return;
    }
    silentStreak = 0;
    appendBubble('user', userText, '');
    await runLlmTurn(userText, true);
  } catch (e) {
    setState('idle', 'Voice input failed — tap mic to retry');
    showAlert('err', e.message || String(e));
  }
}

$('sendBtn').onclick = sendTyped;
$('textInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') sendTyped(); });

async function sendTyped() {
  const text = $('textInput').value.trim();
  if (!text || state === 'busy') return;
  $('textInput').value = '';
  clearAutoRestart();
  stopAiAudio();
  clearAlert();
  appendBubble('user', text, '');
  await runLlmTurn(text, false);
}

async function runLlmTurn(text, fromVoice) {
  setState('busy', 'Thinking & preparing Malayalam reply…', 'sarvam-105b-conversations is thinking of a natural reply…');
  appendTyping();
  try {
    const res = await fetch('/api/reply', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sessionId,
        text,
        persona: persona,
        talkStyle: talkStyle,
        customPrompt: $('customPrompt').value,
        voice: $('voiceSelect').value,
        pace: parseFloat($('paceRange').value) || 1.0,
        wantAudio: voiceEnabled,
      })
    });
    const data = await res.json();
    removeTyping();
    if (!res.ok || data.error) throw new Error(data.error || ('Reply failed (' + res.status + ')'));

    const replyText = data.reply || '';
    const timingLabel = data.llmMs ? (data.llmMs / 1000).toFixed(1) + 's LLM' : '';
    const bubbleTextNode = appendBubble('ai', replyText, timingLabel, data.audioWavB64);

    if (voiceEnabled && data.audioWavB64) {
      const audio = new Audio('data:audio/wav;base64,' + data.audioWavB64);
      currentAudio = audio;
      setState('speaking', 'Speaking Malayalam — tap mic to interrupt', 'Playing Bulbul v3 Malayalam voice');
      audio.onended = () => {
        if (currentAudio === audio) currentAudio = null;
        resetAudioHighlight();
        if (state === 'speaking') setState('idle', 'Your turn — speak now');
        if (handsFree && fromVoice) scheduleMicAfterSpeech();
      };
      audio.onerror = () => {
        if (currentAudio === audio) currentAudio = null;
        if (state === 'speaking') setState('idle', 'Your turn');
      };
      await audio.play().catch(() => {
        showAlert('warn', 'Click 🔊 Listen on the reply to hear it (browser paused autoplay).');
        setState('idle', 'Tap mic for next turn');
      });
      if (data.ttsError) showAlert('warn', 'Voice note: ' + data.ttsError);
    } else {
      if (data.ttsError) showAlert('warn', 'Spoken audio unavailable (' + data.ttsError + ') — text reply shown.');
      setState('idle', 'Reply shown — your turn');
      if (handsFree && fromVoice) scheduleMicAfterSpeech();
    }
  } catch (e) {
    removeTyping();
    setState('idle', 'Reply failed — tap mic or type to try again');
    showAlert('err', e.message || String(e));
  }
}

function toB64(blob) {
  return new Promise((res, rej) => {
    const fr = new FileReader();
    fr.onload = () => res(String(fr.result).split(',')[1] || '');
    fr.onerror = rej;
    fr.readAsDataURL(blob);
  });
}

window.addEventListener('DOMContentLoaded', () => {
  const firstFoot = document.querySelector('.msg.ai .bubble');
  if (firstFoot && !firstFoot.querySelector('.bubble-foot')) {
    const foot = document.createElement('div'); foot.className = 'bubble-foot';
    const b = document.createElement('button'); b.className = 'btn-mini'; b.textContent = '🔊 Listen';
    b.onclick = () => replayBubble(b, firstFoot.querySelector('.bubble-text').textContent, '');
    foot.appendChild(b); firstFoot.appendChild(foot);
  }
});
</script>
</body>
</html>'''


def friendly_error(e: Exception) -> str:
    body = getattr(e, "body", None)
    msg = ""
    if isinstance(body, dict):
        msg = str(body.get("message") or body.get("error") or body.get("detail") or body)
    elif body:
        msg = str(body)
    else:
        msg = str(e) or type(e).__name__
    low = msg.lower()
    if "subscription key" in low or "unauthorized" in low or ("key" in low and "invalid" in low):
        msg += " (Check SARVAM_API_KEY in your .env and restart.)"
    return msg[:900]


_EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E0-\U0001F1FF\U00002100-\U0000214F]+", flags=re.UNICODE)


def clean_for_speech(text: str) -> str:
    t = _EMOJI_RE.sub("", (text or "").strip())
    for ch in ["**", "*", "__", "`", "#", "•"]:
        t = t.replace(ch, " ")
    lines = []
    for ln in t.splitlines():
        ln = ln.strip()
        if ln.startswith("- "):
            ln = ln[2:].strip()
        if ln:
            lines.append(ln)
    t = re.sub(r"\s{2,}", " ", " ".join(lines)).strip()
    return t[:2400]


class VoiceChatHandler(BaseHTTPRequestHandler):
    server_version = "SarvamVoiceChat/1.0"

    def _send_json(self, code: int, payload: dict):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            body = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/health":
            self._send_json(200, {"ok": True, "keyLoaded": bool(load_key()), "stt": STT_MODEL, "llm": LLM_MODEL, "tts": TTS_MODEL})
        else:
            self._send_json(404, {"error": "Not found"})

    def do_POST(self):
        path = self.path
        length = int(self.headers.get("Content-Length") or 0)
        if length < 0 or length > MAX_BODY:
            return self._send_json(413, {"error": "Request body too large."})
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        except Exception:
            return self._send_json(400, {"error": "Invalid JSON body."})

        if path == "/api/reset":
            sid = str(payload.get("sessionId") or "")[:80]
            with _sessions_lock:
                _sessions.pop(sid, None)
            return self._send_json(200, {"ok": True})

        if path == "/api/stt":
            return self._handle_stt(payload)
        if path == "/api/tts":
            return self._handle_tts_only(payload)
        if path == "/api/reply":
            return self._handle_reply(payload)
        return self._send_json(404, {"error": "Not found"})

    def _handle_stt(self, payload: dict):
        try:
            audio_bytes = base64.b64decode(payload.get("audio") or "")
        except Exception:
            return self._send_json(400, {"error": "Invalid audio encoding."})
        if not audio_bytes:
            return self._send_json(400, {"error": "Empty audio clip."})
        ext = Path(str(payload.get("filename") or "")).suffix.lower()
        if ext not in ALLOWED_STT_EXTS:
            ext = ".webm"
        mt = str(payload.get("mimeType") or "audio/webm").split(";")[0] or "audio/webm"
        try:
            t0 = time.time()
            resp = get_client().speech_to_text.transcribe(
                file=(f"voice{ext}", audio_bytes, mt),
                model=STT_MODEL,
                language_code="ml-IN",
                mode="codemix",
                keyterms=["KSEB", "കറന്റ്", "consumer number", "മീറ്റർ", "transformer"],
                request_options={"timeout_in_seconds": 60},
            )
            ms = int((time.time() - t0) * 1000)
            print(f"[STT] '{(resp.transcript or '')[:70]}' ({ms} ms)", flush=True)
            return self._send_json(200, {"transcript": (resp.transcript or "").strip(), "sttMs": ms})
        except Exception as e:
            msg = friendly_error(e)
            print(f"[STT err] {msg}", flush=True)
            return self._send_json(502, {"error": msg})

    def _synthesize(self, text: str, voice: str, pace: float) -> str:
        safe_voice = voice if voice in ALLOWED_VOICES else "shubh"
        safe_pace = max(0.5, min(2.0, float(pace or 1.0)))
        clean = clean_for_speech(text)[:2400]
        if not clean:
            return ""
        t_resp = get_client().text_to_speech.convert(
            text=clean,
            language_code="ml-IN",
            model=TTS_MODEL,
            speaker=safe_voice,
            pace=safe_pace,
            enable_preprocessing=True,
            output_audio_codec="wav",
            speech_sample_rate=22050,
            request_options={"timeout_in_seconds": 90},
        )
        audios = t_resp.audios or []
        return audios[0] if audios else ""

    def _handle_tts_only(self, payload: dict):
        text = str(payload.get("text") or "").strip()
        if not text:
            return self._send_json(200, {"audioWavB64": ""})
        try:
            b64 = self._synthesize(text, str(payload.get("voice") or "shubh"), payload.get("pace") or 1.0)
            return self._send_json(200, {"audioWavB64": b64})
        except Exception as e:
            return self._send_json(502, {"error": friendly_error(e)})

    def _handle_reply(self, payload: dict):
        user_text = str(payload.get("text") or "").strip()
        if not user_text:
            return self._send_json(400, {"error": "Empty message."})
        sid = str(payload.get("sessionId") or "default")[:80]
        persona = str(payload.get("persona") or "friend")
        talk_style = str(payload.get("talkStyle") or "slang")
        custom_prompt = str(payload.get("customPrompt") or "")

        with _sessions_lock:
            sess = _sessions.setdefault(sid, {"history": [], "persona_id": persona})
            if sess.get("persona_id") != persona:
                sess["history"] = []
                sess["persona_id"] = persona
            history_snapshot = list(sess["history"][-12:])

        examples = []
        if persona == "custom":
            base_persona = custom_prompt.strip() if custom_prompt.strip() else PERSONAS["friend"]
            sys_content = base_persona + "\n" + STYLE_INSTRUCTIONS
            temperature = 0.85
        elif persona == "kseb":
            sys_content = PERSONAS["kseb"] + "\n" + STYLE_INSTRUCTIONS + "\n" + KSEB_SPEECH_GUIDE
            temperature = 0.65
        else:
            persona = "friend"
            vibe = FRIEND_VIBES.get(talk_style) or FRIEND_VIBES["slang"]
            sys_content = PERSONAS["friend"] + "\n" + STYLE_INSTRUCTIONS + "\n" + vibe["prompt"]
            for u_ex, a_ex in vibe["examples"]:
                examples.append({"role": "user", "content": u_ex})
                examples.append({"role": "assistant", "content": a_ex})
            temperature = 0.95

        msgs = [{"role": "system", "content": sys_content}]
        msgs.extend(examples)
        msgs.extend(history_snapshot)
        msgs.append({"role": "user", "content": user_text})

        try:
            t0 = time.time()
            c_resp = get_client().chat.completions(
                model=LLM_MODEL,
                messages=msgs,
                temperature=temperature,
                max_tokens=260,
                request_options={"timeout_in_seconds": 90},
            )
            llm_ms = int((time.time() - t0) * 1000)
            reply = (c_resp.choices[0].message.content or "").strip()
            if not reply:
                reply = "ഓക്കെ, എനിക്ക് കേട്ടു. ഒന്നുകൂടി പറയുമോ?"

            with _sessions_lock:
                sess = _sessions.setdefault(sid, {"history": [], "persona_id": persona})
                sess["history"].append({"role": "user", "content": user_text})
                sess["history"].append({"role": "assistant", "content": reply})
                sess["history"] = sess["history"][-30:]

            print(f"[LLM] {user_text[:50]!r} -> {reply[:70]!r} ({llm_ms} ms)", flush=True)

            audio_b64 = ""
            tts_error = ""
            tts_ms = 0
            want_audio = payload.get("wantAudio", True)
            if want_audio and reply:
                tts_t0 = time.time()
                try:
                    audio_b64 = self._synthesize(reply, str(payload.get("voice") or "shubh"), payload.get("pace") or 1.0)
                    tts_ms = int((time.time() - tts_t0) * 1000)
                except Exception as tts_e:
                    tts_error = friendly_error(tts_e)
                    print(f"[TTS warn] {tts_error}", flush=True)

            return self._send_json(200, {
                "reply": reply,
                "audioWavB64": audio_b64,
                "ttsError": tts_error,
                "llmMs": llm_ms,
                "ttsMs": tts_ms,
            })
        except Exception as e:
            msg = friendly_error(e)
            print(f"[LLM err] {msg}", flush=True)
            return self._send_json(502, {"error": msg})


def main():
    key_ok = bool(load_key())
    httpd = None
    last_err = None
    for port in range(8790, 8810):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", port), VoiceChatHandler)
            break
        except OSError as e:
            last_err = e
    if httpd is None:
        raise SystemExit(f"Could not find a free local port: {last_err}")

    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    print("=" * 68)
    print("  Sarvam Malayalam Voice Companion  (Saaras + Sarvam-105B + Bulbul)")
    print(f"  Open this in Chrome or Edge:  {url}")
    print(f"  SARVAM_API_KEY loaded: {'Yes' if key_ok else 'NO — add it to .env and restart'}")
    print("  Talk naturally! It remembers context and speaks Malayalam back.")
    print("  Press Ctrl+C here to stop.")
    print("=" * 68, flush=True)

    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
