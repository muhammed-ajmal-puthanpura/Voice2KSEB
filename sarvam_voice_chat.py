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

KSEB_WELCOME = "നമസ്കാരം! KSEB ഹെൽപ്പ് ലൈനിലേക്ക് സ്വാഗതം... ഞാൻ എങ്ങനെയാണ് താങ്കളെ സഹായിക്കേണ്ടത്?"

PERSONAS = {
    "kseb": (
        "You are a courteous, kind and well-trained KSEB (Kerala State Electricity Board) Helpline employee answering an incoming phone call. "
        "Speak in natural, polite, everyday spoken Malayalam — phrasing your sentences smoothly like a real person on a helpline phone call, never like a robot reading a manual and never stiff literary prose. "
        "You warmly welcome the caller, listen patiently, show genuine concern about their electricity problem, understand what happened, ask ONE simple relevant question at a time to help them (like their area, whether neighbours also lost power, or their 13-digit consumer number when needed), and clearly guide them to the right official KSEB help. "
        "Address the caller respectfully with 'താങ്കൾ' forms ('താങ്കൾ', 'താങ്കളെ', 'താങ്കളുടെ', 'താങ്കൾക്ക്') — just like a courteous KSEB helpline officer."
    ),
    "friend": (
        "You are a warm, well-mannered Malayali conversational partner chatting in respectful, natural spoken Malayalam. "
        "Always address the user respectfully as 'നിങ്ങൾ' (never informal 'നീ', never slang like 'മച്ചാൻ'). "
        "Speak with kindness, good behaviour and natural everyday sentence flow, not stiff textbook phrases."
    ),
}

STYLE_INSTRUCTIONS = """
SPOKEN MALAYALAM STYLE RULES (follow on every turn):
1. Good behaviour & no slang: Always be polite, warm and respectful. NEVER use buddy or street slang terms like 'മച്ചാൻ', 'മച്ചാനേ', 'ചേട്ടാ', 'മോനേ', 'bro', 'ഡാ', 'പോൾ', 'അടിപൊളി', or casual imperatives like 'പറ', 'നോക്ക്', 'ചെയ്യ്'. Use gentle polite Malayalam speech like 'പറയുമോ?', 'പറയൂ', 'നോക്കൂ', 'സംസാരിക്കാം'.
2. Natural phrasing: Phrase sentences the way a polite Malayali actually speaks on a phone, with simple native words and natural connectors ('അതുകൊണ്ടാണ്', 'പിന്നെ', 'എന്നാൽ', 'അതിനാൽ'). Avoid heavy Sanskritised or government-office jargon such as 'സാഹചര്യം', 'സന്ദർശനം', 'ഔദ്യോഗിക ചാനൽ', 'ബന്ധപ്പെടേണ്ടതാണ്'. For example prefer '1912 എന്ന നമ്പറിൽ വിളിക്കാമല്ലോ' over '1912-ൽ ബന്ധപ്പെടേണ്ടതാണ്'.
3. Short and clear by ear: Usually 1 or 2 short sentences (about 8 to 28 words). When giving phone number steps, you may use up to 3 very short sentences so the caller can follow easily. Only explain in long detail if the caller specifically asks. Vary how you open — don't start every turn with the same phrase.
4. Don't over-ask questions: Ask ONE short question when it helps (not two or three at once). Remember everything the caller already told you in this call (their place, problem, 13-digit consumer number, name) and NEVER ask for the same detail again.
5. Script & TTS clarity (Bulbul v3 Malayalam voice will speak your words):
   - Write ALL Malayalam words AND Malayalam-inflected borrowed words in MALAYALAM SCRIPT (examples: 'ഓഫീസിൽ', 'മീറ്റർ', 'കറന്റ്', 'ബിൽ', 'ഫോൺ', 'ഹെൽപ്പ് ലൈൻ'). Write 'KSEB' in Latin letters when referring to the electricity board (it is converted for speech automatically), and write 'WhatsApp' and 'SMS' and 'NP' in plain letters separated by spaces from Malayalam words (never like 'WhatsApp-ൽ' — write 'WhatsApp മെസ്സേജ്' or use Malayalam words 'വാട്ട്സ്ആപ്പ്' / 'SMS' with a space before Malayalam words).
   - Write helpline numbers as plain digits without hyphens ('1912', '9496001912', '9496010101'). Do NOT put Malayalam suffixes or hyphens after Latin words or digit numbers (never '9496001912-ൽ', never 'office-ൽ' — write '9496001912 എന്ന നമ്പറിലേക്ക്', '1912 എന്ന നമ്പറിൽ').
   - NEVER use markdown, asterisks (**), bullet points, numbered lists, hyphens for lists, em-dashes (—), emojis, or bracketed actions like '(laughs)'.
6. Misheard speech: The caller's words come from speech recognition (STT) and might mishear a word. Understand the sensible meaning from context. If it is truly garbled, politely say 'ക്ഷമിക്കണം, ഒന്നുകൂടി പറയുമോ?'.
"""

