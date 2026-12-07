"""Audit Trail: who did what, when, and to which record."""
from __future__ import annotations

from datetime import datetime

import streamlit as st

from services import audit
from services import repository as repo
from services.reports import to_csv_bytes
from ui import charts
from ui.components import Metric, card, card_title, empty_state, local_time, metric_strip, note, page_header, table_height, utc_day_bounds
from ui.state import user

SCOPES = {"My actions and my cases": False, "Only my actions": True}


def render() -> None:
    me = user()
    page_header("Audit Trail", "A permanent record of sign-ins, analyses, alert and case actions, exports, and settings changes.")
    with card("au-filters"):
        a, b, c, d = st.columns([1.2, 1.8, 1.2, 1.2])
        search = a.text_input("Record ID or detail", placeholder="AN-…, CS-…, BT-…", key="au_search")
        categories = b.multiselect("Category", audit.CATEGORIES, key="au_categories", placeholder="All categories")
        dates = c.date_input("Date range", value=(), key="au_dates", format="DD/MM/YYYY")
        scope = d.selectbox("Scope", list(SCOPES), key="au_scope",
                            help="Your cases include actions by other analysts on cases you own or are assigned to.")
    start, end = (dates[0], dates[-1]) if isinstance(dates, (list, tuple)) and dates else (None, None)
    lo, hi = utc_day_bounds(start, end)
    events = audit.list_events(me.id, categories=categories or None, date_from=lo, date_to=hi, search=search or None, mine_only=SCOPES[scope])
    counts = events["category"].value_counts()
    metric_strip([
        Metric("Events in view", f"{len(events):,}", "Newest first" if len(events) else "—"),
        Metric("Sign-in activity", f"{int(counts.get('Authentication', 0)):,}", "Sign-ins, sign-outs, failures"),
        Metric("Alert & analysis actions", f"{int(counts.get('Alerts', 0) + counts.get('Analysis', 0)):,}", "Scoring, reviews, verdicts, notes"),
        Metric("Case actions", f"{int(counts.get('Cases', 0)):,}", "Creation, status, assignment, evidence"),
        Metric("Exports & reports", f"{int(counts.get('Reports', 0)):,}", "Files downloaded or generated"),
    ])
    if events.empty:
        with card("au-empty"):
            empty_state("history", "No events match", "Actions you take in the workspace appear here as they happen.")
        return
    with card("au-chart"):
        card_title("Activity by day", "Events per day, by category (local time)")
        charts.show(charts.events_per_day(events), key="au_chart")
    with card("au-table"):
        top, action = st.columns([3, 1], vertical_alignment="center")
        with top:
            card_title("Event log", f"{len(events):,} event(s) · passwords and session tokens are never recorded")
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        export = events[["created_at", "user_name", "category", "action", "event_type", "record_type", "record_id", "detail"]]
        action.download_button("Export CSV", data=to_csv_bytes(export), file_name=f"audit_trail_{stamp}.csv", mime="text/csv",
                               icon=":material/download:", width="stretch", on_click=repo.log_export, args=(me.id, f"audit_csv ({len(events)} events)"))
        view = events.assign(Time=events["created_at"].map(lambda v: local_time(v, "%d %b %Y, %H:%M:%S")),
                             Record=events["record_type"].fillna("").str.capitalize())
        view = view.rename(columns={"user_name": "User", "category": "Category", "action": "Action", "record_id": "Record ID", "detail": "Detail"})
        st.dataframe(view[["Time", "User", "Category", "Action", "Record", "Record ID", "Detail"]].fillna("—"), hide_index=True,
                     height=table_height(len(view), 560), column_config={"Detail": st.column_config.TextColumn(width="large")})
    note("Audit events are append-only in normal use and stored in the local SQLite database. Clearing analysis history removes "
         "analyses and cases but keeps their audit events.", "Retention.")
