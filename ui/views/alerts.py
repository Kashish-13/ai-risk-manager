"""Fraud Alerts & Investigation: the alert queue, investigation cases, and the audit trail in one place.

Suspicious transactions arrive as alerts ranked by risk. An analyst reviews an alert, opens a
case for anything that needs investigation, records a verdict per transaction, and resolves
the case. Every action lands in the audit trail.
"""
from __future__ import annotations

import streamlit as st

from services import cases as cs
from services import repository as repo
from ui.alert_panel import create_case_dialog
from ui.components import page_header, workflow
from ui.routes import ALERT_VIEWS
from ui.state import user
from ui.views import alert_queue, audit, investigation


def render() -> None:
    me = user()
    (new_col,) = page_header("Fraud Alerts & Investigation",
                             "Suspicious transactions ranked by risk. Review an alert, open a case when it needs investigation, "
                             "record a verdict for each transaction, and resolve the case.", actions=[1.15])
    if new_col.button("New case", type="primary", icon=":material/add:", width="stretch"):
        create_case_dialog(me.id, [])
    workflow(active=(3, 4, 5))

    pending = repo.alert_counts(me.id)["Pending"]
    counts = cs.case_counts(me.id)
    active = counts["Open"] + counts["Investigating"] + counts["Escalated"]
    labels = {"Alert queue": f"Alert queue · {pending:,} pending", "Cases": f"Cases · {active:,} active", "Audit trail": "Audit trail"}
    if st.session_state.get("inv_view") not in ALERT_VIEWS:
        st.session_state["inv_view"] = ALERT_VIEWS[0]
    view = st.segmented_control("View", ALERT_VIEWS, key="inv_view", format_func=labels.get, label_visibility="collapsed",
                                required=True) or ALERT_VIEWS[0]
    {"Alert queue": alert_queue.body, "Cases": investigation.body, "Audit trail": audit.body}[view]()