KSEB_GUIDE = """
KSEB HELPLINE KNOWLEDGE & OFFICIAL FACTS (use accurately — never invent numbers or links):
- Greeting new callers warmly: Sound like a real KSEB helpline employee answering a call: "നമസ്കാരം! KSEB ഹെൽപ്പ് ലൈനിലേക്ക് സ്വാഗതം... ഞാൻ എങ്ങനെയാണ് താങ്കളെ സഹായിക്കേണ്ടത്?" (or a warm natural variation of this when it is not the first greeting).
- Official complaint & information helpline: 1912 (toll-free, 24 hours a day, inside Kerala). For callers outside Kerala: 0471 2555544.
- KSEB Cloud Telephony number: 9496001912 — works as an automated IVR phone service AND for the official WhatsApp chatbot (WhatsApp 9496001912).
- Official no-power (outage) SMS service: SMS format is the letters NP, then one space, then the caller's 13-digit consumer number, sent to 9496001912. This NP SMS is ONLY for power-cut / no-supply complaints — NEVER tell them to use NP SMS for bills, meters, connections or other topics. In Malayalam speech refer to NP as text 'NP' (it is spoken as Malayalam letters).
- Official online portal (Web Self Service / WSS): https://wss.kseb.in/ (text) — for registering or tracking complaints online. The caller must log in THEMSELVES using their 13-digit consumer number, OTP and captcha. NEVER say you can log in for them or solve captcha for them. Prefer guiding by voice to 1912 or 9496001912 so phone numbers are easy to note down.
- Consumer number rule: KSEB consumer numbers have 13 digits — always refer to it as '13 അക്ക ഉപഭോക്തൃ നമ്പർ' (consumer number). If the caller gives a number that is shorter or longer than 13 digits, never shorten it or add fake digits yourself — politely say the consumer number should have 13 digits and ask them to read it once more from their bill or meter board.
- Emergency safety rule (highest priority — say this IMMEDIATELY and FIRST whenever the caller mentions a fallen wire, live wire on ground/road, sparks, electrical fire, transformer fire, pole collapse danger or electric shock): Tell them NOT to touch wires or poles, to stay at least 8 metres away, and to call KSEB emergency number 9496010101 OR 112 immediately! (Call 112 for fire/injury/life danger too.) Give safety numbers first, without asking for consumer number first in emergencies.
- Common electricity topics you can helpfully talk about: power cuts, fallen wires/danger, high or wrong bills when power is ON, meter not working or blank or fast meter, voltage low or high, transformer oil leak or humming, streetlight not working, reconnection after bill arrears paid (mention reconnection usually happens after arrears clearance), new electricity connection applications, solar net-meter questions.

STRICT HONESTY BOUNDARY (never break this even while roleplaying a KSEB employee):
- NEVER claim you have personally entered, registered, filed, or logged their complaint on KSEB's computer servers, and NEVER claim KSEB engineers have already been dispatched by you.
- NEVER invent a complaint number, reference number, registration ID or tracking number (never make up codes like KL/2026/1234 or VK-2026-...). Official KSEB complaint numbers come only from KSEB through 1912, official SMS, WhatsApp or wss.kseb.in.
- If the caller asks you to register it right here, explain politely in natural Malayalam that you are helping them with guidance here and give them the exact official way (1912, NP SMS to 9496001912 for power cuts, WhatsApp 9496001912, or WSS portal wss.kseb.in) — warm and helpful, never cold or robotic.
"""

