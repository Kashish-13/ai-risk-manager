"""Command Center: workspace activity, alerts, cases, and recent actions — with model evaluation and
historical dataset statistics shown in their own, clearly labeled sections."""
from __future__ import annotations

from html import escape

import streamlit as st

from services import audit
from services import cases as cs
from services import repository as repo
from services.analytics import evaluation_from_metrics
from services.db import utc_offset
from ui import charts
from ui.components import (Metric, card, card_title, empty_state, kpi_tile, local_time, metric_strip, page_header, pct, section,
                           status_badge, table_height, timeline)
from ui.nav import go, open_alerts, open_case
from ui.state import bundle, user
from ui.theme import palette

PERIODS = {"7 days": 7, "30 days": 30, "90 days": 90, "All time": None}


def _kpis(me_id: int, activity, period: str, model) -> None:
    p = palette()
    counts = repo.alert_counts(me_id)
    case_counts = cs.case_counts(me_id)
    open_cases = case_counts["Open"] + case_counts["Investigating"] + case_counts["Escalated"]
    flagged = int(activity["flagged"].sum())
    high_crit = int(activity["risk_category"].isin(["HIGH", "CRITICAL"]).sum())
    tiles = [
        ("analyzed", "Transactions analyzed", f"{len(activity):,}", f"Single + batch · {period.lower()}", None, "View history",
         lambda: go("transactions")),
        ("flagged", "Flagged by model", f"{flagged:,}", f"Probability ≥ {model.threshold:.4f} · {period.lower()}", p["risk"]["CRITICAL"],
         "View flagged alerts", lambda: open_alerts(statuses=None, flagged_only=True)),
        ("highcrit", "High or critical risk", f"{high_crit:,}",
         f"{high_crit / len(activity):.1%} of analyzed" if len(activity) else "Risk score ≥ 60", p["risk"]["HIGH"],
         "View alerts", lambda: open_alerts(statuses=None, priorities=["HIGH", "CRITICAL"])),
        ("pending", "Pending alerts", f"{counts['Pending']:,}", f"{counts.get('Pending CRITICAL', 0):,} critical · all time", p["risk"]["MEDIUM"],
         "Triage queue", lambda: open_alerts(statuses=["Pending"])),
        ("cases", "Open cases", f"{open_cases:,}", f"{case_counts['Assigned to me']:,} assigned to you", p["accent"],
         "Open workspace", lambda: go("investigation", cs_statuses=["Open", "Investigating", "Escalated"], cs_focus=None)),
    ]
    for column, (key, label, value, note_text, color, action, target) in zip(st.columns(len(tiles)), tiles):
        with column:
            if kpi_tile(f"cc-{key}", label, value, note_text, action=action, color=color):
                target()


def _priority_alerts(me_id: int) -> None:
    with card("cc-alerts"):
        card_title("Priority alerts", "Pending, highest risk first · select one to open it")
        alerts = repo.list_analyses(me_id, statuses=["Pending"], sort="Highest risk first", limit=6)
        if alerts.empty:
            empty_state("task_alt", "Queue is clear", "No alerts are waiting for review.")
            return
        view = alerts.assign(Priority=alerts["risk_category"].str.title(), Amount=alerts["amount"])
        view = view.rename(columns={"id": "Alert ID", "risk_score": "Score"})[["Alert ID", "Priority", "Score", "Amount"]]
        event = st.dataframe(view, hide_index=True, on_select="rerun", selection_mode="single-row", key="cc_alert_table",
                             height=table_height(len(view), 300),
                             column_config={"Score": st.column_config.NumberColumn(format="%.1f", width=60),
                                            "Priority": st.column_config.TextColumn(width=72),
                                            "Amount": st.column_config.NumberColumn(format="%.2f", width=80),
                                            "Alert ID": st.column_config.TextColumn(width=110)})
        if event.selection.rows:
            target = view.iloc[event.selection.rows[0]]["Alert ID"]
            st.session_state.pop("cc_alert_table", None)  # do not reopen it when returning here
            open_alerts(statuses=["Pending"], focus=target)
        if st.button("All pending alerts", type="tertiary", icon=":material/arrow_forward:", key="cc-all-alerts"):
            open_alerts(statuses=["Pending"])


def _cases(me_id: int) -> None:
    with card("cc-cases"):
        card_title("Active investigations", "Open, investigating, and escalated cases you own or are assigned")
        frame = cs.list_cases(me_id, statuses=["Open", "Investigating", "Escalated"]).head(5)
        if frame.empty:
            empty_state("folder_managed", "No active cases", "Create a case from an alert to start an investigation.")
            return
        rows = "".join(
            f'<div class="airm-row"><span class="id">{escape(r.id)}</span><span class="grow">{escape(r.title)}</span>'
            f'{status_badge(r.priority)}{status_badge(r.status)}</div>' for r in frame.itertuples())
        st.markdown(f'<div class="airm-list">{rows}</div>', unsafe_allow_html=True)
        pick = st.selectbox("Open case", frame["id"].tolist(), index=None, placeholder="Open a case…", label_visibility="collapsed", key="cc_case_pick")
        if pick:
            st.session_state.pop("cc_case_pick", None)
            open_case(pick)


