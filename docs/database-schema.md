# Database Schema

PostgreSQL 16 in production; SQLite for local development and tests. The ORM is
SQLAlchemy 2.0 and all schema changes go through Alembic.

## Entity relationships

```
consumers ──┬──< complaints ──< complaint_history
            ├──< call_sessions ──< conversation_events
            └──< otp_verifications

call_sessions ──< complaints (optional link, call_session_id)
admin_users        (dashboard operators)
audit_events       (append-only security trail)
```

`complaint_history` and `conversation_events` cascade-delete with their parent.

---

## consumers

| Column | Type | Constraints |
|---|---|---|
| id | integer | PK |
| consumer_number | varchar(20) | **unique**, not null, indexed |
| name | varchar(120) | not null |
| registered_mobile | varchar(15) | not null |
| email | varchar(120) | nullable |
| address | text | not null |
| section_office | varchar(80) | not null |
| subdivision | varchar(80) | not null |
| connection_type | varchar(40) | default `domestic` |
| account_status | varchar(20) | default `active` |
| last_bill_amount | integer | nullable — **demo data only** |
| last_bill_due_date | timestamptz | nullable |
| last_payment_status | varchar(20) | `paid` / `pending` |
| created_at / updated_at | timestamptz | not null |

> All rows shipped in the repository are fictional. The billing columns exist to
> demonstrate bill-enquiry behaviour without an authorised billing integration.

## complaints

| Column | Type | Constraints |
|---|---|---|
| id | integer | PK |
| complaint_reference | varchar(32) | **unique**, not null (`KSEB-YYMMDD-NNNNNN`) |
| consumer_id | integer | FK → consumers.id, not null |
| complaint_category | enum-as-varchar(32) | not null |
| complaint_description | text | not null |
| location | varchar(200) | not null |
| affects_multiple_households | boolean | default false |
| priority | enum-as-varchar(16) | `low`/`medium`/`high`/`emergency` |
| status | enum-as-varchar(16) | default `new` |
| resolution_remarks | text | nullable |
| section_office | varchar(80) | not null |
| call_session_id | integer | FK → call_sessions.id, nullable |
| resolved_at | timestamptz | nullable |
| created_at / updated_at | timestamptz | not null |

**Indexes:** unique on `complaint_reference`; composite `(status, created_at)`.

**Categories:** `power_failure`, `low_voltage`, `transformer_issue`,
`damaged_equipment`, `fallen_wire`, `pole_damage`, `sparking`, `billing`,
`meter`, `new_connection`, `other`.

**Statuses:** `new`, `acknowledged`, `assigned`, `in_progress`, `resolved`,
`closed`, `escalated`, `cancelled`.

**Duplicate rule:** a consumer may not have two open complaints of the same
category within 24 hours. Enforced in `register_complaint()` and surfaced as
`DUPLICATE_COMPLAINT` with the existing reference.

## complaint_history

| Column | Type | Notes |
|---|---|---|
| id | integer | PK |
| complaint_id | integer | FK → complaints.id ON DELETE CASCADE, indexed |
| previous_status | varchar(32) | null for the creation event |
| new_status | varchar(32) | not null |
| changed_at | timestamptz | default now |
| remarks | text | nullable |
| changed_by | varchar(80) | `voice-agent` or admin email |

## call_sessions

| Column | Type | Notes |
|---|---|---|
| id | integer | PK |
| call_reference | varchar(40) | **unique** (`CALL-BR-…` / `CALL-TW-…`) |
| caller_number | varchar(20) | not null, indexed |
| consumer_id | integer | FK → consumers.id, nullable |
| detected_language | varchar(8) | `ml` / `en` / `mixed` |
| call_start_time | timestamptz | not null |
| call_end_time | timestamptz | nullable |
| call_status | varchar(16) | `in_progress`/`completed`/`failed`/`abandoned` |
| outcome | varchar(60) | final state or reason |
| duration_seconds | integer | computed at end |
| channel | varchar(20) | `browser` / `twilio` |
| latency_metrics | text | JSON of last measured stage timings |

Sessions still `in_progress` after 15 minutes are swept to `abandoned` when
dashboard metrics are read.

## conversation_events