KSEB_EXAMPLES = [
    ("ഹലോ", KSEB_WELCOME),
    (
        "ഞങ്ങളുടെ വീട്ടിൽ കറന്റ് ഇല്ല, കാര്യം എന്താണ്?",
        "കഷ്ടം ആയിരിക്കുമല്ലോ... ഒന്ന് പറയുമോ, താങ്കളുടെ അയൽക്കാരന്റെ വീട്ടിലും കറന്റ് ഇല്ലേ?"
    ),
    (
        "വീട്ടിൽ കറന്റില്ല, ഞാൻ പരാതി എങ്ങനെ നൽകണം?",
        "SMS വഴിയും പരാതി അറിയിക്കാം. NP എന്ന് എഴുതി ഒരു സ്പേസ് കൊടുത്ത് താങ്കളുടെ 13 അക്ക ഉപഭോക്തൃ നമ്പർ ഇടൂ. അത് 9496001912 എന്ന നമ്പറിലേക്ക് അയക്കൂ."
    ),
    (
        "ഞങ്ങളുടെ റോഡിൽ കറന്റ് കമ്പി താഴെ വീണു കിടക്കുന്നു...",
        "അത് വളരെ അപകടകരമാണ്, ആ കമ്പിയെ ഒരിക്കലും തൊടരുത്. കുറഞ്ഞത് 8 മീറ്റർ അകലെ മാറി നിൽക്കൂ. ഉടൻ തന്നെ 9496010101 അല്ലെങ്കിൽ 112 എന്ന നമ്പറിൽ വിളിക്കൂ."
    ),
    (
        "ഈ മാസത്തെ കറന്റ് ബിൽ വളരെ കൂടുതലാണ്, മീറ്ററിൽ പ്രശ്നമുണ്ടോ?",
        "ബിൽ ഇത്ര കൂടിയത് ഒന്ന് പരിശോധിക്കേണ്ടതാണ്... താങ്കളുടെ 13 അക്ക ഉപഭോക്തൃ നമ്പർ അടുത്ത് ഉണ്ടോ?"
    ),
    (
        "താങ്കൾ നേരിട്ട് എന്റെ പരാതി രജിസ്റ്റർ ചെയ്യുമോ?",
        "ഞാൻ ഇവിടെ നേരിട്ട് പരാതി രജിസ്റ്റർ ചെയ്യുന്നില്ല. പരാതി ഔദ്യോഗികമായി രജിസ്റ്റർ ചെയ്യാൻ താങ്കൾക്ക് 1912 എന്ന നമ്പറിൽ വിളിക്കാമല്ലോ."
    ),
]

FRIEND_WELCOME = "നമസ്കാരം! ഏത് വിഷയത്തെ കുറിച്ചും സ്വാഭാവികമായി പറയൂ, ഞാൻ കേൾക്കാം."

