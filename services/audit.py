"""Read access to the audit trail.

Events are written by the services that perform each action (see `record_audit`). Details
never contain passwords or session tokens. A user sees their own events plus events on
cases they own or are assigned to.
"""
from __future__ import annotations

import pandas as pd

from services.db import connect

ACTIONS: dict[str, tuple[str, str]] = {
    # event_type: (label, category)
    "account_created": ("Account created", "Authentication"),
    "login_success": ("Signed in", "Authentication"),
    "login_failed": ("Failed sign-in attempt", "Authentication"),
    "logout": ("Signed out", "Authentication"),
    "password_changed": ("Password changed", "Authentication"),
    "other_sessions_revoked": ("Other sessions signed out", "Authentication"),
    "analysis_created": ("Transaction analyzed", "Analysis"),
    "batch_scored": ("Batch scored", "Analysis"),
    "alert_status_changed": ("Alert status changed", "Alerts"),
    "alert_note_added": ("Alert note added", "Alerts"),
    "verdict_recorded": ("Analyst verdict recorded", "Alerts"),
    "case_created": ("Case created", "Cases"),
    "case_status_changed": ("Case status changed", "Cases"),
    "case_priority_changed": ("Case priority changed", "Cases"),
    "case_assigned": ("Case assignment changed", "Cases"),
    "case_alerts_linked": ("Alerts linked to case", "Cases"),
    "case_note_added": ("Case note added", "Cases"),
    "case_evidence_added": ("Evidence attached", "Cases"),
    "report_exported": ("Report or export downloaded", "Reports"),
    "report_generated": ("PDF report generated", "Reports"),
    "profile_updated": ("Profile updated", "Settings"),
    "preferences_updated": ("Preferences updated", "Settings"),
    "history_cleared": ("Analysis history cleared", "Settings"),
    "threshold_scenario_saved": ("Threshold scenario saved", "Intelligence"),
    "threshold_scenario_deleted": ("Threshold scenario deleted", "Intelligence"),
}
CATEGORIES = ("Authentication", "Analysis", "Alerts", "Cases", "Reports", "Settings", "Intelligence")


def label(event_type: str) -> str:
    return ACTIONS.get(event_type, (event_type.replace("_", " ").capitalize(), "Other"))[0]


def category(event_type: str) -> str:
    return ACTIONS.get(event_type, ("", "Other"))[1]


def list_events(user_id: int, *, categories: list[str] | None = None, date_from: str | None = None, date_to: str | None = None,
                search: str | None = None, mine_only: bool = False, limit: int = 5000) -> pd.DataFrame:
    if mine_only:
        clauses, params = ["e.user_id = ?"], [user_id]
    else:
        clauses = ["""(e.user_id = ? OR (e.record_type = 'case' AND e.record_id IN
                       (SELECT id FROM cases WHERE owner_id = ? OR assignee_id = ?)))"""]
        params = [user_id, user_id, user_id]
    if categories:
        types = [event for event, (_, cat) in ACTIONS.items() if cat in categories]
        clauses.append(f"e.event_type IN ({','.join('?' * len(types))})" if types else "0")
        params.extend(types)
    for clause, value in (("e.created_at >= ?", date_from), ("e.created_at < ?", date_to)):
        if value:
            clauses.append(clause)
            params.append(value)
    if search:
        term = f"%{search.strip()}%"
        clauses.append("(IFNULL(e.record_id, '') LIKE ? OR e.detail LIKE ?)")
        params.extend([term.upper(), term])
    query = f"""SELECT e.id, e.created_at, e.event_type, e.record_type, e.record_id, e.detail, u.full_name AS user_name
                FROM audit_events e LEFT JOIN users u ON u.id = e.user_id
                WHERE {' AND '.join(clauses)} ORDER BY e.id DESC LIMIT ?"""
    params.append(limit)
    with connect() as conn:
        frame = pd.read_sql_query(query, conn, params=params)
    frame["action"] = frame["event_type"].map(label)
    frame["category"] = frame["event_type"].map(category)
    return frame


def recent_activity(user_id: int, limit: int = 8) -> pd.DataFrame:
    """Latest workspace actions for the command center (excludes routine sign-in events)."""
    frame = list_events(user_id, limit=200)
    frame = frame[~frame["category"].isin(["Authentication"])]
    return frame.head(limit)
