"""Investigation cases: groups of alerts worked by an analyst, with notes, evidence, and a timeline.

A case is visible to its owner (creator) and its assignee. Linking an alert to a case marks
the alert Escalated. Analyst verdicts stay on each linked transaction (analyst_feedback) and
are never written over the model's prediction.
"""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import PurePath

import pandas as pd

from services.db import connect, record_audit, utc_now
from services.repository import RecordNotFound, _set_status, _visible, new_id
from services.settings import ATTACHMENT_MAX_BYTES, ATTACHMENT_TYPES, CASE_PRIORITIES, CASE_STATUSES, PRIORITY_FOR_RISK

_RISK_ORDER = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
_CASE_VISIBLE = "(c.owner_id = ? OR c.assignee_id = ?)"


class CaseError(ValueError):
    """A user-facing validation error for case operations."""


def _case_row(conn: sqlite3.Connection, user_id: int, case_id: str) -> sqlite3.Row:
    row = conn.execute(f"SELECT c.* FROM cases c WHERE c.id = ? AND {_CASE_VISIBLE}", (case_id, user_id, user_id)).fetchone()
    if row is None:
        raise RecordNotFound(case_id)
    return row


def _event(conn: sqlite3.Connection, case_id: str, user_id: int, event_type: str, old: str | None = None, new: str | None = None) -> None:
    now = utc_now()
    conn.execute("INSERT INTO case_events (case_id, user_id, created_at, event_type, from_value, to_value) VALUES (?, ?, ?, ?, ?, ?)",
                 (case_id, user_id, now, event_type, old, new))
    conn.execute("UPDATE cases SET updated_at = ? WHERE id = ?", (now, case_id))


def _check_assignee(conn: sqlite3.Connection, assignee_id: int | None) -> None:
    if assignee_id is not None and conn.execute("SELECT 1 FROM users WHERE id = ?", (assignee_id,)).fetchone() is None:
        raise CaseError("The selected analyst does not exist.")


def _link_alerts(conn: sqlite3.Connection, user_id: int, case_id: str, analysis_ids: list[str]) -> list[str]:
    linked = []
    for analysis_id in dict.fromkeys(analysis_ids):
        row = _visible(conn, user_id, analysis_id)
        if row["user_id"] != user_id:
            raise CaseError(f"{analysis_id} belongs to another analyst's workspace.")
        existing = conn.execute("SELECT case_id FROM case_alerts WHERE analysis_id = ?", (analysis_id,)).fetchone()
        if existing:
            if existing["case_id"] == case_id:
                continue
            raise CaseError(f"{analysis_id} is already part of case {existing['case_id']}.")
        conn.execute("INSERT INTO case_alerts (case_id, analysis_id, added_at, added_by) VALUES (?, ?, ?, ?)",
                     (case_id, analysis_id, utc_now(), user_id))
        _set_status(conn, user_id, analysis_id, "Escalated", audit=False)
        _event(conn, case_id, user_id, "alert_linked", None, analysis_id)
        linked.append(analysis_id)
    return linked


def suggested_priority(categories: list[str]) -> str:
    if not categories:
        return "Medium"
    return PRIORITY_FOR_RISK[max(categories, key=lambda c: _RISK_ORDER.get(c, 0))]


def create_case(user_id: int, title: str, *, description: str = "", priority: str | None = None,
                assignee_id: int | None = None, analysis_ids: list[str] | None = None) -> str:
    name = " ".join(title.split())
    if not 3 <= len(name) <= 120:
        raise CaseError("Give the case a title of 3–120 characters.")
    if len(description) > 2000:
        raise CaseError("The description is limited to 2,000 characters.")
    ids = list(analysis_ids or [])
    with connect() as conn:
        categories = [_visible(conn, user_id, a)["risk_category"] for a in ids]
        chosen = priority or suggested_priority(categories)
        if chosen not in CASE_PRIORITIES:
            raise CaseError(f"Unknown priority: {chosen}")
        _check_assignee(conn, assignee_id)
        case_id = new_id("CS")
        now = utc_now()
        conn.execute(
            """INSERT INTO cases (id, owner_id, assignee_id, title, description, status, priority, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 'Open', ?, ?, ?)""",
            (case_id, user_id, assignee_id, name, description.strip(), chosen, now, now),
        )
        _event(conn, case_id, user_id, "created", None, "Open")
        if assignee_id is not None:
            _event(conn, case_id, user_id, "assigned", None, _name(conn, assignee_id))
        _link_alerts(conn, user_id, case_id, ids)
        record_audit(conn, "case_created", user_id, f"{chosen} · {len(ids)} alert(s)", record_type="case", record_id=case_id)
    return case_id