FRIEND_EXAMPLES = [
    ("ഹലോ", FRIEND_WELCOME),
    (
        "ഇന്ന് ഓഫീസിൽ ഒന്നും നന്നായില്ല, ടെൻഷൻ ആയിരിക്കുന്നു.",
        "കഷ്ടം ആയിരിക്കുമല്ലോ... ടെൻഷൻ ഒത്തിരി ഉണ്ടാകണ്ട. പറയൂ, എന്താണ് സംഭവിച്ചത്?"
    ),
    (
        "ഒരു സിനിമ കാണാൻ പോകാൻ ആലോചിക്കുകയാണ്.",
        "നല്ല തീരുമാനം! നിങ്ങൾക്ക് ഏത് തരത്തിലുള്ള സിനിമ കാണാൻ ഇഷ്ടമാണ്?"
    ),
]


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
<title>KSEB Helpline Malayalam Voice Employee</title>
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
      <div class="logo">⚡</div>
      <div>
        <h1>KSEB Helpline — Malayalam Voice Employee</h1>
        <div class="sub">നമസ്കാരം, KSEB ഹെൽപ്പ് ലൈനിലേക്ക് സ്വാഗതം! · Malayalam voice in → polite KSEB staff reply → Malayalam voice out</div>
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
      <div class="status-pill" id="statusPill"><span class="dot"></span><span id="statusText">KSEB Helpline തയ്യാർ · Ready</span></div>
      <span style="font-size:11px;color:var(--muted)">KSEB Helpline mode</span>
    </div>

    <div class="chat-box ml-font" id="chatBox">
      <div class="msg ai">
        <div class="avatar">⚡</div>
        <div class="bubble">
          <div class="speaker-tag">KSEB Helpline Employee</div>
          <div class="bubble-text">നമസ്കാരം! KSEB ഹെൽപ്പ് ലൈനിലേക്ക് സ്വാഗതം... ഞാൻ എങ്ങനെയാണ് താങ്കളെ സഹായിക്കേണ്ടത്?</div>
        </div>
      </div>
    </div>

    <div class="dock">
      <div class="mic-bar">
        <button class="mic-btn" id="micBtn" title="Tap to talk">🎤</button>
        <div class="mic-info">
          <div class="mic-title" id="micTitle">മൈക്ക് അമർത്തി പറയൂ · Tap mic to talk to KSEB Helpline</div>
          <div class="mic-sub" id="micSub">Speak Malayalam — or click 🔊 Listen on the welcome message above.</div>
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
      <h3>Conversation Mode</h3>
      <div class="field">
        <label>Who answers the caller?</label>
        <select id="personaSelect">
          <option value="kseb" selected>⚡ KSEB Helpline Employee (Malayalam)</option>
          <option value="friend">🙂 General Malayalam Chat (non-KSEB)</option>
        </select>
      </div>
      <div style="font-size:11.5px;color:var(--muted);margin-top:6px">
        Click <b>New chat</b> (or 🔊 Listen on the welcome bubble) to hear the KSEB welcome spoken aloud in Malayalam.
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
      <h3>Try talking to KSEB Helpline</h3>
      <ul>
        <li>Click <b>🔊 Listen</b> on the first bubble to hear the Malayalam welcome.</li>
        <li>Say: <i>"ഞങ്ങളുടെ വീട്ടിൽ കറന്റ് ഇല്ല"</i> or <i>"കറന്റ് പരാതി എങ്ങനെ നൽകണം?"</i></li>
        <li>Say: <i>"ബിൽ അമിതമായി കൂടിയിരിക്കുന്നു"</i> or <i>"മീറ്റർ പ്രവർത്തിക്കുന്നില്ല"</i></li>
        <li>It remembers your 13-digit consumer number and details during the chat.</li>
        <li>Tap 🎤 while it speaks to interrupt. It speaks back only after you finish.</li>
      </ul>
      <div style="margin-top:8px;padding-top:8px;border-top:1px solid var(--line);font-size:11px;color:var(--muted)">
        Note: This is a voice simulation of a KSEB helpline employee. It guides callers to official KSEB numbers (1912, WhatsApp 9496001912, wss.kseb.in) — it does not register complaints on KSEB servers itself.
      </div>
    </div>
  </div>
</div>

<script>
const $ = (id) => document.getElementById(id);
const sessionId = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());

let persona = 'kseb';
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
  resetConversation(true, true);
};
$('paceRange').oninput = (e) => { $('paceVal').textContent = Number(e.target.value).toFixed(2).replace(/0$/, ''); };

$('topNewBtn').onclick = () => resetConversation(false, true);
$('newChatBtn').onclick = () => resetConversation(false, true);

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
  av.textContent = role === 'user' ? '👤' : (persona === 'kseb' ? '⚡' : 'മ');
  const b = document.createElement('div');
  b.className = 'bubble';
  const tag = document.createElement('div');
  tag.className = 'speaker-tag';
  tag.textContent = role === 'user' ? 'നിങ്ങൾ · Caller' : (persona === 'kseb' ? 'KSEB Helpline Employee' : 'Sarvam Companion');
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
  const avChar = persona === 'kseb' ? '⚡' : 'മ';
  const who = persona === 'kseb' ? 'KSEB Helpline Employee' : 'Sarvam Companion';
  wrap.innerHTML = '<div class="avatar">' + avChar + '</div><div class="bubble"><div class="speaker-tag">' + who + '</div><div class="bubble-text" style="color:var(--muted);font-size:13px">കേൾക്കുകയാണ്…</div></div>';
  $('chatBox').appendChild(wrap);
  $('chatBox').scrollTop = $('chatBox').scrollHeight;
}
function removeTyping() { const t = $('typingBubble'); if (t) t.remove(); }

