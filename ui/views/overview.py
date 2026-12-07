"""Risk Overview: workspace activity and held-out model evaluation, kept visibly separate."""
from __future__ import annotations

import streamlit as st

from services import repository as repo
from services.analytics import evaluation_from_metrics
from services.db import utc_offset
from ui import charts
from ui.components import (ANALYSIS_COLUMN_CONFIG, Metric, analysis_table_view, card, card_title, empty_state, local_time,
                           metric_strip, page_header, pct, section)
from ui.nav import go
from ui.state import bundle, user

PERIODS = {"7 days": 7, "30 days": 30, "90 days": 90, "All time": None}


def render() -> None:
    model, me = bundle(), user()
    evaluation = evaluation_from_metrics(model.test_metrics)
    page_header("Risk Overview", "Monitor transaction risk, fraud exposure, and model performance.")

    head, period_col = st.columns([3, 1.4], vertical_alignment="bottom")
    with head:
        section("Workspace activity", "Your analyses in this application")
    period = period_col.segmented_control("Period", list(PERIODS), default="30 days", key="ov_period",
                                          label_visibility="collapsed", width="stretch") or "30 days"
    days = PERIODS[period]
    activity = repo.activity_frame(me.id, utc_offset(days=-days) if days else None)
    pending = repo.pending_alert_count(me.id)
    escalated = len(repo.list_analyses(me.id, statuses=["Escalated"]))

    flagged = int(activity["flagged"].sum())
    high_crit = int(activity["risk_category"].isin(["HIGH", "CRITICAL"]).sum())
    metric_strip([
        Metric("Transactions analyzed", f"{len(activity):,}", f"Single + batch · {period.lower()}"),
        Metric("Flagged by model", f"{flagged:,}", f"Probability ≥ {model.threshold:.4f}"),
        Metric("High or critical risk", f"{high_crit:,}", f"{high_crit / len(activity):.1%} of analyzed" if len(activity) else "Risk score ≥ 60"),
        Metric("Awaiting review", f"{pending:,}", "Status: Pending · all time"),
        Metric("Escalated", f"{escalated:,}", "Open escalations · all time"),
    ])

    if activity.empty:
        with card("ov-empty"):
            empty_state("insights", "No analyses in this period",
                        "Score a single transaction or upload a CSV batch. Activity charts use only the timestamps of analyses you run here.")
            _, a, b, _ = st.columns([1.2, 1, 1, 1.2])
            if a.button("Analyze a transaction", type="primary", width="stretch", icon=":material/query_stats:"):
                go("analyze")
            if b.button("Upload a batch", width="stretch", icon=":material/upload_file:"):
                go("batch")
    else:
        left, right = st.columns([1.55, 1], gap="medium")
        with left, card("ov-activity"):
            card_title("Analysis activity", "Scored transactions per day, by risk category")
            charts.show(charts.activity_over_time(activity))
        with right, card("ov-dist"):
            card_title("Risk distribution", f"{len(activity):,} scored transactions")
            charts.show(charts.risk_distribution(activity["risk_category"].value_counts().to_dict(), height=260))

        left, right = st.columns([1, 1.55], gap="medium")
        with left, card("ov-hist"):
            card_title("Risk score distribution", "5-point bins, coloured by risk band")
            charts.show(charts.score_histogram(activity["risk_score"], model.threshold_score, height=300))
        with right, card("ov-recent"):
            card_title("Recent analyses", "Select a row to open it in the Investigation Center")
            recent = repo.list_analyses(me.id, limit=8)
            if recent.empty:
                empty_state("receipt_long", "No individual analyses yet", "Batch rows appear here when they are added to the review queue.")
            else:
                view = analysis_table_view(recent)[["Analysis ID", "Created", "Amount", "Risk score", "Risk", "Status"]]
                view["Created"] = recent["created_at"].map(lambda v: local_time(v, "%d %b, %H:%M"))
                event = st.dataframe(view, hide_index=True, column_config=ANALYSIS_COLUMN_CONFIG, on_select="rerun",
                                     selection_mode="single-row", key="ov_recent_table", height="auto")
                rows = event.selection.rows
                if rows:
                    selected = view.iloc[rows[0]]["Analysis ID"]
                    if st.button(f"View details for {selected}", icon=":material/open_in_new:", type="primary"):
                        go("investigation", inv_selected=selected, inv_search="", inv_statuses=[], inv_categories=[])

    section("Model evaluation", f"Held-out test set · {evaluation.total:,} historical transactions", model_scope=True)
    metric_strip([
        Metric("Fraud detected", f"{evaluation.tp} / {evaluation.actual_fraud}", "Actual fraud cases caught"),
        Metric("Fraud capture rate", pct(evaluation.capture_rate), "Equals recall"),
        Metric("Precision", pct(evaluation.precision), f"{evaluation.tp} of {evaluation.alerts} alerts were fraud"),
        Metric("Recall", pct(evaluation.recall), f"{evaluation.fn} fraud cases missed"),
        Metric("PR-AUC", pct(evaluation.pr_auc), "Ranking quality on rare fraud"),
    ])
    left, right = st.columns([1, 1.25], gap="medium")
    with left, card("ov-model"):
        card_title("Model performance", f"{model.model_name} · threshold {model.threshold:.4f}")
        charts.show(charts.metric_bars([("Precision", evaluation.precision), ("Recall", evaluation.recall), ("F1", evaluation.f1),
                                        ("PR-AUC", evaluation.pr_auc), ("ROC-AUC", evaluation.roc_auc)], height=240))
    with right, card("ov-outcomes"):
        card_title("Fraud vs legitimate outcomes", "Each bar is 100% of its actual class in the held-out test set")
        charts.show(charts.test_outcomes(evaluation.tp, evaluation.fn, evaluation.tn, evaluation.fp, height=240))
    st.caption(f"Model evaluation figures come from reports/metrics/test_metrics.json, computed once on a held-out test split of "
               f"{model.metadata.get('dataset', 'the source dataset')}. They describe historical data, not activity in this workspace.")
