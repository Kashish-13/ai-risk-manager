"""Risk Analytics: held-out model outcomes for business and technical readers, plus workspace review analytics."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from services import repository as repo
from services.analytics import evaluation_from_metrics
from services.settings import FEEDBACK_VERDICTS, REVIEW_STATUSES
from ui import charts
from ui.components import Metric, card, card_title, empty_state, html, metric_strip, note, page_header, pct, section
from ui.state import bundle, user


def render() -> None:
    model, me = bundle(), user()
    ev = evaluation_from_metrics(model.test_metrics)
    page_header("Risk Analytics", "How well the model separates fraud from legitimate activity, and how your review work is progressing.")

    section("Detection performance", f"Held-out test set · {ev.total:,} transactions · {ev.actual_fraud} fraud", model_scope=True)
    metric_strip([
        Metric("Fraud capture rate", pct(ev.capture_rate), f"{ev.tp} of {ev.actual_fraud} fraud cases"),
        Metric("Precision", pct(ev.precision), f"{ev.tp} of {ev.alerts} alerts correct"),
        Metric("Recall", pct(ev.recall), "Share of fraud detected"),
        Metric("F1 score", pct(ev.f1), "Precision–recall balance"),
        Metric("PR-AUC", pct(ev.pr_auc), "Rare-class ranking"),
        Metric("ROC-AUC", pct(ev.roc_auc), "Overall ranking"),
    ])
    metric_strip([
        Metric("True positives", f"{ev.tp:,}", "Fraud correctly flagged"),
        Metric("False positives", f"{ev.fp:,}", "Legitimate transactions flagged"),
        Metric("True negatives", f"{ev.tn:,}", "Legitimate correctly cleared"),
        Metric("False negatives", f"{ev.fn:,}", "Fraud missed by the model"),
    ])
    left, right = st.columns([1.1, 1], gap="medium")
    with left, card("an-cm"):
        card_title("Confusion matrix", f"Decision threshold {model.threshold:.4f} · shading uses a log scale so small counts stay visible")
        charts.show(charts.confusion_matrix(ev.tn, ev.fp, ev.fn, ev.tp), key="an_cm")
    with right, card("an-business"):
        card_title("What this means operationally", "Plain-language reading of the same held-out results")
        one_in = round(1 / ev.false_positive_rate) if ev.false_positive_rate else None
        html(
            '<div class="airm-kv" style="grid-template-columns:1fr">'
            f'<div><span>Alerts raised</span><b>{ev.alerts:,} alerts, of which {ev.tp:,} were real fraud ({pct(ev.precision)})</b></div>'
            f'<div><span>Customer friction</span><b>{ev.fp:,} legitimate transactions flagged'
            f'{f" — about 1 in {one_in:,} legitimate transactions" if one_in else ""}</b></div>'
            f'<div><span>Fraud exposure</span><b>{ev.fn:,} of {ev.actual_fraud:,} fraud cases not flagged ({pct(1 - ev.capture_rate)})</b></div>'
            f'<div><span>Class balance</span><b>{ev.actual_fraud:,} fraud in {ev.total:,} transactions ({ev.actual_fraud / ev.total:.3%})</b></div>'
            '</div>'
        )
        note(f"With fraud this rare, accuracy is misleading — predicting \"legitimate\" for everything would be "
             f"{ev.actual_legitimate / ev.total:.2%} accurate and catch no fraud. Precision, recall, and PR-AUC describe the "
             "trade-off that matters.", "Why not accuracy?")
    with card("an-outcomes"):
        card_title("Outcomes by actual class", "Each bar is 100% of that class in the held-out test set")
        charts.show(charts.test_outcomes(ev.tp, ev.fn, ev.tn, ev.fp, height=170), key="an_outcomes")

    section("Workspace review analytics", "Your analyses in this application")
    activity = repo.activity_frame(me.id)
    analyses = repo.list_analyses(me.id)
    feedback = repo.feedback_crosstab(me.id)
    if activity.empty:
        with card("an-empty"):
            empty_state("monitoring", "No workspace activity yet",
                        "Risk distribution, review progress, and analyst feedback appear once you analyze transactions.")
        return
    status_counts = analyses["review_status"].value_counts() if not analyses.empty else pd.Series(dtype=int)
    metric_strip([Metric("Transactions scored", f"{len(activity):,}", "Single + batch")] +
                 [Metric(status, f"{int(status_counts.get(status, 0)):,}", "Review status") for status in REVIEW_STATUSES])
    left, right = st.columns([1, 1.1], gap="medium")
    with left, card("an-dist"):
        card_title("Risk category distribution", f"{len(activity):,} scored transactions")
        charts.show(charts.risk_distribution(activity["risk_category"].value_counts().to_dict(), height=250), key="an_dist")
    with right, card("an-feedback"):
        card_title("Analyst feedback", "Verdicts recorded in the Investigation Center, split by the model's original decision")
        if feedback.empty:
            empty_state("rate_review", "No verdicts recorded yet", "Open a case in the Investigation Center and record a verdict.")
        else:
            charts.show(charts.verdict_bars(feedback), key="an_verdicts")
            flagged = feedback[feedback["flagged"]]
            confirmed = int((flagged["verdict"] == "Confirmed fraud").sum())
            decided = int(flagged["verdict"].isin(FEEDBACK_VERDICTS[:2]).sum())
            if decided:
                st.caption(f"Of {decided} flagged analyses with a conclusive verdict, analysts confirmed {confirmed} as fraud "
                           f"({confirmed / decided:.0%}). Small samples are not a reliable precision estimate.")
    note("Analyst verdicts are recorded separately from model predictions, are not verified ground truth, and are not used to "
         "retrain the model.", "Feedback governance.")
