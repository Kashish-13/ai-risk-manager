"""Persistence for analyses (alerts), analyst feedback, batch runs, and saved threshold scenarios.

Every query is parameterized. An analysis is visible to its owner and to the owner or
assignee of the case it is linked to. Raw V1–V28 inputs are never stored; only Amount,
model outputs, and (where computed) per-transaction factor contributions are retained.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
from dataclasses import dataclass

import pandas as pd

from services.db import connect, record_audit, utc_now
from services.settings import FEEDBACK_VERDICTS, REVIEW_STATUSES

_ID_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ALERT_SORTS = {
    "Highest risk first": "a.risk_score DESC, a.created_at DESC",
    "Newest first": "a.created_at DESC, a.rowid DESC",
    "Oldest first": "a.created_at ASC, a.rowid ASC",
    "Largest amount first": "a.amount DESC, a.created_at DESC",
}


class RecordNotFound(LookupError):
    pass


def new_id(prefix: str) -> str:
    return f"{prefix}-" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(8))


def needs_review(category: str, flagged: bool) -> bool:
    return bool(flagged) or category in ("HIGH", "CRITICAL")


def initial_status(category: str, flagged: bool) -> str:
    """Flagged or HIGH/CRITICAL analyses open as Pending; the rest are closed automatically (and can be reopened)."""
    return "Pending" if needs_review(category, flagged) else "Closed"


@dataclass(frozen=True)
class ScoredTransaction:
    amount: float
    probability: float
    risk_score: float
    risk_category: str
    flagged: bool
    decision_threshold: float
    model_name: str
    model_fingerprint: str
    top_factors: list[tuple[str, float]] | None = None


# Visible analyses: owned by the user, or linked to a case the user owns or is assigned to.
_VISIBLE = """(a.user_id = ? OR EXISTS (SELECT 1 FROM case_alerts ca JOIN cases c ON c.id = ca.case_id
                WHERE ca.analysis_id = a.id AND (c.owner_id = ? OR c.assignee_id = ?)))"""


def _insert_analysis(conn: sqlite3.Connection, user_id: int, item: ScoredTransaction, source: str,
                     batch_id: str | None = None, batch_row: int | None = None) -> str:
    analysis_id = new_id("AN")
    now = utc_now()
    status = initial_status(item.risk_category, item.flagged)
    conn.execute(
        """INSERT INTO analyses (id, user_id, created_at, updated_at, source, batch_id, batch_row, amount, probability,
               risk_score, risk_category, flagged, decision_threshold, model_name, model_fingerprint, top_factors, review_status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (analysis_id, user_id, now, now, source, batch_id, batch_row, item.amount, item.probability, item.risk_score,
         item.risk_category, int(item.flagged), item.decision_threshold, item.model_name, item.model_fingerprint,
         json.dumps(item.top_factors) if item.top_factors else None, status),
    )
    conn.execute(
        "INSERT INTO review_events (analysis_id, user_id, created_at, event_type, to_value) VALUES (?, ?, ?, ?, ?)",
        (analysis_id, user_id, now, "created" if status == "Pending" else "auto_closed", status),
    )
    return analysis_id


def create_analysis(user_id: int, item: ScoredTransaction) -> str:
    with connect() as conn:
        analysis_id = _insert_analysis(conn, user_id, item, "single")
        record_audit(conn, "analysis_created", user_id, f"{item.risk_category} · score {item.risk_score:.1f}",
                     record_type="analysis", record_id=analysis_id)
        return analysis_id


_ANALYSIS_SELECT = """
SELECT a.*, f.verdict AS feedback_verdict, ca.case_id AS case_id,
       (SELECT COUNT(*) FROM investigation_notes n WHERE n.analysis_id = a.id) AS note_count
FROM analyses a
LEFT JOIN analyst_feedback f ON f.analysis_id = a.id
LEFT JOIN case_alerts ca ON ca.analysis_id = a.id
"""