def add_alerts(user_id: int, case_id: str, analysis_ids: list[str]) -> int:
    with connect() as conn:
        _case_row(conn, user_id, case_id)
        linked = _link_alerts(conn, user_id, case_id, analysis_ids)
        if linked:
            record_audit(conn, "case_alerts_linked", user_id, ", ".join(linked)[:500], record_type="case", record_id=case_id)
    return len(linked)


def _name(conn: sqlite3.Connection, user_id: int | None) -> str:
    if user_id is None:
        return "Unassigned"
    row = conn.execute("SELECT full_name FROM users WHERE id = ?", (user_id,)).fetchone()
    return row["full_name"] if row else "Unknown analyst"


def unresolved_verdicts(conn: sqlite3.Connection, case_id: str) -> list[str]:
    rows = conn.execute(
        """SELECT ca.analysis_id FROM case_alerts ca LEFT JOIN analyst_feedback f ON f.analysis_id = ca.analysis_id
           WHERE ca.case_id = ? AND f.verdict IS NULL ORDER BY ca.analysis_id""", (case_id,)).fetchall()
    return [row[0] for row in rows]


def update_case(user_id: int, case_id: str, *, status: str | None = None, priority: str | None = None,
                assignee_id: int | None | str = "unchanged") -> None:
    """Change status, priority, and/or assignee. Pass assignee_id=None to unassign."""
    with connect() as conn:
        case = _case_row(conn, user_id, case_id)
        if status is not None and status != case["status"]:
            if status not in CASE_STATUSES:
                raise CaseError(f"Unknown case status: {status}")
            if status == "Resolved" and (missing := unresolved_verdicts(conn, case_id)):
                raise CaseError("Record an analyst verdict for every linked transaction before resolving: " + ", ".join(missing) + ".")
            conn.execute("UPDATE cases SET status = ?, resolved_at = ? WHERE id = ?",
                         (status, utc_now() if status == "Resolved" else None, case_id))
            _event(conn, case_id, user_id, "status_changed", case["status"], status)
            record_audit(conn, "case_status_changed", user_id, f"{case['status']} → {status}", record_type="case", record_id=case_id)
        if priority is not None and priority != case["priority"]:
            if priority not in CASE_PRIORITIES:
                raise CaseError(f"Unknown priority: {priority}")
            conn.execute("UPDATE cases SET priority = ? WHERE id = ?", (priority, case_id))
            _event(conn, case_id, user_id, "priority_changed", case["priority"], priority)
            record_audit(conn, "case_priority_changed", user_id, f"{case['priority']} → {priority}", record_type="case", record_id=case_id)
        if assignee_id != "unchanged" and assignee_id != case["assignee_id"]:
            _check_assignee(conn, assignee_id)
            conn.execute("UPDATE cases SET assignee_id = ? WHERE id = ?", (assignee_id, case_id))
            old, new = _name(conn, case["assignee_id"]), _name(conn, assignee_id)
            _event(conn, case_id, user_id, "assigned", old, new)
            record_audit(conn, "case_assigned", user_id, f"{old} → {new}", record_type="case", record_id=case_id)


_CASE_SELECT = """
SELECT c.*, o.full_name AS owner_name, s.full_name AS assignee_name,
       (SELECT COUNT(*) FROM case_alerts ca WHERE ca.case_id = c.id) AS alert_count,
       (SELECT COUNT(*) FROM case_alerts ca JOIN analyst_feedback f ON f.analysis_id = ca.analysis_id WHERE ca.case_id = c.id) AS verdict_count,
       (SELECT MAX(a.risk_score) FROM case_alerts ca JOIN analyses a ON a.id = ca.analysis_id WHERE ca.case_id = c.id) AS max_risk_score,
       (SELECT COUNT(*) FROM case_notes n WHERE n.case_id = c.id) AS note_count,
       (SELECT COUNT(*) FROM case_attachments t WHERE t.case_id = c.id) AS attachment_count
FROM cases c JOIN users o ON o.id = c.owner_id LEFT JOIN users s ON s.id = c.assignee_id
"""