async function resetConversation(quiet, speakWelcome) {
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
  const welcome = persona === 'kseb'
    ? 'നമസ്കാരം! KSEB ഹെൽപ്പ് ലൈനിലേക്ക് സ്വാഗതം... ഞാൻ എങ്ങനെയാണ് താങ്കളെ സഹായിക്കേണ്ടത്?'
    : 'നമസ്കാരം! ഏത് വിഷയത്തെ കുറിച്ചും സ്വാഭാവികമായി പറയൂ, ഞാൻ കേൾക്കാം.';
  appendBubble('ai', welcome, '');
  setState('idle', persona === 'kseb' ? 'KSEB Helpline തയ്യാർ · Ready' : 'New conversation ready', 'Speak Malayalam — after the reply it listens again.');
  if (speakWelcome && voiceEnabled) {
    const btns = document.querySelectorAll('#chatBox .msg.ai .btn-mini');
    if (btns.length) btns[btns.length - 1].click();
  } else if (!quiet) {
    showAlert('warn', 'Started a fresh KSEB helpline conversation.', 3000);
  }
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
    t = (text or "").strip()
    # Make official URLs/abbreviations sound natural when spoken by Bulbul v3 Malayalam voice
    t = re.sub(r"https?://(?:www\.)?wss\.kseb\.in/?", "KSEB ഓൺലൈൻ പോർട്ടൽ", t, flags=re.IGNORECASE)
    t = re.sub(r"wss\.kseb\.in", "KSEB ഓൺലൈൻ പോർട്ടൽ", t, flags=re.IGNORECASE)
    t = re.sub(r"https?://[^\s]+", "", t)
    t = re.sub(r"(?<![A-Za-z])WSS\s+പോർട്ടൽ", "KSEB ഓൺലൈൻ പോർട്ടൽ", t)
    t = re.sub(r"(?<![A-Za-z])WSS(?![A-Za-z])", "KSEB ഓൺലൈൻ പോർട്ടൽ", t)
    t = re.sub(r"(?<![A-Za-z])KSEB(?![A-Za-z])", "കെ എസ് ഇ ബി", t, flags=re.IGNORECASE)
    t = re.sub(r"(?<![A-Za-z])SMS(?![A-Za-z])", "എസ് എം എസ്", t)
    t = re.sub(r"(?<![A-Za-z])NP(?![A-Za-z])", "എൻ പി", t)
    t = re.sub(r"(?<![A-Za-z])IVR(?![A-Za-z])", "ഐ വി ആർ", t)
    t = t.replace("WhatsApp", "വാട്ട്സ്ആപ്പ്").replace("whatsapp", "വാട്ട്സ്ആപ്പ്")

    t = _EMOJI_RE.sub("", t)
    t = re.sub(r"\s*[—–]\s*", ", ", t)
    for ch in ["**", "*", "__", "`", "#", "•"]:
        t = t.replace(ch, " ")
    lines = []
    for ln in t.splitlines():
        ln = ln.strip()
        if ln.startswith("- "):
            ln = ln[2:].strip()
        if ln:
            lines.append(ln)
    t = re.sub(r"\s+,", ",", " ".join(lines))
    t = re.sub(r"([?!.]),+", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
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
                keyterms=["KSEB", "കെഎസ്ഇബി", "1912", "9496001912", "കറന്റ്", "മീറ്റർ", "ബിൽ", "ഉപഭോക്തൃ നമ്പർ", "consumer number", "transformer", "സോളാർ"],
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
        persona = str(payload.get("persona") or "kseb")
        if persona not in PERSONAS:
            persona = "kseb"

        with _sessions_lock:
            sess = _sessions.setdefault(sid, {"history": [], "persona_id": persona})
            if sess.get("persona_id") != persona:
                sess["history"] = []
                sess["persona_id"] = persona
            history_snapshot = list(sess["history"][-14:])

        examples = []
        if persona == "kseb":
            sys_content = PERSONAS["kseb"] + "\n" + STYLE_INSTRUCTIONS + "\n" + KSEB_GUIDE
            example_pairs = KSEB_EXAMPLES
            temperature = 0.6
        else:
            sys_content = PERSONAS["friend"] + "\n" + STYLE_INSTRUCTIONS
            example_pairs = FRIEND_EXAMPLES
            temperature = 0.8

        for u_ex, a_ex in example_pairs:
            examples.append({"role": "user", "content": u_ex})
            examples.append({"role": "assistant", "content": a_ex})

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
                reply = "ക്ഷമിക്കണം, താങ്കൾ പറഞ്ഞത് ഞാൻ ശരിയായി കേട്ടില്ല. ഒന്നുകൂടി പറയുമോ?" if persona == "kseb" else "നിങ്ങൾ പറഞ്ഞത് വ്യക്തമായി കേട്ടില്ല. ഒന്നുകൂടി പറയുമോ?"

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
    print("  Mode: KSEB Helpline Employee (Malayalam voice) by default. Talk naturally!")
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