def list_analyses(user_id: int, *, categories: list[str] | None = None, statuses: list[str] | None = None,
                  sources: list[str] | None = None, date_from: str | None = None, date_to: str | None = None,
                  search: str | None = None, score_min: float | None = None, score_max: float | None = None,
                  flagged_only: bool = False, without_case: bool = False, sort: str = "Newest first",
                  limit: int | None = None) -> pd.DataFrame:
    """The user's own analyses. Used for the transaction history and the alert queue."""
    clauses, params = ["a.user_id = ?"], [user_id]
    for column, values in (("a.risk_category", categories), ("a.review_status", statuses), ("a.source", sources)):
        if values:
            clauses.append(f"{column} IN ({','.join('?' * len(values))})")
            params.extend(values)
    for clause, value in (("a.created_at >= ?", date_from), ("a.created_at < ?", date_to),
                          ("a.risk_score >= ?", score_min), ("a.risk_score <= ?", score_max)):
        if value is not None:
            clauses.append(clause)
            params.append(value)
    if flagged_only:
        clauses.append("a.flagged = 1")
    if without_case:
        clauses.append("ca.case_id IS NULL")
    if search:
        clauses.append("(a.id LIKE ? OR IFNULL(a.batch_id, '') LIKE ? OR IFNULL(ca.case_id, '') LIKE ?)")
        params.extend([f"%{search.strip().upper()}%"] * 3)
    order = ALERT_SORTS.get(sort, ALERT_SORTS["Newest first"])
    query = _ANALYSIS_SELECT + " WHERE " + " AND ".join(clauses) + f" ORDER BY {order}"
    if limit:
        query += " LIMIT ?"
        params.append(limit)
    with connect() as conn:
        frame = pd.read_sql_query(query, conn, params=params)
    frame["flagged"] = frame["flagged"].astype(bool)
    return frame


def _visible(conn: sqlite3.Connection, user_id: int, analysis_id: str) -> sqlite3.Row:
    row = conn.execute(f"SELECT a.* FROM analyses a WHERE a.id = ? AND {_VISIBLE}",
                       (analysis_id, user_id, user_id, user_id)).fetchone()
    if row is None:
        raise RecordNotFound(analysis_id)
    return row


def get_analysis(user_id: int, analysis_id: str) -> dict:
    with connect() as conn:
        row = conn.execute(_ANALYSIS_SELECT + f" WHERE a.id = ? AND {_VISIBLE}",
                           (analysis_id, user_id, user_id, user_id)).fetchone()
    if row is None:
        raise RecordNotFound(analysis_id)
    record = dict(row)
    record["flagged"] = bool(record["flagged"])
    record["top_factors"] = json.loads(record["top_factors"]) if record["top_factors"] else None
    return record


def _set_status(conn: sqlite3.Connection, user_id: int, analysis_id: str, status: str, *, audit: bool = True) -> bool:
    if status not in REVIEW_STATUSES:
        raise ValueError(f"Unknown alert status: {status}")
    current = _visible(conn, user_id, analysis_id)["review_status"]
    if current == status:
        return False
    now = utc_now()
    conn.execute("UPDATE analyses SET review_status = ?, updated_at = ? WHERE id = ?", (status, now, analysis_id))
    conn.execute(
        "INSERT INTO review_events (analysis_id, user_id, created_at, event_type, from_value, to_value) VALUES (?, ?, ?, 'status_changed', ?, ?)",
        (analysis_id, user_id, now, current, status),
    )
    if audit:
        record_audit(conn, "alert_status_changed", user_id, f"{current} → {status}", record_type="analysis", record_id=analysis_id)
    return True


def update_status(user_id: int, analysis_id: str, status: str) -> None:
    with connect() as conn:
        _set_status(conn, user_id, analysis_id, status)


def bulk_update_status(user_id: int, analysis_ids: list[str], status: str) -> int:
    """Change several alerts in one transaction; returns how many actually changed."""
    with connect() as conn:
        return sum(_set_status(conn, user_id, analysis_id, status) for analysis_id in dict.fromkeys(analysis_ids))


