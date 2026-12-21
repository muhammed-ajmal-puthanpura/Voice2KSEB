"""Sarvam AI integration (Saaras v4 STT, Bulbul v3 TTS, Sarvam LLM) with clean Mock fallback.

- When `SARVAM_API_KEY` is empty (or `KSEB_FORCE_MOCK_AI=1`), runs in Mock mode:
  * STT does NOT pretend to recognize speech: returns empty transcript with clear Malayalam
    explanation + `simulated`/`mock` flags. Tests and demos can pass explicit `mock_transcript`
    (labelled simulated) to exercise the text pipeline through the STT endpoint.
  * TTS returns `audio_b64=""` with `provider="mock"`, `simulated=True` — the UI shows text and
    says honestly that Malayalam voice synthesis needs SARVAM_API_KEY (never claims audio is real).
- Never imports `sarvamai` unless real mode is used (so platform works with stdlib-only Python).
- LLM is ONLY an optional helper for disambiguating between backend-supplied candidate IDs.
  It NEVER changes workflow state, NEVER decides verification, and NEVER creates complaints.
"""

from __future__ import annotations

import base64
import json
import re
import threading
import time
from typing import Any

from .config import DEFAULT_TTS_PACE, DEFAULT_TTS_VOICE, LLM_MODEL, STT_MODEL, TTS_VOICES, TTS_MODEL, load_env_key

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
        import os
        if force_mode in ("mock", "sarvam"):
            self.mode = force_mode
            self._api_key = api_key if api_key is not None else load_env_key()
        else:
            self._api_key = api_key if api_key is not None else load_env_key()
            if os.environ.get("KSEB_FORCE_MOCK_AI") == "1" or not self._api_key:
                self.mode = "mock"
            else:
                self.mode = "sarvam"
        self._client = None
        self._lock = threading.Lock()
        self.last_llm_error: str | None = None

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
        llm_cls_on = self.mode == "sarvam" and os.environ.get("KSEB_LLM_CLASSIFY", "1") != "0"
        return {
            "mode": self.mode,
            "stt_ready": self.mode == "sarvam",
            "tts_ready": self.mode == "sarvam",
            "llm_ready": self.mode == "sarvam",
            "llm_model": LLM_MODEL,
            "stt_model": STT_MODEL,
            "tts_model": TTS_MODEL,
            "llm_classifier_enabled": llm_cls_on,
            "classifier_label": (LLM_MODEL if llm_cls_on else ("keyword_rules" if self.mode != "sarvam" else "keyword_rules (LLM disabled via KSEB_LLM_CLASSIFY=0)")),
            "provider": "Sarvam AI (Saaras v4 STT / Bulbul v3 TTS / sarvam-105b-conversations LLM)" if self.mode == "sarvam" else "Mock (SARVAM_API_KEY not set)",
            "message_ml": (
                "ശബ്ദം കേൾക്കാൻ (Saaras v4) കൂടി മലയാളം ശബ്ദം സംസാരിക്കാൻ (Bulbul v3) കൂടി Sarvam AI റെഡിയാണ്."
                if self.mode == "sarvam" else
                "SARVAM_API_KEY ക്രമീകരിച്ചിട്ടില്ല — അതിനാൽ ഇപ്പോൾ Mock ടെക്സ്റ്റ് മോഡിലാണ്. ടൈപ്പ് ചെയ്തോ ഡെമോ ഫ്രേസുകൾ ഉപയോഗിച്ചോ പ്ലാറ്റ്ഫോം പരിശോധിക്കാം."
            ),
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
        resp = self._client_instance().speech_to_text.transcribe(
            file=(f"voice{ext}", raw, mt),
            model=STT_MODEL,
            language_code="ml-IN",
            mode="codemix",
            keyterms=STT_KEYTERMS,
            request_options={"timeout_in_seconds": 60},
        )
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
        except Exception:
            # LLM helper failures must NEVER break deterministic backend workflow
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
        if self.mode != "sarvam":
            self.last_llm_error = "Mock mode (SARVAM_API_KEY not set) — LLM not called"
            return None
        if os.environ.get("KSEB_LLM_CLASSIFY", "1") == "0":
            self.last_llm_error = "LLM classifier disabled via KSEB_LLM_CLASSIFY=0"
            return None
        if not (user_text or "").strip():
            return {"category_id": None, "subcategory_id": None, "confidence": 0.0, "is_immediate_emergency": False, "provider": LLM_MODEL, "ms": 0}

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
        try:
            resp = self._client_instance().chat.completions(
                model=LLM_MODEL,
                messages=[
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_msg},
                ],
                temperature=0.0,
                max_tokens=300,
                response_format={"type": "json_object"},
                request_options={"timeout_in_seconds": 25},
            )
            content = (resp.choices[0].message.content or "").strip()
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
            return {
                "category_id": cid,
                "subcategory_id": sid,
                "confidence": conf,
                "is_immediate_emergency": bool(data.get("is_immediate_emergency", False)),
                "provider": LLM_MODEL,
                "ms": int((time.time() - t0) * 1000),
            }
        except Exception as exc:
            # Fallback path stays deterministic and never crashes the call
            self.last_llm_error = f"{type(exc).__name__}: {str(exc)[:180]}"
            return None
