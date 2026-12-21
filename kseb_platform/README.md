# `kseb_platform` — Standalone Malayalam Voice & Text Complaint / Guidance Package

Developer notes for the standalone package. Full user manual, credentials, and setup instructions are in the repository-root **`PLATFORM_README.md`** (the legacy root `README.md` belongs to the older app and is intentionally left untouched).

## Quick Run

```bash
# From repository root — Python 3.10+ stdlib ONLY needed in Mock mode:
python run_platform.py

# Run automated test suite (temp DBs only — never touches data/voice2kseb.db):
python -m unittest discover -s tests_platform -v
```

## Module Map

| File | Responsibility |
|---|---|
| `config.py` | Project paths, default DB path (`data/kseb_platform.sqlite3`), model names (`saaras:v4`, `bulbul:v3`, `sarvam-105b-conversations`), voice (`shubh`), cookie name (`vkseb_session`), official channels (`9496010101`, `112`, `1912`, `0471-2555544`, `9496001912`, `https://wss.kseb.in/`), verified dates. `load_env_key()` reads `SARVAM_API_KEY` from env or `.env` (never exposes key via API). |
| `xlsx_reader.py` | Pure stdlib `.xlsx` parser (`zipfile` + `xml.etree.ElementTree`) so `openpyxl` is NOT required to read `Voice2KSEB_Complaint_Mapping.xlsx`. |
| `schema.py` | `REQUIRED_TABLES` (15 domain tables), DDL, indexes, `connect()`, `init_db()`. `complaints` has `is_official_kseb_ticket` CHECK `= 0`. |
| `seed.py` | Reads Master Mapping via `build_config_from_mapping` / `load_mapping_cfg` (loads live root `Voice2KSEB_Complaint_Mapping.xlsx` via `xlsx_reader`, falling back to `kseb_platform/data/master_mapping_snapshot.json` only if `.xlsx` is absent), seeds 19 verbatim category names (incl. `FREQUENT INTERRRUPTION` triple-R spelling), 90 sub rows (87 named + 3 placeholders for #10, #11, #15), 90 rules, 58 procedure refs (`seed_procedures`), 6 fictional offices & 24 synthetic consumers (`seed_offices_and_consumers`), and 13 demo users (`with_auth=True`). `bootstrap_database()` uses upserts on categories/subs/procs. |
| `auth.py` | PBKDF2 password hashing/verification, hashed session tokens in `auth_sessions`, roles (`"Super Admin"`, `"Section Office Admin"`, `"Section Office Staff"`), `DEMO_PASSWORDS` and `DEMO_CREDENTIALS`, `can_access_office`, `require_role`, `log_audit` (writes `audit_logs`). |
| `classifier.py` | Deterministic Malayalam (`ml_key` normalized) + Manglish keyword scoring across 19 categories and 87 named subcategories; exact official-name matching; consent exclusion penalties; solar `"DELAY IN ..."` needs delay wording; generic Billing/SADS/New Connection/Solar/Grievance/Theft/Misconduct topic text stays unassigned (`subcategory=None`) so engine asks exact subtype. `emergency` flag on result is `True` for #10 / real emergency keywords — **not** cat 11 by default. |
| `workflow.py` | 13 `STATES`, `ALLOWED_TRANSITIONS` table, `get_rule_for_subcategory`, `rule_allows_registration(conn, session, rule)` (only `direct`, `public_report` — never cat 10 — or cat 11 with `hazard_non_immediate` confirmed in slots!), `validate_transition` (requires verification + `caller_confirmed_connection` for consumer-number rules, required slots non-empty, `assigned_office_id` non-null, `confirmed_final` True for `COMPLAINT_REGISTRATION`, committed DB `result_ref` for `REGISTRATION_SUCCESS`). |
| `verification.py` | Extracts 13-digit consumer numbers from text/speech, validates length, performs SIMULATED matching against local synthetic consumers by name/locality — never reveals name/address from consumer number alone. |
| `procedures_data.py` | Curated Malayalam procedure KB records & fee values — fees marked verified (`fee_is_verified=1`) only for the 6 doorsteps services with official WSS source URLs (and verification dates); other fees stay unverified (`fee_is_verified=0`); Sheet 6 items ("Verify with KSEB") explicitly marked unconfirmed. |
| `workflow_slots.py` | The 9 standard slots (`outage_scope`, `wire_condition`, `since_when`, `neighbours_affected`, `frequency_pattern`, `symptom_details`, `location`, `landmark`, `callback_number`), Malayalam labels (`SLOT_LABELS_ML`), quick reply suggestions. |
| `procedures.py` | `build_guidance_bundle(conn, category: dict, subcategory: dict \| None, context: dict \| None = None)` (3 required args), `get_procedure_ref`, `decode_ref`. Constants: `FEE_UNVERIFIED_TEXT`, `TIME_UNVERIFIED_TEXT`, `HONESTY_FOOTER_ML`, `CONSENT_POSITION_NOTE_ML`, `GENERAL_GUIDANCE_NOTE_ML`. Special topic override for the **4 consent/position subs** (`LINE DRAWN WITHOUT PRIOR CONSENT`, `POLE ERECTED WITHOUT PRIOR CONSENT`, `S/W DRAWN WITHOUT PRIOR CONSENT`, `STREET LIGHT POSITION CHANGE`) so they never inherit generic category fault `official_fault_channel_cat_*` consumer-number text. |
| `complaints.py` | `register_from_session` (creates only `consumer_complaint` for Group A with verified consumer, `public_infrastructure_report` for Group B with no consumer number, `hazard_report` for #11 with `hazard_non_immediate`), 24h duplicate check (`_active_duplicate_query`), `save_guidance_record` (`official_application_submitted=0`, `GD-...`), `log_escalation` (`ESC-...`, `severity='Emergency'`), `update_complaint_status` (forward-only, own-office scope enforced for non-Super-Admins, history rows in `complaint_status_history`), `get_complaint_full`. |
| `ai.py` | `SarvamGateway` (`mode` = `"sarvam"` or `"mock"`). `transcribe` uses Saaras v4 (`mode="codemix"`, `ml-IN`, `keyterms=STT_KEYTERMS`); `synthesize` uses Bulbul v3 (`shubh`, `ml-IN`); `llm_disambiguate_choice` restricts `sarvam-105b-conversations` output strictly to backend-supplied allowed IDs and returns `None` in mock or on any error. Mock STT returns `transcript=""` unless explicit `mock_transcript` is passed (labelled `simulated_stt_test_harness`); Mock TTS returns `audio_b64=""`. |
| `engine.py` | `process_user_turn` and `process_action` → `build_result` dict consumed by UI (`state`, `reply_ml`, `ui_card`, `guidance`, `complaint`, `guidance_record`, `escalation`, `pending_question`, `quick_replies`, etc.). Privacy guard: `consumer` object in `build_result` is only non-None when `identity_matched` or `is_verified` and only for session's own `consumer_id`. |
| `server.py` | Stdlib `ThreadingHTTPServer` handler factory (`create_http_server(host, port, db_path=..., ai_gateway=...)`), JSON API routing, static `web/` serving (SPA fallback to `index.html` for extensionless paths). Central body drain in `_dispatch` + per-request `handle_one_request` cache reset keeps HTTP/1.1 keep-alive connections clean even for handlers that don't call `read_json()`. |
| `web/index.html` | Entire Malayalam UI — inline CSS & JS, 4 tabs (`assistant`, `catalog`, `track`, `dashboard`), 19 category cards, 13-state progress strip, mic handling (browser `ml-IN` Web Speech with `browser_stt` label OR MediaRecorder→Sarvam STT, honest mock), guidance cards, Track form, 3-role login & dashboards. Uses relative `/api/...` paths and `App.token` Bearer header (plus HttpOnly cookie support). |

## Golden Rules When Modifying

1. **Never branch on `cat.handler_type` alone or raw `rule.guidance_only` alone.** Always use `workflow.rule_allows_registration(conn, session, rule)` and check `session_cat_ordinal(conn, session)` for #10 vs #11 vs #15 distinctions. DB `complaint_workflow_rules.guidance_only=1` is set on 53 rows (51 real guidance + #10 placeholder + #11 placeholder).
2. **Keep the exact mapping locks:**
   - Group A direct = **17** rules (cats 1 [3], 5 [4], 6 [3], 7 [2], 8 [5]).
   - Group B public = **20** rules (cats 2 [6], 3 [5], 4 [6], 9 [3]).
   - Guidance-only = **51** rows (`DOCUMENT_GUIDANCE`) = 50 named (4 consent/position subs in cats 2, 3, 5, 9 + cats 12 [8], 13 [14], 14 [1], 16 [4], 17 [13], 18 [4], 19 [2]) + **cat 15 placeholder**.
   - #10 → `HUMAN_ESCALATION` (`escalation_records`, never `complaints`); #11 → `hazard_risk_check` (injury → `HUMAN_ESCALATION`; non-injury confirmed → location → `hazard_report`).
3. **Never modify** legacy app files (`main.py`, `sarvam_voice_chat.py`, root `README.md`, `data/voice2kseb.db*`, etc.).
