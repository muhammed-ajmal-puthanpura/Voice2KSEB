"""SQLite relational schema for Voice-to-KSEB standalone platform.

Exactly the 15 required relational tables (plus auxiliary support tables for auth
sessions, audit logs and migration tracking). Uses foreign keys, UNIQUE and CHECK
constraints and indexes. Never uses the legacy Node app's data/voice2kseb.db.
"""

from __future__ import annotations

import itertools
from contextlib import contextmanager
import sqlite3
from pathlib import Path
from typing import Iterator

from .config import DEFAULT_DB_PATH, STATUSES

SCHEMA_VERSION = 1

# The 15 mandatory tables in FK dependency-safe order.
# Canonical tuple of the 15 required table names:
REQUIRED_TABLES = (
    "section_offices",
    "consumers",
    "complaint_categories",
    "complaint_subcategories",
    "complaint_workflow_rules",
    "complaints",
    "complaint_documents",
    "conversation_sessions",
    "conversation_messages",
    "complaint_status_history",
    "office_users",
    "admin_users",
    "guidance_records",
    "escalation_records",
    "official_procedure_references",
)

STATUSES_SQL = ", ".join(f"'{s}'" for s in STATUSES)

DDL = f"""
-- 1. Section offices (6 labelled fictional demo offices)
CREATE TABLE IF NOT EXISTS section_offices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE,
    official_display_name TEXT NOT NULL,
    is_fictional INTEGER NOT NULL DEFAULT 1 CHECK (is_fictional IN (0, 1)),
    district TEXT NOT NULL,
    panchayat_or_area TEXT NOT NULL DEFAULT '',
    address_ml TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    office_hours TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- 2. Consumers (synthetic records linked to one section office)
CREATE TABLE IF NOT EXISTS consumers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    consumer_number TEXT NOT NULL UNIQUE CHECK (length(consumer_number) = 13),
    name TEXT NOT NULL,
    name_ml TEXT NOT NULL DEFAULT '',
    registered_address TEXT NOT NULL,
    district TEXT NOT NULL,
    phone_number TEXT NOT NULL DEFAULT '',
    connection_type TEXT NOT NULL DEFAULT 'Domestic LT',
    section_office_id INTEGER NOT NULL REFERENCES section_offices(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    is_synthetic INTEGER NOT NULL DEFAULT 1 CHECK (is_synthetic IN (0, 1)),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_consumers_office ON consumers(section_office_id);

-- 3. Complaint categories (19 official WSS types, verbatim names)
CREATE TABLE IF NOT EXISTS complaint_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ordinal INTEGER NOT NULL UNIQUE,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    display_name_ml TEXT NOT NULL DEFAULT '',
    group_code TEXT NOT NULL,
    group_label TEXT NOT NULL,
    tier TEXT NOT NULL,
    consumer_number_required INTEGER NOT NULL DEFAULT 0 CHECK (consumer_number_required IN (0, 1)),
    routing_mode TEXT NOT NULL CHECK (routing_mode IN ('consumer_office', 'location_office', 'immediate_human', 'none')),
    supports_direct_registration INTEGER NOT NULL DEFAULT 0 CHECK (supports_direct_registration IN (0, 1)),
    supports_public_report INTEGER NOT NULL DEFAULT 0 CHECK (supports_public_report IN (0, 1)),
    supports_guidance INTEGER NOT NULL DEFAULT 1 CHECK (supports_guidance IN (0, 1)),
    handler_type TEXT NOT NULL CHECK (handler_type IN ('direct', 'public_report', 'emergency', 'billing', 'service_application', 'vigilance')),
    nature TEXT NOT NULL DEFAULT '',
    customer_needs TEXT NOT NULL DEFAULT '',
    documents_text TEXT NOT NULL DEFAULT '',
    mapping_raw_json TEXT NOT NULL DEFAULT '{{}}',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_categories_group ON complaint_categories(group_code);

-- 4. Complaint subcategories (verbatim WSS subcategories + 3 official "no sub-category" rows)
CREATE TABLE IF NOT EXISTS complaint_subcategories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ordinal INTEGER NOT NULL UNIQUE,
    category_id INTEGER NOT NULL REFERENCES complaint_categories(id) ON UPDATE CASCADE ON DELETE CASCADE,
    name_en TEXT NOT NULL,           -- exact string from Excel sheet 2
    display_name_en TEXT NOT NULL,  -- whitespace-normalized label
    name_ml TEXT NOT NULL DEFAULT '',
    is_placeholder INTEGER NOT NULL DEFAULT 0 CHECK (is_placeholder IN (0, 1)), -- 1 = (no sub-category on WSS)
    tier TEXT NOT NULL,
    in_scope_registration INTEGER NOT NULL DEFAULT 0 CHECK (in_scope_registration IN (0, 1)),
    consumer_number_required INTEGER NOT NULL DEFAULT 0 CHECK (consumer_number_required IN (0, 1)),
    rule_note TEXT NOT NULL DEFAULT '',
    routing_key TEXT NOT NULL DEFAULT '',
    priority_label TEXT NOT NULL DEFAULT '',
    priority_rank INTEGER NOT NULL DEFAULT 3 CHECK (priority_rank BETWEEN 1 AND 4),
    priority_is_proposed INTEGER NOT NULL DEFAULT 1 CHECK (priority_is_proposed IN (0, 1)),
    documents_note TEXT NOT NULL DEFAULT '',
    UNIQUE (category_id, name_en)
);
CREATE INDEX IF NOT EXISTS idx_subcat_category ON complaint_subcategories(category_id);

-- 5. Complaint workflow rules (configurable, drives backend state machine)
CREATE TABLE IF NOT EXISTS complaint_workflow_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES complaint_categories(id) ON UPDATE CASCADE ON DELETE CASCADE,
    subcategory_id INTEGER REFERENCES complaint_subcategories(id) ON UPDATE CASCADE ON DELETE CASCADE,
    rule_key TEXT NOT NULL,
    handler_type TEXT NOT NULL,
    consumer_number_required INTEGER NOT NULL DEFAULT 0 CHECK (consumer_number_required IN (0, 1)),
    verification_required INTEGER NOT NULL DEFAULT 0 CHECK (verification_required IN (0, 1)),
    confirmation_required INTEGER NOT NULL DEFAULT 1 CHECK (confirmation_required IN (0, 1)),
    direct_registration_allowed INTEGER NOT NULL DEFAULT 0 CHECK (direct_registration_allowed IN (0, 1)),
    allow_public_report INTEGER NOT NULL DEFAULT 0 CHECK (allow_public_report IN (0, 1)),
    guidance_only INTEGER NOT NULL DEFAULT 0 CHECK (guidance_only IN (0, 1)),
    priority_rank INTEGER NOT NULL DEFAULT 3,
    priority_label TEXT NOT NULL DEFAULT '',
    required_slots_json TEXT NOT NULL DEFAULT '[]',
    optional_slots_json TEXT NOT NULL DEFAULT '[]',
    doc_guidance_json TEXT NOT NULL DEFAULT '[]',
    source_reference TEXT NOT NULL DEFAULT 'Voice2KSEB_Complaint_Mapping.xlsx',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    UNIQUE (category_id, subcategory_id, rule_key)
);
CREATE INDEX IF NOT EXISTS idx_workflow_cat_sub ON complaint_workflow_rules(category_id, subcategory_id);
CREATE INDEX IF NOT EXISTS idx_workflow_rule_key ON complaint_workflow_rules(rule_key);

-- 6. Complaints (complaint tickets / public infrastructure reports / hazard reports logged in OUR DB)
CREATE TABLE IF NOT EXISTS complaints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference_number TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('consumer_complaint', 'public_infrastructure_report', 'hazard_report')),
    category_id INTEGER NOT NULL REFERENCES complaint_categories(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    subcategory_id INTEGER REFERENCES complaint_subcategories(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    subcategory_text TEXT NOT NULL DEFAULT '',
    consumer_id INTEGER REFERENCES consumers(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    consumer_number TEXT NOT NULL DEFAULT '',
    reporter_name TEXT NOT NULL DEFAULT '',
    contact_number TEXT NOT NULL DEFAULT '',
    location_text TEXT NOT NULL DEFAULT '',
    landmark TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    slots_json TEXT NOT NULL DEFAULT '{{}}',
    documents_note TEXT NOT NULL DEFAULT '',
    priority_rank INTEGER NOT NULL DEFAULT 3 CHECK (priority_rank BETWEEN 1 AND 4),
    priority_label TEXT NOT NULL DEFAULT '',
    priority_is_proposed INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'Registered' CHECK (status IN ({STATUSES_SQL})),
    section_office_id INTEGER NOT NULL REFERENCES section_offices(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    session_id INTEGER REFERENCES conversation_sessions(id) ON UPDATE CASCADE ON DELETE SET NULL,
    verification_mode TEXT NOT NULL DEFAULT 'none',
    simulated_verification INTEGER NOT NULL DEFAULT 1 CHECK (simulated_verification IN (0, 1)),
    is_official_kseb_ticket INTEGER NOT NULL DEFAULT 0 CHECK (is_official_kseb_ticket = 0),
    idempotency_key TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (
        (kind = 'consumer_complaint' AND consumer_id IS NOT NULL)
        OR (kind IN ('public_infrastructure_report', 'hazard_report'))
    )
);
CREATE INDEX IF NOT EXISTS idx_complaints_office ON complaints(section_office_id, status);
CREATE INDEX IF NOT EXISTS idx_complaints_status ON complaints(status);
CREATE INDEX IF NOT EXISTS idx_complaints_category ON complaints(category_id);
CREATE INDEX IF NOT EXISTS idx_complaints_consumer ON complaints(consumer_id);
CREATE INDEX IF NOT EXISTS idx_complaints_created ON complaints(created_at);
CREATE INDEX IF NOT EXISTS idx_complaints_consumer_active ON complaints(consumer_number, category_id, status);

-- 7. Complaint documents (document guidance / checklist items associated with a complaint)
CREATE TABLE IF NOT EXISTS complaint_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON UPDATE CASCADE ON DELETE CASCADE,
    document_name TEXT NOT NULL,
    purpose TEXT NOT NULL DEFAULT '',
    why_needed TEXT NOT NULL DEFAULT '',
    how_to_obtain TEXT NOT NULL DEFAULT '',
    where_to_submit TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Guidance listed' CHECK (status IN ('Guidance listed', 'Noted by caller', 'Marked ready (self-declared)')),
    is_required INTEGER NOT NULL DEFAULT 1 CHECK (is_required IN (0, 1)),
    source_url TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (complaint_id, document_name)
);
CREATE INDEX IF NOT EXISTS idx_doc_complaint ON complaint_documents(complaint_id);

-- 8. Conversation sessions
CREATE TABLE IF NOT EXISTS conversation_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_key TEXT NOT NULL UNIQUE,
    state TEXT NOT NULL DEFAULT 'GREETING' CHECK (state IN (
        'GREETING', 'ISSUE_IDENTIFICATION', 'CLASSIFICATION', 'FOLLOW_UP',
        'CONSUMER_ID_COLLECTION', 'CONSUMER_VERIFICATION', 'INFORMATION_COLLECTION',
        'DOCUMENT_GUIDANCE', 'FINAL_CONFIRMATION', 'COMPLAINT_REGISTRATION',
        'REGISTRATION_SUCCESS', 'HUMAN_ESCALATION', 'CONVERSATION_COMPLETED'
    )),
    language TEXT NOT NULL DEFAULT 'ml',
    category_id INTEGER REFERENCES complaint_categories(id) ON UPDATE CASCADE ON DELETE SET NULL,
    subcategory_id INTEGER REFERENCES complaint_subcategories(id) ON UPDATE CASCADE ON DELETE SET NULL,
    rule_id INTEGER REFERENCES complaint_workflow_rules(id) ON UPDATE CASCADE ON DELETE SET NULL,
    consumer_id INTEGER REFERENCES consumers(id) ON UPDATE CASCADE ON DELETE SET NULL,
    is_verified INTEGER NOT NULL DEFAULT 0 CHECK (is_verified IN (0, 1)),
    caller_confirmed_connection INTEGER NOT NULL DEFAULT 0 CHECK (caller_confirmed_connection IN (0, 1)),
    confirmed_final INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_final IN (0, 1)),
    slots_json TEXT NOT NULL DEFAULT '{{}}',
    pending_question TEXT NOT NULL DEFAULT '',
    emergency_flag INTEGER NOT NULL DEFAULT 0 CHECK (emergency_flag IN (0, 1)),
    result_ref TEXT NOT NULL DEFAULT '',
    result_kind TEXT NOT NULL DEFAULT '',
    assigned_office_id INTEGER REFERENCES section_offices(id) ON UPDATE CASCADE ON DELETE SET NULL,
    idempotency_key TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_sessions_state ON conversation_sessions(state);

-- 9. Conversation messages
CREATE TABLE IF NOT EXISTS conversation_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES conversation_sessions(id) ON UPDATE CASCADE ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    input_mode TEXT NOT NULL DEFAULT 'text' CHECK (input_mode IN ('text', 'voice', 'quick_reply', 'system')),
    intent_summary TEXT NOT NULL DEFAULT '',
    state_at_time TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON conversation_messages(session_id, id);

-- 10. Complaint status history
CREATE TABLE IF NOT EXISTS complaint_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON UPDATE CASCADE ON DELETE CASCADE,
    old_status TEXT CHECK (old_status IS NULL OR old_status IN ({STATUSES_SQL})),
    new_status TEXT NOT NULL CHECK (new_status IN ({STATUSES_SQL})),
    changed_by TEXT NOT NULL DEFAULT 'system',
    remarks TEXT NOT NULL DEFAULT '',
    changed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_status_hist_complaint ON complaint_status_history(complaint_id, id);

-- 11. Office users (Section Office Admin, Section Office Staff)
CREATE TABLE IF NOT EXISTS office_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('Section Office Admin', 'Section Office Staff')),
    section_office_id INTEGER NOT NULL REFERENCES section_offices(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_office_users_office ON office_users(section_office_id);

-- 12. Admin users (Super Admin)
CREATE TABLE IF NOT EXISTS admin_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'Super Admin' CHECK (role = 'Super Admin'),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- 13. Guidance records (service application guidance, billing guidance, theft/misconduct info, etc.)
CREATE TABLE IF NOT EXISTS guidance_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference_number TEXT NOT NULL UNIQUE,
    category_id INTEGER NOT NULL REFERENCES complaint_categories(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    subcategory_id INTEGER REFERENCES complaint_subcategories(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    subcategory_text TEXT NOT NULL DEFAULT '',
    consumer_id INTEGER REFERENCES consumers(id) ON UPDATE CASCADE ON DELETE SET NULL,
    consumer_number TEXT NOT NULL DEFAULT '',
    requested_topic TEXT NOT NULL DEFAULT '',
    slots_json TEXT NOT NULL DEFAULT '{{}}',
    documents_explained_json TEXT NOT NULL DEFAULT '[]',
    official_channel_summary TEXT NOT NULL DEFAULT '',
    procedure_summary_ml TEXT NOT NULL DEFAULT '',
    fee_text TEXT NOT NULL DEFAULT '',
    fee_is_verified INTEGER NOT NULL DEFAULT 0 CHECK (fee_is_verified IN (0, 1)),
    source_url TEXT NOT NULL DEFAULT '',
    last_verified_date TEXT NOT NULL DEFAULT '',
    official_application_submitted INTEGER NOT NULL DEFAULT 0 CHECK (official_application_submitted = 0),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_guidance_cat ON guidance_records(category_id);

-- 14. Escalation records (emergency hand-offs and human support escalations)
CREATE TABLE IF NOT EXISTS escalation_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference_number TEXT NOT NULL UNIQUE,
    reason TEXT NOT NULL,
    category_id INTEGER REFERENCES complaint_categories(id) ON UPDATE CASCADE ON DELETE SET NULL,
    complaint_id INTEGER REFERENCES complaints(id) ON UPDATE CASCADE ON DELETE SET NULL,
    session_id INTEGER REFERENCES conversation_sessions(id) ON UPDATE CASCADE ON DELETE SET NULL,
    consumer_number TEXT NOT NULL DEFAULT '',
    location_text TEXT NOT NULL DEFAULT '',
    callback_number TEXT NOT NULL DEFAULT '',
    severity TEXT NOT NULL DEFAULT 'Emergency' CHECK (severity IN ('Emergency', 'Human Support')),
    safety_instructions_given TEXT NOT NULL DEFAULT '',
    official_emergency_numbers TEXT NOT NULL DEFAULT '9496010101, 112',
    routing_note TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_escalation_severity ON escalation_records(severity);

-- 15. Official procedure references (verified procedure knowledge base)
CREATE TABLE IF NOT EXISTS official_procedure_references (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER REFERENCES complaint_categories(id) ON UPDATE CASCADE ON DELETE CASCADE,
    subcategory_id INTEGER REFERENCES complaint_subcategories(id) ON UPDATE CASCADE ON DELETE CASCADE,
    service_key TEXT NOT NULL UNIQUE,
    service_name TEXT NOT NULL,
    service_name_ml TEXT NOT NULL DEFAULT '',
    description_ml TEXT NOT NULL DEFAULT '',
    eligibility_text TEXT NOT NULL DEFAULT '',
    application_requirements_text TEXT NOT NULL DEFAULT '',
    documents_json TEXT NOT NULL DEFAULT '[]',
    online_available INTEGER CHECK (online_available IS NULL OR online_available IN (0, 1)),
    portal_url TEXT NOT NULL DEFAULT '',
    office_contact_info TEXT NOT NULL DEFAULT '',
    steps_json TEXT NOT NULL DEFAULT '[]',
    fee_text TEXT NOT NULL DEFAULT '',
    fee_is_verified INTEGER NOT NULL DEFAULT 0 CHECK (fee_is_verified IN (0, 1)),
    processing_time_text TEXT NOT NULL DEFAULT '',
    processing_time_verified INTEGER NOT NULL DEFAULT 0 CHECK (processing_time_verified IN (0, 1)),
    source_url TEXT NOT NULL,
    source_label TEXT NOT NULL DEFAULT '',
    last_verified_date TEXT NOT NULL,
    verify_notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_proc_cat ON official_procedure_references(category_id);

-- Auxiliary support tables for auth, sessions, migrations and audit logging
CREATE TABLE IF NOT EXISTS auth_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    user_kind TEXT NOT NULL CHECK (user_kind IN ('admin', 'office')),
    user_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    section_office_id INTEGER REFERENCES section_offices(id) ON UPDATE CASCADE ON DELETE CASCADE,
    expires_at_epoch REAL NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_token ON auth_sessions(token_hash);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_username TEXT NOT NULL DEFAULT '',
    actor_role TEXT NOT NULL DEFAULT '',
    actor_office_id INTEGER REFERENCES section_offices(id) ON UPDATE CASCADE ON DELETE SET NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL DEFAULT '',
    entity_id TEXT NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{{}}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
"""


