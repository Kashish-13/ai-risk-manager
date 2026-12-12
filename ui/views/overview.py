"""Dashboard: fraud monitoring for the transactions scored in this workspace.

Live figures come only from transactions scored in this application. The model's held-out
evaluation and the historical dataset appear in their own labelled block and are never mixed
into live activity.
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
from services.reports import risk_summary_pdf, to_csv_bytes
from ui import charts
from ui.components import (card, card_title, empty_state, html, kpi_strip, kpi_tile, local_time, note, page_header, pct, table_height,
                           tone_table, workflow)
from ui.nav import go, open_alerts, open_cases
from ui.state import bundle, user
from ui.theme import palette

PERIODS = {"7D": 7, "30D": 30, "90D": 90, "All": None}
PERIOD_TEXT = {"7D": "last 7 days", "30D": "last 30 days", "90D": "last 90 days", "All": "all time"}
ACTIVE = ["Open", "Investigating", "Escalated"]


def _greeting(name: str) -> str:
    hour = datetime.now().hour
    part = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
    return f"Good {part}, {name.split()[0]}"


def _head_with_link(title: str, subtitle: str, label: str, key: str) -> bool:
    left, right = st.columns([4, 1.3], vertical_alignment="bottom")
    with left:
        card_title(title, subtitle)
    return right.button(label, type="tertiary", icon=":material/arrow_forward:", key=key, width="stretch")


def _header(me, model, activity, period: str) -> None:
    period_col, report_col, export_col = page_header(
        "Dashboard", f"{_greeting(me.full_name)}. Here is the fraud picture for transactions scored in your workspace.",
        actions=[2.1, 1.55, 1.0], eyebrow=datetime.now().strftime("%A, %d %B"))
    period_col.segmented_control("Period", list(PERIODS), default="30D", key="ov_period", label_visibility="collapsed", width="stretch")
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    evaluation = evaluation_from_metrics(model.test_metrics)

    def summary_pdf() -> bytes:
        return risk_summary_pdf(user_name=me.full_name, bundle=model, evaluation=evaluation, activity=repo.activity_frame(me.id),
                                cases=repo.investigation_export(me.id), feedback=repo.feedback_crosstab(me.id))

    report_col.download_button("Summary report", data=summary_pdf, file_name=f"fraud_analysis_summary_{stamp}.pdf", mime="application/pdf",
                               icon=":material/picture_as_pdf:", width="stretch", type="primary", on_click=repo.log_report_generated,
                               args=(me.id, "risk_summary_pdf"),
                               help="PDF: workspace activity, risk mix, held-out model metrics, analyst feedback, and investigations")
    with export_col.popover("Export", icon=":material/download:", width="stretch"):
        st.caption("CSV exports · each download is recorded in the audit trail")
        history = lambda: to_csv_bytes(repo.list_analyses(me.id).drop(columns=["top_factors", "user_id"], errors="ignore"))  # noqa: E731
        st.download_button("Analysis history", data=history, file_name=f"analysis_history_{stamp}.csv", mime="text/csv", width="stretch",
                           icon=":material/receipt_long:", on_click=repo.log_export, args=(me.id, "analysis_history"))
        st.download_button("Alert review report", data=lambda: to_csv_bytes(repo.investigation_export(me.id)),
                           file_name=f"alert_review_{stamp}.csv", mime="text/csv", width="stretch", icon=":material/notifications:",
                           on_click=repo.log_export, args=(me.id, "investigation_report"))
        st.download_button("Investigation cases", data=lambda: to_csv_bytes(cs.cases_export(me.id)), file_name=f"cases_{stamp}.csv",
                           mime="text/csv", width="stretch", icon=":material/folder_managed:", on_click=repo.log_export, args=(me.id, "cases_csv"))
        audit_cols = ["created_at", "user_name", "category", "action", "event_type", "record_type", "record_id", "detail"]
        st.download_button("Audit trail", data=lambda: to_csv_bytes(audit.list_events(me.id)[audit_cols]), file_name=f"audit_trail_{stamp}.csv",
                           mime="text/csv", width="stretch", icon=":material/history:", on_click=repo.log_export, args=(me.id, "audit_csv"))
        st.download_button(f"Scored activity · {PERIOD_TEXT[period]}",
                           data=to_csv_bytes(activity.assign(created_at=activity["created_at"].astype(str))[
                               ["created_at", "source", "risk_score", "risk_category", "flagged"]]),
                           file_name=f"workspace_activity_{period.lower()}.csv", mime="text/csv", width="stretch", icon=":material/insights:",
                           disabled=activity.empty, on_click=repo.log_export, args=(me.id, f"dashboard_activity ({len(activity)} rows)"))


def _workflow_strip(me_id: int, activity, period: str) -> None:
    p = palette()
    counts = repo.alert_counts(me_id)
    case_counts = cs.case_counts(me_id)
    flagged = int(activity["flagged"].sum()) if len(activity) else 0
    high = int(activity["risk_category"].isin(["HIGH", "CRITICAL"]).sum()) if len(activity) else 0
    share = f"{flagged / len(activity):.1%} of analyzed" if len(activity) else "None analyzed yet"
    active = sum(case_counts[s] for s in ACTIVE)
    tiles = [
        ("analyzed", "Transactions analyzed", f"{len(activity):,}", f"Single + batch · {PERIOD_TEXT[period]}", None, "Analyze",
         lambda: go("analyze")),
        ("suspicious", "Suspicious (flagged)", f"{flagged:,}", share, p["accent"], "Review",
         lambda: open_alerts(statuses=None, flagged_only=True)),
        ("high", "High-risk", f"{high:,}", "Risk score 60 or above", p["risk"]["CRITICAL"], "View",
         lambda: open_alerts(statuses=None, priorities=["HIGH", "CRITICAL"])),
        ("pending", "Awaiting review", f"{counts['Pending']:,}", f"{counts.get('Pending CRITICAL', 0):,} critical · all time", p["risk"]["MEDIUM"],
         "Triage", lambda: open_alerts(statuses=["Pending"])),
        ("cases", "Under investigation", f"{active:,}", f"{case_counts['Assigned to me']:,} assigned to you", None, "Cases",
         lambda: open_cases(cs_statuses=ACTIVE)),
        ("resolved", "Cases resolved", f"{case_counts['Resolved']:,}", "Closed with a verdict per transaction", p["risk"]["LOW"], "Resolved",
         lambda: open_cases(cs_statuses=["Resolved"])),
    ]
    for column, (key, label, value, note_text, color, action, target) in zip(kpi_strip("ov", len(tiles)), tiles):
        with column:
            if kpi_tile(f"ov-{key}", label, value, note_text, action=action, color=color):
                target()


def _get_started() -> None:
    with card("ov-start"):
        card_title("Get started in one click", "No data needed — demo mode uses real, clearly labelled held-out rows from the public dataset")
        empty_state("rocket_launch", "Nothing has been scored in this period",
                    "Score a demo transaction to see a risk score with its explanation, or score the demo batch to fill the alert queue.")
        a, b, _ = st.columns([1, 1, 1.4])
        if a.button("Try a demo transaction", type="primary", width="stretch", icon=":material/play_circle:", key="ov-demo-tx"):
            go("analyze")
        if b.button("Score the demo batch", width="stretch", icon=":material/upload_file:", key="ov-demo-batch"):
            go("batch", bt_demo=True)


def _charts(activity, period: str) -> None:
    left, right = st.columns([2, 1], gap="large")
    flagged = int(activity["flagged"].sum())
    with left, card("ov-trend"):
        card_title("Scoring activity", f"Transactions scored per day by risk band · {len(activity):,} in the {PERIOD_TEXT[period]}")
        charts.show(charts.activity_over_time(activity, height=250), key="ov_trend")
    with right, card("ov-mix"):
        card_title("Risk mix", f"{flagged:,} suspicious · {len(activity) - flagged:,} below the threshold")
        charts.show(charts.risk_distribution(activity["risk_category"].value_counts().to_dict(), height=226), key="ov_mix")


def _alerts(me_id: int) -> None:
    with card("ov-alerts"):
        frame = repo.list_analyses(me_id, statuses=["Pending"], sort="Highest risk first", limit=8)
        if _head_with_link("Suspicious transactions to review", "Pending alerts, highest risk first · select a row to open it",
                           "Alert queue", "ov-all-alerts"):
            open_alerts(statuses=["Pending"])
        if frame.empty:
            empty_state("task_alt", "Queue is clear", "No alerts are waiting for review. Flagged and HIGH/CRITICAL transactions you score appear here.")
            return
        view = frame.assign(Risk=frame["risk_category"].str.title(), Scored=frame["created_at"].map(lambda v: local_time(v, "%d %b, %H:%M")))
        view = view.rename(columns={"id": "Transaction ID", "risk_score": "Risk score", "amount": "Amount", "review_status": "Status"})
        view = view[["Transaction ID", "Risk", "Risk score", "Amount", "Status", "Scored"]]
        event = st.dataframe(tone_table(view, risk=("Risk",), status=("Status",)), hide_index=True, on_select="rerun",
                             selection_mode="single-row", key="ov_alert_table", height=table_height(len(view), 330),
                             column_config={"Risk score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.1f"),
                                            "Amount": st.column_config.NumberColumn(format="%.2f"),
                                            "Transaction ID": st.column_config.TextColumn(width=124)})
        if event.selection.rows:
            target = view.iloc[event.selection.rows[0]]["Transaction ID"]
            st.session_state.pop("ov_alert_table", None)  # do not reopen it when returning here
            open_alerts(statuses=["Pending"], focus=target)


def _model_snapshot(model) -> None:
    ev = evaluation_from_metrics(model.test_metrics)
    meta = model.metadata
    rows, fraud = int(meta.get("dataset_rows", 0)), int(meta.get("dataset_fraud_count", 0))
    with card("ov-model"):
        card_title("Model performance", "Held-out test evaluation · fixed reference, not live activity")
        items = [("Fraud detection rate (recall)", pct(ev.recall, 1), f"{ev.tp} of {ev.actual_fraud} fraud caught"),
                 ("Precision", pct(ev.precision, 1), f"{ev.tp} of {ev.alerts} flags were fraud"),
                 ("PR-AUC", pct(ev.pr_auc, 1), "Ranking quality on rare fraud")]
        if rows:
            items.append(("Fraud in the dataset", f"{fraud / rows:.2%}", f"{fraud:,} of {rows:,} transactions"))
        html('<div class="airm-kv" style="grid-template-columns:1fr">' + "".join(
            f'<div><span>{escape(label)}</span><b>{escape(value)} <span style="display:inline;color:var(--text-3);font-weight:400;'
            f'font-size:12.5px">· {escape(detail)}</span></b></div>' for label, value, detail in items) + "</div>")
        st.caption(f"{model.model_name} · model {model.fingerprint} · threshold {model.threshold:.4f}. Accuracy is not shown: with fraud this "
                   "rare it would be misleadingly high.")
        if st.button("Model insights", type="tertiary", icon=":material/arrow_forward:", key="ov-insights"):
            go("insights")


def render() -> None:
    model, me = bundle(), user()
    period = st.session_state.get("ov_period") or "30D"
    if period not in PERIODS:  # sessions from an earlier version stored other labels
        period = st.session_state["ov_period"] = "30D"
    days = PERIODS[period]
    activity = repo.activity_frame(me.id, utc_offset(days=-days) if days else None)

    _header(me, model, activity, period)
    workflow()
    _workflow_strip(me.id, activity, period)
    if activity.empty:
        _get_started()
    else:
        _charts(activity, period)
    left, right = st.columns([2, 1], gap="large")
    with left:
        _alerts(me.id)
    with right:
        _model_snapshot(model)
    note("Live figures cover transactions scored in this application — single analyses, batch rows, and labelled demo rows. "
         "No customer, merchant, device, or location data exists in the source schema, and none is shown or invented.", "Data scope.")