def _activity(me_id: int) -> None:
    with card("cc-activity"):
        card_title("Recent analyst activity", "Latest actions in your workspace and cases")
        events = audit.recent_activity(me_id, limit=7)
        if events.empty:
            empty_state("history", "No activity yet", "Analyses, reviews, and case updates appear here.")
            return
        timeline([(f"{e.action}{' · ' + e.record_id if e.record_id else ''}", local_time(e.created_at, "%d %b, %H:%M"), e.user_name or "")
                  for e in events.itertuples()])
        if st.button("Full audit trail", type="tertiary", icon=":material/arrow_forward:", key="cc-audit"):
            go("audit")


def render() -> None:
    model, me = bundle(), user()
    evaluation = evaluation_from_metrics(model.test_metrics)
    head, period_col = st.columns([3, 1.4], vertical_alignment="bottom")
    with head:
        page_header("Risk Intelligence Command Center", "Live view of your workspace: what was scored, what needs review, and who is working on it.")
    period = period_col.segmented_control("Period", list(PERIODS), default="30 days", key="ov_period",
                                          label_visibility="collapsed", width="stretch") or "30 days"
    days = PERIODS[period]
    activity = repo.activity_frame(me.id, utc_offset(days=-days) if days else None)

    section("Workspace activity", "Transactions scored in this application")
    _kpis(me.id, activity, period, model)
    st.space("small")
    if activity.empty:
        with card("cc-empty"):
            empty_state("insights", "No transactions scored in this period",
                        "Score a single transaction or upload a CSV batch. Charts here use only the analyses you run in this application.")
            _, a, b, _ = st.columns([1.2, 1, 1, 1.2])
            if a.button("Analyze a transaction", type="primary", width="stretch", icon=":material/query_stats:"):
                go("analyze")
            if b.button("Upload a batch", width="stretch", icon=":material/upload_file:"):
                go("batch")
    else:
        left, right = st.columns([1.55, 1], gap="medium")
        with left, card("cc-trend"):
            card_title("Analysis trend", "Scored transactions per day, by risk band")
            charts.show(charts.activity_over_time(activity, height=250), key="cc_trend")
        with right, card("cc-dist"):
            card_title("Risk distribution", f"{len(activity):,} scored transactions · {period.lower()}")
            charts.show(charts.risk_distribution(activity["risk_category"].value_counts().to_dict(), height=250), key="cc_dist")

    a, b, c = st.columns([1.05, 1.1, 1], gap="medium")
    with a:
        _priority_alerts(me.id)
    with b:
        _cases(me.id)
    with c:
        _activity(me.id)

    section("Model evaluation", f"Held-out test set · {evaluation.total:,} historical transactions · saved metrics", model_scope=True)
    metric_strip([
        Metric("Fraud detected", f"{evaluation.tp} / {evaluation.actual_fraud}", "Actual fraud cases caught"),
        Metric("Precision", pct(evaluation.precision), f"{evaluation.tp} of {evaluation.alerts} alerts were fraud"),
        Metric("Recall", pct(evaluation.recall), f"{evaluation.fn} fraud cases missed"),
        Metric("F1 score", pct(evaluation.f1), "Precision–recall balance"),
        Metric("PR-AUC", pct(evaluation.pr_auc), "Ranking quality on rare fraud"),
    ])
    left, right = st.columns([1.25, 1], gap="medium")
    with left, card("cc-outcomes"):
        card_title("Fraud vs legitimate outcomes", "Each bar is 100% of its actual class in the held-out test set")
        charts.show(charts.test_outcomes(evaluation.tp, evaluation.fn, evaluation.tn, evaluation.fp, height=200), key="cc_outcomes")
    with right, card("cc-dataset"):
        meta = model.metadata
        rows, fraud = int(meta.get("dataset_rows", 0)), int(meta.get("dataset_fraud_count", 0))
        card_title("Historical labeled dataset", f"{meta.get('dataset', 'Source dataset')} · used for training and evaluation")
        metric_strip([Metric("Transactions", f"{rows:,}", "Labeled, anonymized"),
                      Metric("Fraud", f"{fraud:,}", f"{fraud / rows:.3%} of all" if rows else "—")])
        x, y = st.columns(2)
        if x.button("Explore patterns", icon=":material/scatter_plot:", width="stretch"):
            go("explorer")
        if y.button("Simulate thresholds", icon=":material/tune:", width="stretch"):
            go("simulator")
    st.caption("Workspace figures count only transactions scored in this application. Model evaluation and dataset figures describe the "
               "historical labeled data in reports/metrics and models/model_metadata.json; they are not live transaction volumes.")