def connect(db_path: str | Path | None = None, *, readonly: bool = False) -> sqlite3.Connection:
    target = str(db_path or DEFAULT_DB_PATH)
    if target != ":memory:" and not readonly:
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=15, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    if target != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Immediate transaction context (nestable via SAVEPOINT): atomic rollback on error."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
        outer = True
        sp_name = None
    else:
        outer = False
        sp_name = f"vk_sp_{next(_SP_COUNTER)}"
        conn.execute(f"SAVEPOINT {sp_name}")
    try:
        yield conn
    except Exception:
        if outer:
            conn.rollback()
        else:
            conn.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
            conn.execute(f"RELEASE SAVEPOINT {sp_name}")
        raise
    else:
        if outer:
            conn.commit()
        else:
            conn.execute(f"RELEASE SAVEPOINT {sp_name}")


_SP_COUNTER = itertools.count(1)


def init_db(db_path: str | Path | None = None) -> None:
    target = str(db_path or DEFAULT_DB_PATH)
    conn = connect(target)
    try:
        # Use executescript safely inside explicit transaction boundary
        conn.executescript("BEGIN IMMEDIATE;\n" + DDL + "\nCOMMIT;")
        with transaction(conn) as c:
            c.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, description) VALUES (?, ?)",
                (SCHEMA_VERSION, "Initial 15-table relational schema for standalone Voice-to-KSEB platform"),
            )
        fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk_violations:
            raise RuntimeError(f"Foreign key violations detected: {fk_violations}")
    finally:
        conn.close()
