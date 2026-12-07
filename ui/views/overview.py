"""Command Center: what was scored, what needs attention, and who is working on it.

Workspace figures come only from transactions scored in this application. Saved model evaluation and
the historical dataset appear in their own clearly labelled reference block, never mixed into activity.
"""
from __future__ import annotations

from datetime import datetime
from html import escape

import streamlit as st

from services import audit
from services import cases as cs
from services import repository as repo
from services.analytics import evaluation_from_metrics
from services.db import utc_offset
from services.reports import to_csv_bytes
from ui import charts
from ui.components import (card, card_title, empty_state, html, kpi_strip, kpi_tile, local_time, page_header, pct, table_height, timeline,
                           tone_table)
from ui.nav import go, open_alerts, open_case
from ui.state import bundle, user
from ui.theme import palette

PERIODS = {"7D": 7, "30D": 30, "90D": 90, "All": None}
PERIOD_TEXT = {"7D": "last 7 days", "30D": "last 30 days", "90D": "last 90 days", "All": "all time"}


def _greeting(name: str) -> str:
    hour = datetime.now().hour
    part = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
    return f"Good {part}, {name.split()[0]}"


def _head_with_link(title: str, subtitle: str, label: str, key: str) -> bool:
    left, right = st.columns([4, 1.3], vertical_alignment="bottom")
    with left:
        card_title(title, subtitle)
    return right.button(label, type="tertiary", icon=":material/arrow_forward:", key=key, width="stretch")


def _metrics(me_id: int, activity, period: str, model, evaluation) -> None:
    p = palette()
    counts = repo.alert_counts(me_id)
    case_counts = cs.case_counts(me_id)
    active = case_counts["Open"] + case_counts["Investigating"] + case_counts["Escalated"]
    flagged = int(activity["flagged"].sum())
    rate = f"{flagged / len(activity):.1%} of analyzed" if len(activity) else "None analyzed yet"
    tiles = [
        ("analyzed", "Transactions analyzed", f"{len(activity):,}", f"Single + batch · {PERIOD_TEXT[period]}", None, "History",
         lambda: go("transactions")),
        ("flagged", "Flagged by model", f"{flagged:,}", rate, p["accent"], "Flagged alerts",
         lambda: open_alerts(statuses=None, flagged_only=True)),
        ("critical", "Critical alerts pending", f"{counts.get('Pending CRITICAL', 0):,}", f"{counts['Pending']:,} pending in total",
         p["risk"]["CRITICAL"], "Triage", lambda: open_alerts(statuses=["Pending"], priorities=["CRITICAL"])),
        ("cases", "Active investigations", f"{active:,}", f"{case_counts['Assigned to me']:,} assigned to you", p["risk"]["MEDIUM"],
         "Workspace", lambda: go("investigation", cs_statuses=["Open", "Investigating", "Escalated"], cs_focus=None)),
        ("model", "Model recall · held-out", pct(evaluation.recall, 1), f"Precision {pct(evaluation.precision, 1)} · saved",
         None, "Model health", lambda: go("performance")),
    ]
    for column, (key, label, value, note_text, color, action, target) in zip(kpi_strip("cc", len(tiles)), tiles):
        with column:
            if kpi_tile(f"cc-{key}", label, value, note_text, action=action, color=color):
                target()