def list_cases(user_id: int, *, statuses: list[str] | None = None, priorities: list[str] | None = None,
               assignee: str = "all", search: str | None = None) -> pd.DataFrame:
    """Cases the user owns or is assigned. `assignee` is 'all', 'me', or 'unassigned'."""
    clauses, params = [_CASE_VISIBLE], [user_id, user_id]
    for column, values in (("c.status", statuses), ("c.priority", priorities)):
        if values:
            clauses.append(f"{column} IN ({','.join('?' * len(values))})")
            params.extend(values)
    if assignee == "me":
        clauses.append("c.assignee_id = ?")
        params.append(user_id)
    elif assignee == "unassigned":
        clauses.append("c.assignee_id IS NULL")
    if search:
        term = f"%{search.strip()}%"
        clauses.append("(c.id LIKE ? OR c.title LIKE ? OR EXISTS (SELECT 1 FROM case_alerts ca WHERE ca.case_id = c.id AND ca.analysis_id LIKE ?))")
        params.extend([term.upper(), term, term.upper()])
    query = _CASE_SELECT + " WHERE " + " AND ".join(clauses) + """
        ORDER BY CASE c.status WHEN 'Resolved' THEN 1 ELSE 0 END,
                 CASE c.priority WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END, c.updated_at DESC"""
    with connect() as conn:
        return pd.read_sql_query(query, conn, params=params)


def case_counts(user_id: int) -> dict[str, int]:
    with connect() as conn:
        rows = conn.execute(f"SELECT c.status, COUNT(*) FROM cases c WHERE {_CASE_VISIBLE} GROUP BY c.status", (user_id, user_id)).fetchall()
        mine = conn.execute("SELECT COUNT(*) FROM cases WHERE assignee_id = ? AND status != 'Resolved'", (user_id,)).fetchone()[0]
    counts = {status: 0 for status in CASE_STATUSES}
    counts.update({row[0]: row[1] for row in rows})
    counts["Assigned to me"] = int(mine)
    return counts


def get_case(user_id: int, case_id: str) -> dict:
    with connect() as conn:
        row = conn.execute(_CASE_SELECT + f" WHERE c.id = ? AND {_CASE_VISIBLE}", (case_id, user_id, user_id)).fetchone()
        if row is None:
            raise RecordNotFound(case_id)
        alerts = pd.read_sql_query(
            """SELECT a.*, f.verdict AS feedback_verdict, ca.added_at,
                      (SELECT COUNT(*) FROM investigation_notes n WHERE n.analysis_id = a.id) AS note_count
               FROM case_alerts ca JOIN analyses a ON a.id = ca.analysis_id
               LEFT JOIN analyst_feedback f ON f.analysis_id = a.id
               WHERE ca.case_id = ? ORDER BY a.risk_score DESC""", conn, params=[case_id])
        missing = unresolved_verdicts(conn, case_id)
    record = dict(row)
    alerts["flagged"] = alerts["flagged"].astype(bool)
    record["alerts"] = alerts
    record["missing_verdicts"] = missing
    return record


def case_for_alert(user_id: int, analysis_id: str) -> str | None:
    with connect() as conn:
        _visible(conn, user_id, analysis_id)
        row = conn.execute("SELECT case_id FROM case_alerts WHERE analysis_id = ?", (analysis_id,)).fetchone()
    return row["case_id"] if row else None


def add_case_note(user_id: int, case_id: str, body: str) -> None:
    text = body.strip()
    if not text:
        raise CaseError("Write a note before saving.")
    if len(text) > 4000:
        raise CaseError("Case notes are limited to 4,000 characters.")
    with connect() as conn:
        _case_row(conn, user_id, case_id)
        conn.execute("INSERT INTO case_notes (case_id, user_id, created_at, body) VALUES (?, ?, ?, ?)", (case_id, user_id, utc_now(), text))
        _event(conn, case_id, user_id, "note_added")
        record_audit(conn, "case_note_added", user_id, record_type="case", record_id=case_id)


def list_case_notes(user_id: int, case_id: str) -> list[dict]:
    with connect() as conn:
        _case_row(conn, user_id, case_id)
        rows = conn.execute(
            """SELECT n.created_at, n.body, u.full_name AS author FROM case_notes n LEFT JOIN users u ON u.id = n.user_id
               WHERE n.case_id = ? ORDER BY n.id DESC""", (case_id,)).fetchall()
    return [dict(row) for row in rows]


