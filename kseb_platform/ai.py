"""Sarvam AI integration (Saaras v4 STT, Bulbul v3 TTS, Sarvam LLM) with clean Mock fallback.

- When `SARVAM_API_KEY` is empty (or `KSEB_FORCE_MOCK_AI=1`), runs in Mock mode:
  * STT does NOT pretend to recognize speech: returns empty transcript with clear Malayalam
    explanation + `simulated`/`mock` flags. Tests and demos can pass explicit `mock_transcript`
    (labelled simulated) to exercise the text pipeline through the STT endpoint.
  * TTS returns `audio_b64=""` with `provider="mock"`, `simulated=True` — the UI shows text and
    says honestly that Malayalam voice synthesis needs SARVAM_API_KEY (never claims audio is real).
- Never imports `sarvamai` unless real mode is used (so platform works with stdlib-only Python).
- Optional LOCAL LLM: with `KSEB_LOCAL_LLM=1`, an open-weight model served by Ollama on this PC
  (default `qwen3:4b` at http://127.0.0.1:11434) classifies when Sarvam is not configured, or as a
  fallback if the Sarvam call fails. Sarvam remains PRIMARY whenever a key is configured.
- In Live mode (`SARVAM_API_KEY` set), `sarvam-105b-conversations` is the PRIMARY classifier brain
  (`llm_classify_issue`, plus `llm_disambiguate_choice` for candidate subtype choices). It NEVER
  directly changes workflow state, NEVER decides verification, and NEVER creates complaints —
  `engine.py` binds validated IDs through the locked Master Mapping state machine.
- Auth failures: Sarvam returns HTTP 403 (`invalid_api_key_error`) for missing/malformed/unknown
  keys, HTTP 402 (`insufficient_quota_error`) for empty credits. Errors are sanitized so raw
  headers/request dumps never hit API JSON or UI text, and TTS/STT/LLM failures never fake audio or transcripts.
"""

from __future__ import annotations

import base64
import json
import re
import threading
import os
import time
from typing import Any

from .config import (
    DEFAULT_TTS_PACE,
    DEFAULT_TTS_VOICE,
    LLM_MODEL,
    STT_MODEL,
    TTS_VOICES,
    TTS_MODEL,
    clean_api_key_value,
    load_env_key,
    local_llm_enabled as _env_local_llm_enabled,
    local_llm_provider_label,
    ollama_base_url,
    ollama_model,
)


def extract_api_error_details(exc: Exception) -> dict[str, Any]:
    """Pull status_code / error.code / short message / request_id from Sarvam SDK ApiError.

    Never returns response headers or raw request dumps (prevents dumping 'headers: {...}' into UI).
    """
    status = getattr(exc, "status_code", None)
    if not isinstance(status, int):
        status = getattr(exc, "status", None)
        if not isinstance(status, int):
            status = None
    body = getattr(exc, "body", None)
    code = ""
    message = ""
    req_id = ""
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            code = str(err.get("code") or err.get("type") or "")
            message = str(err.get("message") or "")
            req_id = str(err.get("request_id") or "")
        elif isinstance(err, str):
            message = err
        if not message and isinstance(body.get("detail"), str):
            message = str(body.get("detail"))
        if not req_id:
            req_id = str(body.get("request_id") or "")
    raw = str(exc or "")
    if (not code or not message or status is None) and raw:
        if not code:
            m_code = re.search(r"['\"]code['\"]\s*:\s*['\"]([A-Za-z0-9_]+)['\"]", raw)
            if m_code:
                code = m_code.group(1)
        if not message:
            m_msg = re.search(r"['\"]message['\"]\s*:\s*['\"]([^'\"]{3,160})['\"]", raw)
            if m_msg:
                message = m_msg.group(1)
        if not req_id:
            m_req = re.search(r"['\"]request_id['\"]\s*:\s*['\"]([A-Za-z0-9_\-]+)['\"]", raw)
            if m_req:
                req_id = m_req.group(1)
        if status is None:
            m_st = re.search(r"status_code[:=]\s*(\d{3})", raw)
            if m_st:
                status = int(m_st.group(1))
    clean_msg = (message or "").split("headers:")[0].strip()[:160]
    return {"status_code": status, "code": code[:80], "message": clean_msg, "request_id": req_id[:80]}


def api_error_kind(exc: Exception, info: dict[str, Any] | None = None) -> str:
    """Classify Sarvam exception into actionable categories for tester guidance."""
    info = info or extract_api_error_details(exc)
    st = info.get("status_code")
    code = (info.get("code") or "").lower()
    msg = (info.get("message") or "").lower()
    ename = type(exc).__name__.lower()
    if code == "insufficient_quota_error" or st == 402:
        return "no_credits"
    if code == "invalid_api_key_error" or "invalid or missing authentication credentials" in msg or "api key is invalid" in msg or st == 401:
        return "invalid_api_key"
    if st == 429 or "rate_limit" in code:
        return "rate_limit"
    if st == 403:
        return "permission_denied"
    if "timeout" in ename:
        return "timeout"
    if "connection" in ename or "network" in ename or isinstance(exc, OSError):
        return "network"
    return "other"