def add_note(user_id: int, analysis_id: str, body: str) -> None:
    text = body.strip()
    if not text:
        raise ValueError("Write a note before saving.")
    if len(text) > 2000:
        raise ValueError("Notes are limited to 2,000 characters.")
    with connect() as conn:
        _visible(conn, user_id, analysis_id)
        now = utc_now()
        conn.execute("INSERT INTO investigation_notes (analysis_id, user_id, created_at, body) VALUES (?, ?, ?, ?)", (analysis_id, user_id, now, text))
        conn.execute("UPDATE analyses SET updated_at = ? WHERE id = ?", (now, analysis_id))
        conn.execute(
            "INSERT INTO review_events (analysis_id, user_id, created_at, event_type) VALUES (?, ?, ?, 'note_added')",
            (analysis_id, user_id, now),
        )
        record_audit(conn, "alert_note_added", user_id, record_type="analysis", record_id=analysis_id)


def list_notes(user_id: int, analysis_id: str) -> list[dict]:
    with connect() as conn:
        _visible(conn, user_id, analysis_id)
        rows = conn.execute(
            """SELECT n.created_at, n.body, u.full_name AS author FROM investigation_notes n
               LEFT JOIN users u ON u.id = n.user_id WHERE n.analysis_id = ? ORDER BY n.id DESC""",
            (analysis_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def set_feedback(user_id: int, analysis_id: str, verdict: str) -> None:
    if verdict not in FEEDBACK_VERDICTS:
        raise ValueError(f"Unknown verdict: {verdict}")
    with connect() as conn:
        _visible(conn, user_id, analysis_id)
        existing = conn.execute("SELECT verdict FROM analyst_feedback WHERE analysis_id = ?", (analysis_id,)).fetchone()
        if existing and existing["verdict"] == verdict:
            return
        now = utc_now()
        conn.execute(
            """INSERT INTO analyst_feedback (analysis_id, user_id, verdict, created_at, updated_at) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(analysis_id) DO UPDATE SET verdict = excluded.verdict, user_id = excluded.user_id,
               updated_at = excluded.updated_at""",
            (analysis_id, user_id, verdict, now, now),
        )
        conn.execute(
            "INSERT INTO review_events (analysis_id, user_id, created_at, event_type, from_value, to_value) VALUES (?, ?, ?, 'feedback_recorded', ?, ?)",
            (analysis_id, user_id, now, existing["verdict"] if existing else None, verdict),
        )
        record_audit(conn, "verdict_recorded", user_id, verdict, record_type="analysis", record_id=analysis_id)


def list_events(user_id: int, analysis_id: str) -> list[dict]:
    with connect() as conn:
        _visible(conn, user_id, analysis_id)
        rows = conn.execute(
            """SELECT e.created_at, e.event_type, e.from_value, e.to_value, u.full_name AS author FROM review_events e
               LEFT JOIN users u ON u.id = e.user_id WHERE e.analysis_id = ? ORDER BY e.id DESC""",
            (analysis_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def pending_alert_count(user_id: int) -> int:
    with connect() as conn:
        row = conn.execute("SELECT COUNT(*) FROM analyses WHERE user_id = ? AND review_status = 'Pending'", (user_id,)).fetchone()
    return int(row[0])


def alert_counts(user_id: int) -> dict[str, int]:
    """Counts for alert-queue KPIs, keyed by status plus pending counts per risk level."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT review_status, risk_category, COUNT(*) FROM analyses WHERE user_id = ? GROUP BY review_status, risk_category",
            (user_id,),
        ).fetchall()
    counts: dict[str, int] = {status: 0 for status in REVIEW_STATUSES}
    for status, category, count in rows:
        counts[status] += count
        if status == "Pending":
            counts[f"Pending {category}"] = counts.get(f"Pending {category}", 0) + count
    return counts


def feedback_crosstab(user_id: int) -> pd.DataFrame:
    """Analyst verdicts against the model's original decision (one row per analysis with feedback)."""
    with connect() as conn:
        frame = pd.read_sql_query(
            """SELECT f.verdict, a.flagged, a.risk_category FROM analyst_feedback f
               JOIN analyses a ON a.id = f.analysis_id WHERE a.user_id = ?""",
            conn, params=[user_id],
        )
    frame["flagged"] = frame["flagged"].astype(bool)  # SQLite returns 0/1; callers filter with it as a mask
    return frame


def activity_frame(user_id: int, since: str | None = None) -> pd.DataFrame:
    """All scored transactions: individual analyses plus every scored batch row."""
    single_filter = batch_filter = ""
    if since:
        single_filter, batch_filter = " AND a.created_at >= ?", " AND b.created_at >= ?"
    query = f"""
        SELECT a.created_at, a.risk_score, a.risk_category, a.flagged, 'Single' AS source
        FROM analyses a WHERE a.user_id = ? AND a.source = 'single'{single_filter}
        UNION ALL
        SELECT b.created_at, r.risk_score, r.risk_category, r.flagged, 'Batch' AS source
        FROM batch_results r JOIN batch_runs b ON b.id = r.batch_id WHERE b.user_id = ?{batch_filter}
    """
    params = [user_id] + ([since] if since else []) + [user_id] + ([since] if since else [])
    with connect() as conn:
        frame = pd.read_sql_query(query, conn, params=params)
    frame["flagged"] = frame["flagged"].astype(bool)
    frame["created_at"] = pd.to_datetime(frame["created_at"], utc=True)
    return frame


def save_batch(user_id: int, filename: str, results: pd.DataFrame, rows_received: int, rows_rejected: int,
               queue_high_risk: bool, *, threshold: float, model_name: str, fingerprint: str,
               factors: dict[int, list[tuple[str, float]]] | None = None) -> tuple[str, int]:
    """Persist a scored batch. `results` needs: amount, probability, risk_score, risk_category, flagged; index = row number.

    `factors` optionally maps a row number to its TreeSHAP contributions; they are stored for queued rows only.
    """
    batch_id = new_id("BT")
    now = utc_now()
    factors = factors or {}
    queue_rows = results[results["flagged"] | results["risk_category"].isin(["HIGH", "CRITICAL"])] if queue_high_risk else results.iloc[0:0]
    with connect() as conn:
        conn.execute(
            """INSERT INTO batch_runs (id, user_id, created_at, filename, rows_received, rows_scored, rows_rejected, flagged, queued, model_fingerprint)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (batch_id, user_id, now, filename[:200], rows_received, len(results), rows_rejected, int(results["flagged"].sum()), len(queue_rows), fingerprint),
        )
        conn.executemany(
            "INSERT INTO batch_results (batch_id, row_number, amount, probability, risk_score, risk_category, flagged) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(batch_id, int(idx), float(r.amount), float(r.probability), float(r.risk_score), r.risk_category, int(r.flagged))
             for idx, r in zip(results.index, results.itertuples(index=False))],
        )
        for idx, r in zip(queue_rows.index, queue_rows.itertuples(index=False)):
            _insert_analysis(conn, user_id, ScoredTransaction(
                amount=float(r.amount), probability=float(r.probability), risk_score=float(r.risk_score),
                risk_category=r.risk_category, flagged=bool(r.flagged), decision_threshold=threshold,
                model_name=model_name, model_fingerprint=fingerprint, top_factors=factors.get(int(idx))), "batch", batch_id, int(idx))
        record_audit(conn, "batch_scored", user_id, f"{len(results)} rows scored, {len(queue_rows)} queued",
                     record_type="batch", record_id=batch_id)
    return batch_id, len(queue_rows)


def list_batches(user_id: int) -> pd.DataFrame:
    with connect() as conn:
        return pd.read_sql_query("SELECT * FROM batch_runs WHERE user_id = ? ORDER BY created_at DESC, rowid DESC", conn, params=[user_id])


def batch_results(user_id: int, batch_id: str) -> pd.DataFrame:
    with connect() as conn:
        return pd.read_sql_query(
            """SELECT r.row_number, r.amount, r.probability, r.risk_score, r.risk_category, r.flagged
               FROM batch_results r JOIN batch_runs b ON b.id = r.batch_id
               WHERE b.user_id = ? AND r.batch_id = ? ORDER BY r.row_number""",
            conn, params=[user_id, batch_id],
        )


def investigation_export(user_id: int) -> pd.DataFrame:
    with connect() as conn:
        return pd.read_sql_query(
            """SELECT a.id AS analysis_id, a.created_at, a.source, a.batch_id, ca.case_id, a.amount, a.probability, a.risk_score,
                      a.risk_category, a.flagged AS model_flagged, a.review_status, f.verdict AS analyst_verdict,
                      (SELECT GROUP_CONCAT(n.created_at || ': ' || REPLACE(n.body, char(10), ' '), ' | ')
                         FROM investigation_notes n WHERE n.analysis_id = a.id) AS notes
               FROM analyses a LEFT JOIN analyst_feedback f ON f.analysis_id = a.id
               LEFT JOIN case_alerts ca ON ca.analysis_id = a.id
               WHERE a.user_id = ? AND (a.review_status != 'Closed'
                     OR EXISTS (SELECT 1 FROM review_events e WHERE e.analysis_id = a.id
                                AND e.event_type NOT IN ('created', 'auto_closed')))
               ORDER BY a.created_at DESC""",
            conn, params=[user_id],
        )


def alerts_export(frame: pd.DataFrame) -> pd.DataFrame:
    """Export columns for a set of alerts (model outputs and review state; no input features exist to export)."""
    columns = ["id", "created_at", "source", "batch_id", "batch_row", "case_id", "amount", "probability", "risk_score",
               "risk_category", "flagged", "decision_threshold", "review_status", "feedback_verdict", "model_name", "model_fingerprint"]
    out = frame.reindex(columns=columns).rename(columns={"id": "analysis_id", "flagged": "model_flagged", "feedback_verdict": "analyst_verdict",
                                                         "review_status": "alert_status"})
    return out


def clear_history(user_id: int) -> int:
    """Delete the user's analyses, batch runs, and the cases they own (with notes, evidence, and timelines)."""
    with connect() as conn:
        count = conn.execute("SELECT COUNT(*) FROM analyses WHERE user_id = ?", (user_id,)).fetchone()[0]
        conn.execute("DELETE FROM cases WHERE owner_id = ?", (user_id,))
        conn.execute("DELETE FROM analyses WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM batch_runs WHERE user_id = ?", (user_id,))
        record_audit(conn, "history_cleared", user_id, f"{count} analyses")
    return int(count)


def log_export(user_id: int, report: str) -> None:
    with connect() as conn:
        record_audit(conn, "report_exported", user_id, report, record_type="report", record_id=report)


def log_report_generated(user_id: int, report: str) -> None:
    with connect() as conn:
        record_audit(conn, "report_generated", user_id, report, record_type="report", record_id=report)


# ---- Threshold scenarios (what-if analysis only; production threshold is never changed) ----

def save_scenario(user_id: int, name: str, threshold: float, metrics: dict, note: str = "") -> int:
    label = " ".join(name.split())
    if not 2 <= len(label) <= 80:
        raise ValueError("Name the scenario (2–80 characters).")
    if not 0 < threshold < 1:
        raise ValueError("Threshold must be between 0 and 1.")
    if len(note) > 500:
        raise ValueError("Scenario notes are limited to 500 characters.")
    with connect() as conn:
        cursor = conn.execute(
            """INSERT INTO threshold_scenarios (user_id, created_at, name, threshold, precision, recall, f1, tp, fp, tn, fn, note)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, utc_now(), label, float(threshold), float(metrics["precision"]), float(metrics["recall"]), float(metrics["f1"]),
             int(metrics["tp"]), int(metrics["fp"]), int(metrics["tn"]), int(metrics["fn"]), note.strip()),
        )
        record_audit(conn, "threshold_scenario_saved", user_id, f"{label} @ {threshold:.4f}", record_type="scenario",
                     record_id=str(cursor.lastrowid))
        return int(cursor.lastrowid)


def list_scenarios(user_id: int) -> pd.DataFrame:
    with connect() as conn:
        return pd.read_sql_query("SELECT * FROM threshold_scenarios WHERE user_id = ? ORDER BY id DESC", conn, params=[user_id])


def delete_scenario(user_id: int, scenario_id: int) -> None:
    with connect() as conn:
        cursor = conn.execute("DELETE FROM threshold_scenarios WHERE id = ? AND user_id = ?", (scenario_id, user_id))
        if cursor.rowcount == 0:
            raise RecordNotFound(str(scenario_id))
        record_audit(conn, "threshold_scenario_deleted", user_id, record_type="scenario", record_id=str(scenario_id))