def _alerts(me_id: int) -> None:
    with card("cc-alerts"):
        frame = repo.list_analyses(me_id, statuses=["Pending"], sort="Highest risk first", limit=8)
        if _head_with_link("Alerts needing attention", "Pending review, highest risk first · select a row to open it", "All alerts", "cc-all-alerts"):
            open_alerts(statuses=["Pending"])
        if frame.empty:
            empty_state("task_alt", "Queue is clear", "No alerts are waiting for review. Flagged and HIGH/CRITICAL transactions you score appear here.")
            return
        view = frame.assign(Priority=frame["risk_category"].str.title(), Scored=frame["created_at"].map(lambda v: local_time(v, "%d %b, %H:%M")))
        view = view.rename(columns={"id": "Alert ID", "risk_score": "Risk score", "amount": "Amount", "review_status": "Status"})
        view = view[["Alert ID", "Priority", "Risk score", "Amount", "Status", "Scored"]]
        event = st.dataframe(tone_table(view, risk=("Priority",), status=("Status",)), hide_index=True, on_select="rerun",
                             selection_mode="single-row", key="cc_alert_table", height=table_height(len(view), 330),
                             column_config={"Risk score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.1f"),
                                            "Amount": st.column_config.NumberColumn(format="%.2f"),
                                            "Alert ID": st.column_config.TextColumn(width=120)})
        if event.selection.rows:
            target = view.iloc[event.selection.rows[0]]["Alert ID"]
            st.session_state.pop("cc_alert_table", None)  # do not reopen it when returning here
            open_alerts(statuses=["Pending"], focus=target)


def _cases(me_id: int) -> None:
    with card("cc-cases"):
        frame = cs.list_cases(me_id, statuses=["Open", "Investigating", "Escalated"]).head(8)
        if _head_with_link("Investigations", "Active cases you own or are assigned · select a row to open the case", "Workspace", "cc-all-cases"):
            go("investigation", cs_statuses=["Open", "Investigating", "Escalated"], cs_focus=None)
        if frame.empty:
            empty_state("folder_managed", "No active investigations", "Create a case from an alert to group related transactions and record verdicts.")
            return
        view = frame.assign(Assignee=frame["assignee_name"].fillna("Unassigned"),
                            Verdicts=frame["verdict_count"].astype(str) + " / " + frame["alert_count"].astype(str),
                            Updated=frame["updated_at"].map(lambda v: local_time(v, "%d %b")))
        view = view.rename(columns={"id": "Case ID", "title": "Title", "priority": "Priority", "status": "Status"})
        view = view[["Case ID", "Title", "Priority", "Status", "Assignee", "Verdicts", "Updated"]]
        event = st.dataframe(tone_table(view, risk=("Priority",), status=("Status",)), hide_index=True, on_select="rerun",
                             selection_mode="single-row", key="cc_case_table", height=table_height(len(view), 330),
                             column_config={"Case ID": st.column_config.TextColumn(width=112), "Title": st.column_config.TextColumn(width=200),
                                            "Priority": st.column_config.TextColumn(width=72), "Status": st.column_config.TextColumn(width=104),
                                            "Assignee": st.column_config.TextColumn(width=110), "Updated": st.column_config.TextColumn(width=64),
                                            "Verdicts": st.column_config.TextColumn(width=64, help="Linked transactions with an analyst verdict")})
        if event.selection.rows:
            target = view.iloc[event.selection.rows[0]]["Case ID"]
            st.session_state.pop("cc_case_table", None)
            open_case(target)


def _activity(me_id: int) -> None:
    with card("cc-activity"):
        if _head_with_link("Recent activity", "Actions in your workspace and cases", "Audit trail", "cc-audit"):
            go("audit")
        events = audit.recent_activity(me_id, limit=7)
        if events.empty:
            empty_state("history", "No activity yet", "Analyses, reviews, and case updates appear here.")
            return
        timeline([(f"{e.action}{' · ' + e.record_id if e.record_id else ''}", local_time(e.created_at, "%d %b, %H:%M"), e.user_name or "")
                  for e in events.itertuples()])


