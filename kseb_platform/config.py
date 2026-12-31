"""Central configuration for the standalone KSEB support platform."""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
PKG_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
DEFAULT_DB_PATH = DATA_DIR / "kseb_platform.sqlite3"
MAPPING_XLSX_PATH = ROOT_DIR / "Voice2KSEB_Complaint_Mapping.xlsx"
MAPPING_SNAPSHOT_PATH = PKG_DIR / "data" / "master_mapping_snapshot.json"
WEB_DIR = PKG_DIR / "web"

STT_MODEL = "saaras:v4"
LLM_MODEL = "sarvam-105b-conversations"  # PRIMARY classifier LLM in Live Sarvam mode (unchanged).
# Optional LOCAL open-weight LLM via Ollama (offline, on the operator's PC).
# Sarvam stays primary whenever a SARVAM_API_KEY is configured; Ollama is used
# only when KSEB_LOCAL_LLM=1 enables it and Sarvam is absent/fails (see ai.py).
OLLAMA_DEFAULT_MODEL = "qwen3:4b"
OLLAMA_DEFAULT_BASE_URL = "http://127.0.0.1:11434"


def local_llm_enabled() -> bool:
    """True when the local Ollama LLM option is switched on via KSEB_LOCAL_LLM."""
    return os.environ.get("KSEB_LOCAL_LLM", "").strip().lower() in ("1", "true", "yes", "ollama", "fallback")


def ollama_model() -> str:
    return (os.environ.get("KSEB_OLLAMA_MODEL") or os.environ.get("OLLAMA_MODEL") or OLLAMA_DEFAULT_MODEL).strip() or OLLAMA_DEFAULT_MODEL


def ollama_base_url() -> str:
    return (os.environ.get("KSEB_OLLAMA_BASE_URL") or os.environ.get("OLLAMA_BASE_URL") or OLLAMA_DEFAULT_BASE_URL).strip().rstrip("/")


def local_llm_provider_label() -> str:
    return f"ollama:{ollama_model()}"
TTS_MODEL = "bulbul:v3"
# Verified against sarvamai SDK TextToSpeechSpeaker literals for model 'bulbul:v3' (37 plain speakers).
TTS_VOICES = {
    "shubh", "kavitha", "ishita", "shreya", "pooja", "gokul", "anand", "aditya",
    "ritu", "priya", "neha", "rahul", "rohan", "simran", "kavya", "roopa", "vijay",
    "varun", "tanya", "manan",
}
DEFAULT_TTS_VOICE = "shubh"
DEFAULT_TTS_PACE = 1.06  # brisk, conversational phone cadence inside Bulbul's 0.5–2.0 range

# Standalone platform complaint statuses (per Master Development Prompt section 9 & 11).
STATUSES = ("Registered", "Under Review", "In Progress", "Resolved", "Closed")

# Local reference prefix for our standalone prototype database.
# Always labelled: NOT an official KSEB complaint number.
LOCAL_REF_PREFIX = "VK"

VERIFIED_DATE_TODAY = "2026-12-21"
MAPPING_SOURCE_DATE = "2026-09-22"

SESSION_COOKIE_NAME = "vkseb_session"
SESSION_TTL_SECONDS = 12 * 60 * 60  # 12 hours
PBKDF2_ITERATIONS = 200_000


def clean_api_key_value(raw: str) -> str:
    """Normalize common copy/paste formats around a Sarvam subscription key (never logs it)."""
    v = (raw or "").strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("\"", "'"):
        v = v[1:-1].strip()
    # Strip optional trailing comment like `SARVAM_API_KEY=sk_... # my key`:
    for sep in (" #", "\t#"):
        if sep in v:
            v = v.split(sep, 1)[0].strip()
    # Some users paste "Bearer sk_..." from curl docs — SDK already sets api-subscription-key header:
    if v.lower().startswith("bearer "):
        v = v[len("bearer "):].strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("\"", "'"):
            v = v[1:-1].strip()
    return v.strip()


def read_dotenv_key(root_dir: Path | None = None) -> str:
    """Read SARVAM_API_KEY from `.env` in ROOT_DIR (or given dir) without touching os.environ."""
    base = root_dir if root_dir is not None else ROOT_DIR
    env_file = base / ".env"
    if not env_file.is_file():
        return ""
    try:
        text = env_file.read_text(encoding="utf-8-sig")
    except Exception:
        return ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        k_name, right = line.split("=", 1)
        if k_name.strip() == "SARVAM_API_KEY":
            val = clean_api_key_value(right)
            if val:
                return val
    return ""


def load_env_key() -> str:
    """Load SARVAM_API_KEY from process environment or .env next to project root.

    Standard precedence: an already-set non-empty process environment variable wins over `.env`.
    Never logs or returns the key to any frontend route.
    """
    env_file = ROOT_DIR / ".env"
    if env_file.is_file():
        val = read_dotenv_key(ROOT_DIR)
        if val and not os.environ.get("SARVAM_API_KEY", "").strip():
            os.environ["SARVAM_API_KEY"] = val
    return clean_api_key_value(os.environ.get("SARVAM_API_KEY", ""))


OFFICIAL_CHANNELS = {
    "helpline_kerala": "1912",
    "helpline_outside_kerala": "0471-2555544",
    "cloud_telephony_ivr_whatsapp": "9496001912",
    "emergency_electrical": "9496010101",
    "emergency_fire_rescue": "112",
    "wss_url": "https://wss.kseb.in/",
    "wss_complaint_form_url": "https://wss.kseb.in/selfservices/showAnonymousComplaint.do",
    "official_email": "ccc@kseb.in",
}