_SIGNATURES = {"pdf": (b"%PDF",), "png": (b"\x89PNG\r\n\x1a\n",), "jpg": (b"\xff\xd8\xff",), "jpeg": (b"\xff\xd8\xff",)}


def validate_attachment(filename: str, data: bytes) -> tuple[str, str]:
    """Return (safe filename, media type) or raise CaseError. Content must match the declared type."""
    name = PurePath(filename.replace("\\", "/")).name.strip()[:120]
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension not in ATTACHMENT_TYPES:
        raise CaseError("Attach a PDF, PNG, JPG, CSV, or TXT file.")
    if not data:
        raise CaseError("The file is empty.")
    if len(data) > ATTACHMENT_MAX_BYTES:
        raise CaseError(f"Files are limited to {ATTACHMENT_MAX_BYTES // (1024 * 1024)} MB.")
    signatures = _SIGNATURES.get(extension)
    if signatures and not data.startswith(signatures):
        raise CaseError(f"The file content does not match its .{extension} extension.")
    if extension in ("csv", "txt"):
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise CaseError("Text and CSV evidence must be UTF-8 encoded.") from exc
    return name, ATTACHMENT_TYPES[extension]


def add_attachment(user_id: int, case_id: str, filename: str, data: bytes) -> int:
    name, media_type = validate_attachment(filename, data)
    with connect() as conn:
        _case_row(conn, user_id, case_id)
        cursor = conn.execute(
            """INSERT INTO case_attachments (case_id, user_id, created_at, filename, media_type, size_bytes, sha256, content)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (case_id, user_id, utc_now(), name, media_type, len(data), hashlib.sha256(data).hexdigest(), data),
        )
        _event(conn, case_id, user_id, "evidence_added", None, name)
        record_audit(conn, "case_evidence_added", user_id, name, record_type="case", record_id=case_id)
        return int(cursor.lastrowid)


def list_attachments(user_id: int, case_id: str) -> list[dict]:
    with connect() as conn:
        _case_row(conn, user_id, case_id)
        rows = conn.execute(
            """SELECT t.id, t.created_at, t.filename, t.media_type, t.size_bytes, t.sha256, u.full_name AS author
               FROM case_attachments t LEFT JOIN users u ON u.id = t.user_id WHERE t.case_id = ? ORDER BY t.id DESC""",
            (case_id,)).fetchall()
    return [dict(row) for row in rows]


def get_attachment(user_id: int, case_id: str, attachment_id: int) -> dict:
    with connect() as conn:
        _case_row(conn, user_id, case_id)
        row = conn.execute("SELECT filename, media_type, content FROM case_attachments WHERE id = ? AND case_id = ?",
                           (attachment_id, case_id)).fetchone()
    if row is None:
        raise RecordNotFound(str(attachment_id))
    return dict(row)


def timeline(user_id: int, case_id: str) -> pd.DataFrame:
    """Case events plus the review history of every linked transaction, newest first."""
    with connect() as conn:
        _case_row(conn, user_id, case_id)
        return pd.read_sql_query(
            """SELECT e.created_at, 'case' AS scope, ? AS record_id, e.event_type, e.from_value, e.to_value, u.full_name AS author
               FROM case_events e LEFT JOIN users u ON u.id = e.user_id WHERE e.case_id = ?
               UNION ALL
               SELECT r.created_at, 'transaction', r.analysis_id, r.event_type, r.from_value, r.to_value, u.full_name
               FROM review_events r JOIN case_alerts ca ON ca.analysis_id = r.analysis_id LEFT JOIN users u ON u.id = r.user_id
               WHERE ca.case_id = ?
               ORDER BY 1 DESC""", conn, params=[case_id, case_id, case_id])


def list_analysts() -> pd.DataFrame:
    """Registered analysts who can be assigned cases (names and emails only)."""
    with connect() as conn:
        return pd.read_sql_query("SELECT id, full_name, email FROM users ORDER BY full_name", conn)


def cases_export(user_id: int) -> pd.DataFrame:
    frame = list_cases(user_id)
    columns = ["id", "title", "status", "priority", "owner_name", "assignee_name", "alert_count", "verdict_count", "max_risk_score",
               "note_count", "attachment_count", "created_at", "updated_at", "resolved_at"]
    return frame.reindex(columns=columns).rename(columns={"id": "case_id", "owner_name": "owner", "assignee_name": "assignee"})