def _reference(model, evaluation) -> None:
    meta = model.metadata
    rows, fraud = int(meta.get("dataset_rows", 0)), int(meta.get("dataset_fraud_count", 0))
    with card("cc-reference"):
        card_title("Model & data reference", "Fixed reference figures — not live activity")
        items = [("Model", f'{escape(model.model_name)} <span class="mono" style="display:inline;color:var(--text-3);font-size:12px">'
                           f'{escape(model.fingerprint)}</span>'),
                 ("Decision threshold", f"{model.threshold:.4f}"),
                 ("Held-out precision", pct(evaluation.precision)),
                 ("Held-out recall", pct(evaluation.recall)),
                 ("PR-AUC", pct(evaluation.pr_auc)),
                 ("Test set", f"{evaluation.total:,} · {evaluation.actual_fraud} fraud")]
        if rows:
            items += [("Historical dataset", f"{rows:,} rows"), ("Labelled fraud", f"{fraud:,} · {fraud / rows:.3%}")]
        html('<div class="airm-kv">' + "".join(f"<div><span>{label}</span><b>{value}</b></div>" for label, value in items) + "</div>")
        a, b = st.columns(2)
        if a.button("Explore patterns", icon=":material/scatter_plot:", width="stretch", key="cc-explore"):
            go("explorer")
        if b.button("Simulate thresholds", icon=":material/tune:", width="stretch", key="cc-simulate"):
            go("simulator")


def render() -> None:
    model, me = bundle(), user()
    evaluation = evaluation_from_metrics(model.test_metrics)
    period = st.session_state.get("ov_period") or "30D"
    if period not in PERIODS:  # sessions from an earlier version stored "30 days"
        period = st.session_state["ov_period"] = "30D"
    days = PERIODS.get(period)
    activity = repo.activity_frame(me.id, utc_offset(days=-days) if days else None)

    period_col, refresh_col, export_col = page_header(
        "Command Center", f"{_greeting(me.full_name)}. Here is what needs attention in your workspace.",
        actions=[2.2, 1.05, 1.0], eyebrow=datetime.now().strftime("%A, %d %B"))
    period_col.segmented_control("Period", list(PERIODS), default="30D", key="ov_period", label_visibility="collapsed", width="stretch")
    if refresh_col.button("Refresh", icon=":material/refresh:", width="stretch", help="Reload the latest data from the workspace database"):
        st.rerun()
    export = activity.assign(created_at=activity["created_at"].astype(str))[["created_at", "source", "risk_score", "risk_category", "flagged"]]
    export_col.download_button("Export", data=to_csv_bytes(export), file_name=f"workspace_activity_{period.lower()}.csv", mime="text/csv",
                               icon=":material/download:", width="stretch", disabled=activity.empty,
                               help="Scored transactions in this period (CSV)", on_click=repo.log_export,
                               args=(me.id, f"command_center_activity ({len(activity)} rows)"))

    _metrics(me.id, activity, period, model, evaluation)

    left, right = st.columns([2, 1], gap="large")
    if activity.empty:
        with left, card("cc-trend"):
            card_title("Scoring activity", f"Transactions scored in this application · {PERIOD_TEXT[period]}")
            empty_state("insights", "Nothing scored in this period",
                        "Score a single transaction or upload a CSV batch. Activity charts use only analyses run in this application.")
            a, b, _ = st.columns([1, 1, 1.2])
            if a.button("Analyze a transaction", type="primary", width="stretch", icon=":material/query_stats:"):
                go("analyze")
            if b.button("Upload a batch", width="stretch", icon=":material/upload_file:"):
                go("batch")
        with right, card("cc-dist"):
            card_title("Risk mix", "Share of scored transactions by risk band")
            empty_state("donut_small", "No scores yet", "The risk mix appears once transactions are scored.")
    else:
        with left, card("cc-trend"):
            card_title("Scoring activity", f"Transactions scored per day by risk band · {len(activity):,} in the {PERIOD_TEXT[period]}")
            charts.show(charts.activity_over_time(activity, height=260), key="cc_trend")
        with right, card("cc-dist"):
            card_title("Risk mix", f"{len(activity):,} scored transactions · {PERIOD_TEXT[period]}")
            charts.show(charts.risk_distribution(activity["risk_category"].value_counts().to_dict(), height=232), key="cc_dist")

    left, right = st.columns([2, 1], gap="large")
    with left:
        _alerts(me.id)
    with right:
        _activity(me.id)

    left, right = st.columns([2, 1], gap="large")
    with left:
        _cases(me.id)
    with right:
        _reference(model, evaluation)