| Column | Type | Notes |
|---|---|---|
| id | bigint | PK |
| session_id | integer | FK → call_sessions.id ON DELETE CASCADE, indexed |
| event_type | varchar(60) | `call_started`, `user_utterance`, `agent_reply`, `complaint_prepared`, `complaint_registered`, … |
| event_timestamp | timestamptz | not null |
| sanitized_event_data | text | JSON summary — **no raw transcript text** |

Events record metadata (character counts, language, state, category), never the
spoken words, so PII cannot leak through telemetry.

## otp_verifications

| Column | Type | Notes |
|---|---|---|
| id | integer | PK |
| consumer_id | integer | FK → consumers.id, not null |
| otp_hash | varchar(128) | PBKDF2-HMAC-SHA256, `salt$hash` — **never plaintext** |
| created_at | timestamptz | not null |
| expires_at | timestamptz | now + `OTP_TTL_SECONDS` |
| verified_at | timestamptz | null until verified |
| attempt_count | integer | increment on each attempt |
| call_session_id | integer | FK → call_sessions.id, nullable |

**Index:** `(consumer_id, verified_at)` for fast "latest pending OTP" lookups.

Verification requires the most recent unverified record; beyond
`OTP_MAX_ATTEMPTS` the record is locked and a new OTP must be requested.

## admin_users

| Column | Type | Notes |
|---|---|---|
| id | integer | PK |
| email | varchar(160) | **unique**, indexed |
| full_name | varchar(120) | not null |
| hashed_password | varchar(255) | bcrypt |
| role | varchar(20) | default `admin` |
| is_active | boolean | default true |
| last_login_at | timestamptz | updated on login |
| created_at / updated_at | timestamptz | not null |

## audit_events

| Column | Type | Notes |
|---|---|---|
| id | bigint | PK |
| timestamp | timestamptz | indexed |
| actor | varchar(80) | `voice-agent`, caller number or admin email |
| action | varchar(80) | `verify_consumer`, `send_otp`, `verify_otp`, `register_complaint`, `complaint.status_update`, `admin.login`, … |
| object_type | varchar(60) | `consumer` / `complaint` |
| object_id | varchar(60) | id of the affected row |
| outcome | varchar(20) | `success` / `denied` / `not_found` |
| detail | text | never contains OTPs, passwords or tokens |

---

## Migrations

```bash
cd backend
alembic upgrade head                 # apply
alembic revision --autogenerate -m "describe change"
alembic downgrade -1                 # roll back one revision
alembic current                      # show current revision
```

`migrations/env.py` reads `DATABASE_URL` from application settings, and uses
batch mode for SQLite so autogenerated migrations work on both engines.

## Transactions

- Each tool call runs inside a `with SessionLocal()` block that commits on
  success and rolls back on exception.
- Complaint creation writes the complaint, its first history row and its audit
  event in a single transaction — partial writes cannot occur.
- API handlers commit explicitly; read-only handlers never write.

## Data retention

| Data | Retention | Mechanism |
|---|---|---|
| `conversation_events` | 90 days | `CONVERSATION_EVENT_RETENTION_DAYS`; purge job documented below |
| `complaints` | 3 years | `COMPLAINT_RETENTION_DAYS` |
| `otp_verifications` | 7 days after expiry | safe to purge; only hashes stored |
| `audit_events` | 3 years | append-only, retained for compliance |
| Full transcripts | **never stored** | not persisted at all |

Retention job (run nightly from cron or a scheduler):

```sql
-- conversation telemetry
DELETE FROM conversation_events
WHERE event_timestamp < now() - interval '90 days';

-- expired OTP records
DELETE FROM otp_verifications
WHERE expires_at < now() - interval '7 days';

-- old resolved complaints (only where policy allows)
DELETE FROM complaints
WHERE resolved_at IS NOT NULL
  AND resolved_at < now() - interval '1095 days';
```

## Backups

```bash
# nightly logical backup
pg_dump "$DATABASE_URL" | gzip > "backup-$(date +%F).sql.gz"

# restore
gunzip -c backup-2026-12-12.sql.gz | psql "$DATABASE_URL"
```

Alembic migrations are forward-compatible; take a backup before every
`alembic upgrade head` in production.