def friendly_error_summary(exc: Exception) -> str:
    """Compact non-header error summary for `last_llm_error` / `llm_error_note`."""
    info = extract_api_error_details(exc)
    kind = api_error_kind(exc, info)
    if kind == "invalid_api_key":
        return "HTTP 403 invalid_api_key_error: Invalid or missing authentication credentials"
    st_part = f"HTTP {info['status_code']} " if info.get("status_code") else ""
    if info.get("code") or info.get("message"):
        msg = (info.get("message") or "").strip()
        tail = f": {msg}" if msg else ""
        return (st_part + (info.get("code") or "API error") + tail)[:200]
    txt = str(exc or "").split("headers:")[0].strip().replace("\n", " ")[:100]
    return f"{type(exc).__name__}: {txt}" if txt else type(exc).__name__


def friendly_ai_error_ml(exc: Exception) -> str:
    """Clear Malayalam explanation for TESTER status/error fields (never bot spoken reply)."""
    kind = api_error_kind(exc)
    return message_ml_for_kind(kind, exc)


def message_ml_for_kind(kind: str, exc: Exception | None = None) -> str:
    if kind == "invalid_api_key":
        return (
            "SARVAM_API_KEY Sarvam സെർവർ അംഗീകരിച്ചില്ല (HTTP 403 invalid_api_key_error — Invalid or missing authentication credentials). "
            "API കീ അസാധുവാണ്, റദ്ദാക്കപ്പെട്ടതാണ്, അല്ലെങ്കിൽ മാസ്ക് ചെയ്ത ഭാഗം ഉൾപ്പെടെ മാത്രം കോപ്പി ചെയ്തതാണ്. "
            "Sarvam Key Management (indus.sarvam.ai/key-management)-ൽ നിന്ന് പുതിയ API Subscription Key ഉണ്ടാക്കി, "
            ".env-ൽ SARVAM_API_KEY=sk_... ആയി (Bearer പണിയേണ്ട) ഇട്ട് run_platform.py വീണ്ടും റൺ ചെയ്യൂ."
        )
    if kind == "no_credits":
        return (
            "Sarvam ക്രെഡിറ്റ് ബാലൻസ് തീർന്നു (HTTP 402 insufficient_quota_error — No credits available). "
            "Sarvam Dashboard → Settings → Billing-ൽ ക്രെഡിറ്റ് ചേർക്കൂ — ഇത് കീയുടെ അംഗീകാര പ്രശ്നമല്ല."
        )
    if kind == "rate_limit":
        return "Sarvam റേറ്റ് ലിമിറ്റ് (HTTP 429) — കുറച്ച് സമയം കാത്തിരുന്ന് വീണ്ടും ശ്രമിക്കൂ."
    if kind == "permission_denied":
        return "Sarvam ഈ റിസോഴ്സിനുള്ള ആക്സസ് അംഗീകരിച്ചില്ല (HTTP 403). കീയ്ക്ക് ഈ മോഡൽ ഉപയോഗിക്കാനുള്ള അനുമതി/ടയർ ഉണ്ടെന്ന് Dashboard-ൽ പരിശോധിക്കൂ."
    if kind == "timeout":
        return "Sarvam API-ൽ നിന്ന് സമയത്തിനകം മറുപടി ലഭിച്ചില്ല (timeout) — നെറ്റ്‌വർക്ക് പരിശോധിച്ച് വീണ്ടും ശ്രമിക്കൂ."
    if kind == "network":
        return "Sarvam സെർവറുമായി ബന്ധപ്പെടാൻ കഴിഞ്ഞില്ല (network error) — ഇന്റർനെറ്റ് കണക്ഷൻ പരിശോധിക്കൂ."
    ename = type(exc).__name__ if exc is not None else "API error"
    return f"Sarvam സേവനം താത്കാലികമായി പ്രശ്നമുണ്ട് ({ename}) — ടെക്സ്റ്റ് മറുപടി തുടരും; വീണ്ടും ശ്രമിക്കൂ അല്ലെങ്കിൽ ടെക്സ്റ്റ് ടൈപ്പ് ചെയ്യൂ."

STT_KEYTERMS = [
    "KSEB", "കെഎസ്ഇബി", "കെ എസ് ഇ ബി", "1912", "9496001912", "9496010101",
    "ഉപഭോക്തൃ നമ്പർ", "consumer number", "transformer", "ട്രാൻസ്ഫോർമർ", "മീറ്റർ", "ബിൽ",
    "സോളാർ", "തെരുവ് വിളക്ക്", "സർവീസ് വയർ", "ഓൺഷിപ്പ് ചെയേഞ്ച്", "ownership change",
]

ALLOWED_STT_EXTS = {".webm", ".wav", ".mp3", ".m4a", ".mp4", ".ogg", ".opus", ".flac", ".aac"}


