"""SQLite connection handling and schema."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from services.settings import database_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    password_changed_at TEXT NOT NULL,
    pref_landing_page TEXT NOT NULL DEFAULT 'overview',
    pref_queue_batch_high INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS batch_runs (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    filename TEXT NOT NULL,
    rows_received INTEGER NOT NULL,
    rows_scored INTEGER NOT NULL,
    rows_rejected INTEGER NOT NULL,
    flagged INTEGER NOT NULL,
    queued INTEGER NOT NULL,
    model_fingerprint TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS batch_results (
    batch_id TEXT NOT NULL REFERENCES batch_runs(id) ON DELETE CASCADE,
    row_number INTEGER NOT NULL,
    amount REAL NOT NULL,
    probability REAL NOT NULL,
    risk_score REAL NOT NULL,
    risk_category TEXT NOT NULL,
    flagged INTEGER NOT NULL,
    PRIMARY KEY (batch_id, row_number)
);

CREATE TABLE IF NOT EXISTS analyses (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('single', 'batch')),
    batch_id TEXT REFERENCES batch_runs(id) ON DELETE CASCADE,
    batch_row INTEGER,
    amount REAL NOT NULL,
    probability REAL NOT NULL,
    risk_score REAL NOT NULL,
    risk_category TEXT NOT NULL CHECK (risk_category IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    flagged INTEGER NOT NULL,
    decision_threshold REAL NOT NULL,
    model_name TEXT NOT NULL,
    model_fingerprint TEXT NOT NULL,
    top_factors TEXT,
    review_status TEXT NOT NULL
        CHECK (review_status IN ('Pending', 'Escalated', 'Reviewed', 'Closed'))
);
CREATE INDEX IF NOT EXISTS idx_analyses_user_created ON analyses(user_id, created_at);

CREATE TABLE IF NOT EXISTS investigation_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analyst_feedback (
    analysis_id TEXT PRIMARY KEY REFERENCES analyses(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    verdict TEXT NOT NULL CHECK (verdict IN ('Confirmed fraud', 'Legitimate transaction', 'Inconclusive')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    from_value TEXT,
    to_value TEXT
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_audit_type_created ON audit_events(event_type, created_at);

CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    assignee_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('Open', 'Investigating', 'Escalated', 'Resolved')),
    priority TEXT NOT NULL CHECK (priority IN ('Low', 'Medium', 'High', 'Critical')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_cases_owner ON cases(owner_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_cases_assignee ON cases(assignee_id, updated_at);

-- An alert (scored transaction) belongs to at most one case.
CREATE TABLE IF NOT EXISTS case_alerts (
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    analysis_id TEXT NOT NULL UNIQUE REFERENCES analyses(id) ON DELETE CASCADE,
    added_at TEXT NOT NULL,
    added_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    PRIMARY KEY (case_id, analysis_id)
);

CREATE TABLE IF NOT EXISTS case_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_case_notes_case ON case_notes(case_id);

CREATE TABLE IF NOT EXISTS case_attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    filename TEXT NOT NULL,
    media_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
    sha256 TEXT NOT NULL,
    content BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_case_attachments_case ON case_attachments(case_id);

CREATE TABLE IF NOT EXISTS case_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    from_value TEXT,
    to_value TEXT
);
CREATE INDEX IF NOT EXISTS idx_case_events_case ON case_events(case_id);

-- Saved what-if thresholds. These never change the production decision threshold.
CREATE TABLE IF NOT EXISTS threshold_scenarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    name TEXT NOT NULL,
    threshold REAL NOT NULL CHECK (threshold > 0 AND threshold < 1),
    precision REAL NOT NULL,
    recall REAL NOT NULL,
    f1 REAL NOT NULL,
    tp INTEGER NOT NULL, fp INTEGER NOT NULL, tn INTEGER NOT NULL, fn INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
"""

SCHEMA_VERSION = 2


def _migrate(conn: sqlite3.Connection) -> None:
    """Additive, idempotent upgrades for databases created by earlier versions."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version < 2:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(audit_events)")}
        for column in ("record_type", "record_id"):
            if column not in columns:
                conn.execute(f"ALTER TABLE audit_events ADD COLUMN {column} TEXT")  # fixed identifiers, not user input
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_user_created ON audit_events(user_id, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_record ON audit_events(record_id)")
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def utc_offset(**delta: float) -> str:
    return (datetime.now(timezone.utc).replace(microsecond=0) + timedelta(**delta)).isoformat()


@contextmanager
def connect(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open a short-lived connection; commit on success, roll back on error."""
    target = path or database_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        _migrate(conn)


def record_audit(conn: sqlite3.Connection, event_type: str, user_id: int | None = None, detail: str = "", *,
                 record_type: str | None = None, record_id: str | None = None) -> None:
    """Append an audit event. Callers must never pass passwords, tokens, or other secrets in `detail`."""
    conn.execute(
        "INSERT INTO audit_events (user_id, created_at, event_type, detail, record_type, record_id) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, utc_now(), event_type, detail[:500], record_type, record_id),
    )