def clean_for_speech(text: str) -> str:
    """Prepare spoken Malayalam for Bulbul TTS (also safe as browser speechSynthesis input).

    Removes URLs, bare domains, markdown, reference-code dashes, screen/form jargon, and
    maps common abbreviations to natural Malayalam pronunciation (never reads 'w-s-s-dot-k-s-e-b').
    """
    t = (text or "").strip()
    if not t:
        return ""

    # Turn VK/GD reference codes into natural spoken Malayalam (no long 'പൂജ്യം' chains):
    from .voice_persona import speak_ref_ml as _sp_ref
    t = re.sub(r"\b(?:VK|GD)-\d{1,4}-[A-Za-z0-9\-]+\b", lambda m: f" {_sp_ref(m.group(0))} ", t)
    t = re.sub(r"\bFIC[-\s]*\d+\b", " ഡെമോ ഓഫീസ് ", t)

    # URLs & bare domains:
    t = re.sub(r"https?://[^\s\)\,]+", " ഡബ്ല്യു എസ് എസ് ഔദ്യോഗിക വെബ്സൈറ്റ് ", t)
    t = re.sub(r"(?:www\.)?(?:wss\.)?kseb\.in\S*", " ഡബ്ല്യു എസ് എസ് ഔദ്യോഗിക വെബ്സൈറ്റ് ", t)

    # Never speak UI instructions or internal mapping group codes on a phone:
    for bad in ("Group A", "Group B", "SIMULATED", "SYNTHETIC", "FICTIONAL", "official_application_submitted"):
        t = t.replace(bad, "")

    # Strip markdown & structural punctuation that TTS otherwise reads aloud:
    t = t.replace("**", "").replace("*", "").replace("`", "").replace("'", "").replace('"', "")
    t = t.replace("—", ", ").replace("–", ", ").replace("|", ". ")
    t = t.replace("…", ", ").replace("...", ", ")
    t = re.sub(r"^[#>\-\s]+", "", t, flags=re.MULTILINE)
    t = t.replace("•", ", ").replace("✓", "").replace("✔", "").replace("📞", "").replace("🎙️", "").replace("🔎", "").replace("💾", "").replace("✅", "")
    t = re.sub(r"[\r\n]+", ". ", t)
    t = t.replace("(", ", ").replace(")", ", ")
    t = re.sub(r"(?:,\s*){2,}", ", ", t)
    t = re.sub(r"\s+([,.?!])", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ,")

    # Abbreviations -> Malayalam letters so pronunciation is crystal clear:
    t = re.sub(r"\bKSEB\b", "കെ എസ് ഇ ബി", t)
    t = re.sub(r"\bWhatsApp\b", "വാട്ട്‌സാപ്പ്", t, flags=re.I)
    t = re.sub(r"\bSMS\b", "മെസ്സേജ്", t)
    t = re.sub(r"\bWSS\b", "ഡബ്ല്യു എസ് എസ്", t)
    t = re.sub(r"\bIVR\b", "ഐ വി ആർ", t)
    t = t.replace("ഡബ്ല്യു എസ് എസ് ഡബ്ല്യു എസ് എസ്", "ഡബ്ല്യു എസ് എസ്")

    if len(t) > 1800:
        cut = t[:1800]
        last_dot = max(cut.rfind(". "), cut.rfind("? "))
        t = cut[: last_dot + 1] if last_dot > 800 else cut
    out = t.strip(" ,")
    return out + ("." if out and out[-1] not in ".?" else "")


class SarvamGateway:
    """Thread-safe lazy Sarvam client wrapper."""

    def __init__(self, api_key: str | None = None, force_mode: str | None = None):
        env_had_key = bool(os.environ.get("SARVAM_API_KEY", "").strip())
        if force_mode in ("mock", "sarvam"):
            self.mode = force_mode
            raw_k = api_key if api_key is not None else load_env_key()
        else:
            raw_k = api_key if api_key is not None else load_env_key()
            if os.environ.get("KSEB_FORCE_MOCK_AI") == "1" or not raw_k:
                self.mode = "mock"
            else:
                self.mode = "sarvam"
        self._api_key = clean_api_key_value(raw_k or "")
        self._key_source_label = (
            "explicit constructor argument" if api_key is not None else
            ("OS / PowerShell environment variable (overrides .env)" if env_had_key else
             (".env file (loaded into process)" if self._api_key else "none (no key loaded)"))
        )
        self._client = None
        self._lock = threading.Lock()
        self.last_llm_error: str | None = None
        self.last_key_issue: dict[str, Any] | None = None

    def local_llm_enabled(self) -> bool:
        """True when the opt-in local Ollama LLM is enabled (KSEB_LOCAL_LLM=1)."""
        return _env_local_llm_enabled()

    def _ollama_chat_content(self, messages: list[dict[str, str]]) -> str:
        """One local Ollama chat call (stdlib urllib, native /api/chat, JSON format).
        Returns the assistant text; raises RuntimeError/OSError on any local failure
        (Ollama not running, model not pulled, timeout) so callers fall back honestly."""
        import urllib.request

        base = ollama_base_url()
        model = ollama_model()
        try:
            timeout = float(os.environ.get("KSEB_LOCAL_LLM_TIMEOUT") or 60)
        except ValueError:
            timeout = 60.0
        timeout = max(5.0, min(timeout, 300.0))
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.0},
        }
        req = urllib.request.Request(
            f"{base}/api/chat",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception as exc:
            raise RuntimeError(
                f"Ollama local LLM unavailable ({local_llm_provider_label()} at {base}; "
                f"is Ollama running and the model pulled?): {friendly_error_summary(exc)}"
            ) from exc
        content = str(((data.get("message") or {}).get("content") or data.get("response") or "")).strip()
        if not content:
            raise RuntimeError(f"Ollama local LLM returned empty content ({local_llm_provider_label()} at {base})")
        return content

    def _client_instance(self):
        if self.mode != "sarvam":
            raise RuntimeError("Sarvam AI is in mock mode — SARVAM_API_KEY is not configured.")
        with self._lock:
            if self._client is None:
                try:
                    from sarvamai import SarvamAI
                except ImportError as exc:
                    raise RuntimeError(
                        "sarvamai package is not installed. Run `pip install sarvamai` to enable live voice, or use Mock mode."
                    ) from exc
                self._client = SarvamAI(api_subscription_key=self._api_key)
            return self._client

    def health(self) -> dict[str, Any]:
        import os
        local_on = self.local_llm_enabled()
        llm_cls_on = os.environ.get("KSEB_LLM_CLASSIFY", "1") != "0" and (self.mode == "sarvam" or local_on)
        if self.mode == "sarvam" and llm_cls_on:
            classifier_label = LLM_MODEL
        elif local_on and llm_cls_on:
            classifier_label = local_llm_provider_label()
        elif self.mode != "sarvam":
            classifier_label = "keyword_rules"
        else:
            classifier_label = "keyword_rules (LLM disabled via KSEB_LLM_CLASSIFY=0)"
        if self.mode == "sarvam":
            provider = "Sarvam AI (Saaras v4 STT / Bulbul v3 TTS / sarvam-105b-conversations LLM)"
            if local_on:
                provider += " + local Ollama fallback"
        elif local_on:
            provider = f"Local Ollama LLM ({local_llm_provider_label()} at {ollama_base_url()}) for classification; Sarvam STT/TTS in Mock (no SARVAM_API_KEY)"
        else:
            provider = "Mock (SARVAM_API_KEY not set)"
        return {
            "mode": self.mode,
            "stt_ready": self.mode == "sarvam",
            "tts_ready": self.mode == "sarvam",
            "llm_ready": self.mode == "sarvam" or local_on,
            "llm_model": LLM_MODEL,
            "local_llm_enabled": local_on,
            "local_llm_model": local_llm_provider_label() if local_on else "",
            "local_llm_base_url": ollama_base_url() if local_on else "",
            "stt_model": STT_MODEL,
            "tts_model": TTS_MODEL,
            "llm_classifier_enabled": llm_cls_on,
            "classifier_label": classifier_label,
            "provider": provider,
            "last_key_issue": self.last_key_issue,
            "key_warning_ml": (self.last_key_issue.get("message_ml") if self.last_key_issue else ""),
            "message_ml": (
                "ശബ്ദം കേൾക്കാൻ (Saaras v4) കൂടി മലയാളം ശബ്ദം സംസാരിക്കാൻ (Bulbul v3) കൂടി Sarvam AI റെഡിയാണ്."
                if self.mode == "sarvam" else
                "SARVAM_API_KEY ക്രമീകരിച്ചിട്ടില്ല — അതിനാൽ ഇപ്പോൾ Mock ടെക്സ്റ്റ് മോഡിലാണ്. ടൈപ്പ് ചെയ്തോ ഡെമോ ഫ്രേസുകൾ ഉപയോഗിച്ചോ പ്ലാറ്റ്ഫോം പരിശോധിക്കാം."
            ),
        }

    def _note_api_exception(self, exc: Exception) -> None:
        """Remember user-relevant key/quota problems so /api/health can show honest warnings offline."""
        kind = api_error_kind(exc)
        if kind in ("invalid_api_key", "no_credits", "permission_denied"):
            info = extract_api_error_details(exc)
            self.last_key_issue = {
                "kind": kind,
                "code": info.get("code") or ("invalid_api_key_error" if kind == "invalid_api_key" else ""),
                "status_code": info.get("status_code"),
                "message_ml": message_ml_for_kind(kind, exc),
                "request_id": info.get("request_id") or "",
            }

    def key_diagnostics(self) -> dict[str, Any]:
        """Non-secret diagnostic facts about which key value was loaded and common pitfalls.

        Never returns the API key value or any substring of it — only lengths and booleans.
        """
        from . import config as _cfg
        dotenv_key = _cfg.read_dotenv_key(_cfg.ROOT_DIR)
        os_env_present = bool(os.environ.get("SARVAM_API_KEY", "").strip())
        env_differs = bool(os_env_present and dotenv_key and clean_api_key_value(os.environ.get("SARVAM_API_KEY", "")) != dotenv_key)
        txt_env_exists = (_cfg.ROOT_DIR / ".env.txt").is_file()
        active_key = self._api_key or ""
        warnings_ml: list[str] = []
        if env_differs:
            warnings_ml.append(
                "ശ്രദ്ധിക്കൂ: Windows environment-ൽ ഒരു പഴയ/മറ്റൊരു SARVAM_API_KEY സെറ്റ് ചെയ്തിട്ടുണ്ട് — അത് .env ഫയലിലെ മൂല്യത്തെ മറികടക്കുന്നു (process environment ഓവർറൈഡ് ചെയ്യും)! "
                "പുതിയ PowerShell വിൻഡോ തുറക്കൂ അല്ലെങ്കിൽ പഴയ environment വാല്യു ക്ലിയർ ചെയ്ത് run_platform.py റൺ ചെയ്യൂ."
            )
        if txt_env_exists:
            warnings_ml.append("റിപോസിറ്ററി ഫോൾഡറിൽ `.env.txt` കാണുന്നു — ഫയലിന്റെ പേര് `.env` ആണെന്ന് ഉറപ്പാക്കൂ (അല്ലെങ്കിൽ `.env` ഫയൽ വായിക്കപ്പെടില്ല).")
        if active_key and not active_key.startswith("sk_"):
            warnings_ml.append("ലോഡ് ആയ കീ `sk_` എന്നതിൽ തുടങ്ങുന്നില്ല — Sarvam Key Management-ൽ നിന്ന് പൂർണ്ണമായ Subscription Key കോപ്പി ചെയ്തതാണോയെന്ന് പരിശോധിക്കൂ (ജനറേറ്റ് ചെയ്യുമ്പോൾ ഒരിക്കൽ മാത്രമേ പൂർണ്ണമായ key കാണിച്ചിരിക്കുക).")
        return {
            "key_present": bool(active_key),
            "key_length": len(active_key),
            "starts_with_sk": active_key.startswith("sk_"),
            "has_internal_whitespace": bool(re.search(r"\s", active_key)),
            "key_source": self._key_source_label,
            "os_env_var_non_empty": os_env_present,
            "dotenv_file_key_present": bool(dotenv_key),
            "dotenv_len_differs_from_active": bool(dotenv_key and len(dotenv_key) != len(active_key)),
            "dotenv_differs_from_env_value": env_differs,
            "env_txt_file_present": txt_env_exists,
            "warnings_ml": warnings_ml,
        }

    def check_api_key(self) -> dict[str, Any]:
        """Explicit user-triggered API key test (1 tiny sarvam-105b-conversations call in Live mode).

        Never calls Sarvam in Mock mode. Returns safe diagnostic booleans/lengths only — never the key.
        """
        diag = self.key_diagnostics()
        if self.mode != "sarvam":
            return {
                "key_valid": False,
                "mode": self.mode,
                "checked_api": False,
                "key_diag": diag,
                "message_ml": (
                    "ഇപ്പോൾ Mock മോഡിലാണ് (ഈ സർവർ പ്രോസസ്സിൽ സാധുവായ SARVAM_API_KEY ലോഡ് ആയിട്ടില്ല) — അതിനാൽ LLM ടെസ്റ്റ് ചെയ്യുന്നില്ല. "
                    "SARVAM_API_KEY കൃത്യമായി സെറ്റ് ചെയ്ത് run_platform.py വീണ്ടും റൺ ചെയ്ത ശേഷം ഈ ബട്ടൺ അമർത്തൂ."
                ),
            }
        self.last_llm_error = None
        res = self.llm_classify_issue(
            "വീട്ടിൽ കറന്റില്ല",
            catalogue_text="category_id=1 NO POWER subcategory_id=1 NO POWER",
            allowed_category_ids=[1],
            allowed_subcategory_ids=[1],
        )
        if res is not None:
            self.last_key_issue = None
            return {
                "key_valid": True,
                "mode": self.mode,
                "checked_api": True,
                "llm_model": LLM_MODEL,
                "key_diag": diag,
                "message_ml": f"✔ API കീ സാധുവാണ്! {LLM_MODEL} ലൈവിൽ പ്രവർത്തിക്കുന്നു — കോൾ ടെസ്റ്റിൽ ഈ മോഡൽ ക്ലാസിഫൈ ചെയ്യും.",
            }
        msg_ml = (self.last_key_issue or {}).get("message_ml") or message_ml_for_kind("other", None)
        if self.last_llm_error and not (self.last_key_issue):
            msg_ml = f"API ടെസ്റ്റ് വിജയിച്ചില്ല ({self.last_llm_error}). API കീയും credits/tier അവകാശവും പരിശോധിക്കൂ."
        return {
            "key_valid": False,
            "mode": self.mode,
            "checked_api": True,
            "key_diag": diag,
            "llm_error_summary": self.last_llm_error,
            "request_id": (self.last_key_issue or {}).get("request_id", ""),
            "message_ml": msg_ml,
        }

    def transcribe(
        self,
        *,
        audio_b64: str = "",
        filename: str = "voice.webm",
        mime_type: str = "audio/webm",
        mock_transcript: str | None = None,
    ) -> dict[str, Any]:
        """Transcribe audio (real Sarvam mode) or simulate explicitly when `mock_transcript` is provided.

        `mock_transcript` is an EXPLICIT simulation from the UI/test suite (labelled simulated) —
        never used silently to fabricate what someone said into the microphone.
        """
        if mock_transcript is not None:
            return {
                "transcript": str(mock_transcript).strip(),
                "provider": "simulated_stt_test_harness",
                "simulated": True,
                "mock_mode": self.mode == "mock",
                "ms": 0,
            }
        if self.mode == "mock":
            return {
                "transcript": "",
                "provider": "mock",
                "simulated": True,
                "mock_mode": True,
                "error_ml": "Mock മോഡിൽ മൈക്രോഫോൺ ഓഡിയോയിൽ നിന്ന് യഥാർത്ഥ തിരിച്ചറിയൽ നടത്താൻ കഴിയില്ല — Malayalam STT-ക്കായി SARVAM_API_KEY വേണം.",
                "ms": 0,
            }
        try:
            raw = base64.b64decode(audio_b64 or "")
        except Exception:
            raise ValueError("Invalid base64 audio.")
        if not raw:
            raise ValueError("Empty audio payload.")
        ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ".webm"
        if ext not in ALLOWED_STT_EXTS:
            ext = ".webm"
        mt = (mime_type or "audio/webm").split(";")[0].strip() or "audio/webm"
        t0 = time.time()
        try:
            resp = self._client_instance().speech_to_text.transcribe(
                file=(f"voice{ext}", raw, mt),
                model=STT_MODEL,
                language_code="ml-IN",
                mode="codemix",
                keyterms=STT_KEYTERMS,
                request_options={"timeout_in_seconds": 60},
            )
        except Exception as exc:
            self._note_api_exception(exc)
            raise
        self.last_key_issue = None
        return {
            "transcript": (getattr(resp, "transcript", None) or "").strip(),
            "provider": f"Sarvam {STT_MODEL}",
            "simulated": False,
            "mock_mode": False,
            "ms": int((time.time() - t0) * 1000),
        }

    def synthesize(self, text: str, voice: str = DEFAULT_TTS_VOICE, pace: float = DEFAULT_TTS_PACE) -> dict[str, Any]:
        clean = clean_for_speech(text)
        if not clean:
            return {"audio_b64": "", "mime_type": "audio/wav", "provider": "mock", "simulated": True, "ms": 0}
        if self.mode == "mock":
            return {
                "audio_b64": "",
                "mime_type": "audio/wav",
                "provider": "mock",
                "simulated": True,
                "ms": 0,
                "note_ml": "Mock TTS ആയതിനാൽ Sarvam ഓഡിയോ ഉണ്ടാക്കിയിട്ടില്ല — യഥാർത്ഥ Bulbul v3 മലയാളം ശബ്ദം കേൾക്കാൻ SARVAM_API_KEY ചേർക്കുക (ടെസ്റ്റ് ബെഞ്ചിൽ ബ്രൗസർ ശബ്ദം പ്രത്യേകം ലേബൽ ചെയ്ത് കേൾക്കാം).",
            }
        safe_voice = voice if voice in TTS_VOICES else DEFAULT_TTS_VOICE
        safe_pace = max(0.5, min(2.0, float(pace or 1.0)))
        t0 = time.time()
        try:
            resp = self._client_instance().text_to_speech.convert(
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
        except Exception as exc:
            self._note_api_exception(exc)
            raise
        self.last_key_issue = None
        audios = getattr(resp, "audios", None) or []
        return {
            "audio_b64": audios[0] if audios else "",
            "mime_type": "audio/wav",
            "provider": f"Sarvam {TTS_MODEL} ({safe_voice})",
            "simulated": False,
            "ms": int((time.time() - t0) * 1000),
        }

    def llm_disambiguate_choice(
        self,
        user_text: str,
        *,
        allowed_category_ids: list[int],
        allowed_subcategory_ids: list[int],
        candidates_context: str,
    ) -> dict[str, Any] | None:
        """Optional LLM pick STRICTLY from backend-supplied candidate IDs. Never used in mock mode.

        Returns dict with validated category_id/subcategory_id or None if invalid/unavailable.
        """
        if self.mode != "sarvam":
            return None
        sys_prompt = (
            "You are a Malayalam electricity support classifier helper. Choose ONLY IDs from the given candidate lists. "
            "If unsure return nulls. Never invent category or subcategory IDs. Return JSON only like "
            '{"category_id": 12, "subcategory_id": 41}. Allowed category ids: ' + json.dumps(allowed_category_ids)
            + ". Allowed subcategory ids: " + json.dumps(allowed_subcategory_ids)
            + ".\nCandidates:\n" + candidates_context[:3000]
        )
        try:
            resp = self._client_instance().chat.completions(
                model=LLM_MODEL,
                messages=[
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_text[:600]},
                ],
                temperature=0.0,
                max_tokens=300,
                response_format={"type": "json_object"},
                request_options={"timeout_in_seconds": 20},
            )
            content = (resp.choices[0].message.content or "").strip()
            m = re.search(r"\{.*\}", content, flags=re.S)
            if not m:
                return None
            data = json.loads(m.group(0))
            cid = data.get("category_id")
            sid = data.get("subcategory_id")
            cid_ok = cid in allowed_category_ids if cid is not None else None
            sid_ok = sid in allowed_subcategory_ids if sid is not None else None
            if cid_ok is False or sid_ok is False:
                return None
            return {"category_id": cid, "subcategory_id": sid}
        except Exception as exc:
            # LLM helper failures must NEVER break deterministic backend workflow
            self.last_llm_error = friendly_error_summary(exc)
            self._note_api_exception(exc)
            return None

    def llm_classify_issue(
        self,
        user_text: str,
        *,
        catalogue_text: str,
        allowed_category_ids: list[int],
        allowed_subcategory_ids: list[int],
        context_hint: str = "",
    ) -> dict[str, Any] | None:
        """Classify spoken Malayalam/Manglish caller text into Master Mapping category & subcategory IDs via LLM.

        Uses Sarvam `sarvam-105b-conversations` (reasoning OFF by default on this model per Sarvam SDK,
        tuned for real-time voice agents) with `response_format={"type": "json_object"}`.

        Honesty contract:
        - Returns `None` ONLY on unavailability/failure (Mock mode, disabled env, network/SDK error,
          unparseable response, or LLM hallucinating a category_id outside `allowed_category_ids`),
          and records a short explanation in `self.last_llm_error` for honest UI/test-bench display.
        - Returns a dict (with possibly None IDs if the LLM found the utterance unclear/not electricity)
          when the LLM actually answered — never invents a classification on its behalf.
        """
        import os
        self.last_llm_error = None
        local_on = self.local_llm_enabled()
        if os.environ.get("KSEB_LLM_CLASSIFY", "1") == "0":
            self.last_llm_error = "LLM classifier disabled via KSEB_LLM_CLASSIFY=0"
            return None
        if self.mode != "sarvam" and not local_on:
            self.last_llm_error = "Mock mode (SARVAM_API_KEY not set) — LLM not called"
            return None
        if not (user_text or "").strip():
            _prov = LLM_MODEL if self.mode == "sarvam" else local_llm_provider_label()
            return {"category_id": None, "subcategory_id": None, "confidence": 0.0, "is_immediate_emergency": False, "provider": _prov, "ms": 0}

        sys_prompt = (
            "You are the spoken Malayalam telephone intent classifier for a Kerala State Electricity Board (KSEB) voice agent.\n"
            "Your ONLY task: read the caller's utterance (in Malayalam script, Manglish / romanised Malayalam, English, or code-mixed speech) "
            "and match its REAL MEANING to ONE official category_id and, when clearly implied, ONE subcategory_id from the Master Mapping catalogue below.\n\n"
            "STRICT RULES:\n"
            "1. Understand everyday spoken Malayalam meaning first — callers rarely use textbook words. Examples:\n"
            "   - 'കറന്റ് വന്നിട്ടില്ല' / 'മൂന്ന് ദിവസമായി കറന്റില്ല' / 'ലൈറ്റ് ഇല്ല' -> NO POWER category (cat ordinal 1), specific phase sub if they mention one phase vs all phases.\n"
            "   - 'പോൾ ചായ്ന്നു കിടക്കുന്നു' / 'പോൾ ഒത്തിരി ചരിഞ്ഞു' -> POLE LEANING /SLANTED (cat ordinal 3, public report).\n"
            "   - 'കമ്പി പൊളിഞ്ഞ് ഇറങ്ങി' / 'വയർ താഴേക്ക് തൂങ്ങുന്നു' in public road -> LINE LOW LYING (cat ordinal 2, public report).\n"
            "2. Routing honesty — Group A home/consumer faults (own house electricity not coming, home voltage low/high/fluctuating, repeated home cuts, home meter burnt/faulty, home service wire from pole to meter loose/broken/low) are categories 1, 5, 6, 7, 8 (consumer complaint flow).\n"
            "   Public road/street pole, overhead public line, public distribution transformer, street light faults (NOT inside caller's home meter/wire) are categories 2, 3, 4, 9 public report subs.\n"
            "3. Guidance vs Complaint — NEVER label an application/service request or billing doubt as a 'NO POWER' fault:\n"
            "   - Applying for NEW connection -> cat 14 sub NEW CONNECTION (subcategory_id for NEW CONNECTION).\n"
            "   - Applying for a change to an existing connection (ownership/name change to new buyer, load increase/decrease, tariff change, phase conversion to three phase, meter shifting, S/W realignment, pole shifting, reconnection after disconnection, temporary disconnection, temporary extension, interim bill, dismantling) -> cat 13 SERVICE AT DOORSTEPS exact sub!\n"
            "   - Complaining that an ALREADY APPLIED service request is DELAYED (applied earlier for new connection / meter shifting / load change / ownership change etc. and it has not happened yet) -> cat 17 GRIEVANCE ON SERVICE REQUEST matching 'DELAY IN ...' sub — NOT cat 13 application and NOT cat 14 new connection!\n"
            "   - Corrections to name spelling/address/mobile in KSEB records -> cat 15 DATA CORRECTION; if buyer/new owner wants ownership transfer -> cat 13 OWNERSHIP CHANGE.\n"
            "   - Billing doubts (bill too high -> EXCESS BILL; meter reader didn't come to read meter -> DELAY IN METER READING; locked premises/doorlock -> DOORLOCK BILL ISSUES; wrong bill/meter-reading dates -> BILL DATE /METER READING DATE ISSUE; deposit refund -> SECURITY DEPOSIT REFUND; ACD -> ACD ISSUES; solar bill -> SOLAR BILLING ISSUE) -> cat 12 exact sub.\n"
            "   - Solar feasibility delay, net meter delay, solar registration fee refund, solar subsidy/incentive -> cat 16 SOLAR RELATED exact sub.\n"
            "   - Reporting electricity theft (direct hook from line -> THEFT FROM LINE, meter tampering -> THEFT FROM METER, commercial use on domestic tariff -> TARIFF MISUSE, extra unapproved load -> UNAUTHORISED CONNECTED LOAD) -> cat 18 exact sub.\n"
            "   - KSEB staff misbehaviour/rudeness/bribe demand -> cat 19 (AE and below vs AEE and above).\n"
            "4. The 4 special guidance-only subs are NOT consumer/public tickets:\n"
            "   - 'LINE DRAWN WITHOUT PRIOR CONSENT' (cat 2), 'POLE ERECTED WITHOUT PRIOR CONSENT' (cat 3), 'S/W DRAWN WITHOUT PRIOR CONSENT' (cat 5): caller complaining lines/poles/service wires laid on their land WITHOUT prior consent.\n"
            "   - 'STREET LIGHT POSITION CHANGE' (cat 9): asking to MOVE/SHIFT street light position (a broken street light is 'STREET LIGHT NOT WORKING' instead!).\n"
            "5. Emergencies & hazards:\n"
            "   - is_immediate_emergency=true (and cat 10) ONLY when someone is electrocuted/shocked/injured/trapped right now or an immediate life-threatening fire/accident is happening.\n"
            "   - Cat 11 HAZARD is for non-immediate electrical hazards on public lines/poles where nobody is injured (engine still verifies safety before reporting).\n"
            "6. NEVER blind-guess subcategory for vague multi-sub guidance categories: if caller only says 'ബിൽ പ്രശ്നം ഉണ്ട്' (bill problem) or 'സർവീസ് ചേഞ്ച് വേണം' without enough detail for one subtype, give that category's category_id and set subcategory_id = null so the agent asks politely. Only pick a specific sub when the caller's meaning clearly supports it!\n"
            "7. For placeholder-only categories (cat 10, cat 11, cat 15) which have one placeholder subcategory in the catalogue, include its subcategory_id from the catalogue.\n"
            "8. If utterance is pure greeting/chit-chat, non-electricity topic, or too incoherent to know the issue, return category_id = null and subcategory_id = null.\n"
            "9. Return ONLY valid JSON object with keys:\n"
            '   {"category_id": <int or null>, "subcategory_id": <int or null>, "confidence": <0.0 to 1.0 number>, "is_immediate_emergency": <true or false>}\n\n'
            "MASTER MAPPING CATALOGUE (19 official categories, all 90 sub rows):\n"
            + (catalogue_text or "")
        )
        ctx_part = f"\nCONTEXT: {context_hint.strip()}\n" if context_hint and context_hint.strip() else "\n"
        user_msg = f"{ctx_part}CALLER_SAID (Malayalam/Manglish):\n\"\"\"{user_text[:800]}\"\"\""
        t0 = time.time()
        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_msg},
        ]
        content: str | None = None
        provider_used: str | None = None
        if self.mode == "sarvam":
            # Sarvam is PRIMARY: tried first whenever a key is configured.
            try:
                resp = self._client_instance().chat.completions(
                    model=LLM_MODEL,
                    messages=messages,
                    temperature=0.0,
                    max_tokens=300,
                    response_format={"type": "json_object"},
                    request_options={"timeout_in_seconds": 25},
                )
                content = (resp.choices[0].message.content or "").strip() or None
                provider_used = LLM_MODEL
            except Exception as exc:
                # Fallback path stays deterministic and never crashes the call;
                # with KSEB_LOCAL_LLM=1 the local Ollama model is tried next.
                self.last_llm_error = friendly_error_summary(exc)
                self._note_api_exception(exc)
                if not local_on:
                    return None
        if content is None and local_on:
            # Local open-weight LLM (Ollama on this PC): primary local path when
            # Sarvam is not configured, fallback when the Sarvam call failed.
            try:
                content = self._ollama_chat_content(messages)
                provider_used = local_llm_provider_label()
            except Exception as exc:
                self.last_llm_error = friendly_error_summary(exc)
                return None
        if not content:
            if not self.last_llm_error:
                self.last_llm_error = "LLM returned empty content"
            return None

        m = re.search(r"\{[^{}]*\}", content, flags=re.S)
        if not m:
            self.last_llm_error = "LLM returned non-JSON or empty content"
            return None
        data = json.loads(m.group(0))

        def _as_int(v: Any) -> int | None:
            if v is None or isinstance(v, bool):
                return None
            try:
                iv = int(v)
                return iv if iv != 0 else None
            except Exception:
                return None

        cid = _as_int(data.get("category_id"))
        sid = _as_int(data.get("subcategory_id"))
        if cid is not None and cid not in allowed_category_ids:
            self.last_llm_error = f"LLM hallucinated disallowed category_id={cid}"
            return None
        if sid is not None and sid not in allowed_subcategory_ids:
            sid = None  # Never accept unknown sub ID; category can still be used safely.

        try:
            conf = float(data.get("confidence") or 0.8)
            conf = max(0.0, min(1.0, conf))
        except Exception:
            conf = 0.8
        self.last_key_issue = None
        self.last_llm_error = None
        return {
            "category_id": cid,
            "subcategory_id": sid,
            "confidence": conf,
            "is_immediate_emergency": bool(data.get("is_immediate_emergency", False)),
            "provider": provider_used or LLM_MODEL,
            "ms": int((time.time() - t0) * 1000),
        }
