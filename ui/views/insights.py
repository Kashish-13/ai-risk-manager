"""Model Insights: how well the model performs, what drives it, how the threshold trades off, and its provenance.

Every number here is read from the saved evaluation artifacts (reports/metrics/, models/) or the
verified held-out score file — nothing is recomputed from training data or hard-coded.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from html import escape

import numpy as np
import pandas as pd
import streamlit as st

from services import repository as repo
from services.analytics import evaluation_from_metrics
from services.inference import MODEL_RUNTIME, runtime_mismatches
from services.reports import model_summary_frame, to_csv_bytes
from services.settings import FIGURES_DIR, HELDOUT_MANIFEST_PATH, HELDOUT_SCORES_PATH, METRICS_DIR, MODELS_DIR
from ui import charts
from ui.components import (Metric, card, card_title, empty_state, explainers, html, local_time, metric_strip, note, page_header, pct, section,
                           table_height, workflow)
from ui.routes import INSIGHT_VIEWS
from ui.state import bundle, heldout, user
from ui.theme import palette
from ui.views import simulator

ARTIFACTS = [MODELS_DIR / "final_model.joblib", MODELS_DIR / "model_metadata.json", MODELS_DIR / "threshold.json",
             MODELS_DIR / "demo_samples.json", METRICS_DIR / "test_metrics.json", METRICS_DIR / "validation_metrics.json",
             METRICS_DIR / "model_comparison.json", METRICS_DIR / "feature_importance.json", HELDOUT_SCORES_PATH, HELDOUT_MANIFEST_PATH]
DESCRIPTIONS = {
    "Amount": "Transaction amount as provided in the dataset (currency not specified).",
    "Amount_log1p": "log(1 + Amount); compresses very large amounts.",
    "Amount_sqrt": "Square root of Amount.",
    "Amount_is_zero": "1 when Amount is exactly zero, otherwise 0.",
    "Amount_squared": "Amount squared.",
}


# ---------- Performance ----------

def _performance(model, ev, scores) -> None:
    meta = model.metadata
    rows, fraud = int(meta.get("dataset_rows", 0)), int(meta.get("dataset_fraud_count", 0))
    note(f"Fraud is rare: {ev.actual_fraud} of {ev.total:,} test transactions ({ev.actual_fraud / ev.total:.2%}). A model that called "
         f"every transaction legitimate would be {ev.actual_legitimate / ev.total:.2%} accurate and catch no fraud at all — so accuracy "
         "is not used. Precision, recall, F1, and PR-AUC show the trade-off that matters.", "Why not accuracy?")
    section("Held-out test results", f"{ev.total:,} transactions the model never saw · {ev.actual_fraud} fraud · evaluated once", model_scope=True)
    explainers([
        ("Precision", pct(ev.precision), f"Of the {ev.alerts} transactions the model flagged, {ev.tp} were fraud. High precision means few false alarms."),
        ("Recall · fraud caught", pct(ev.recall), f"The model caught {ev.tp} of {ev.actual_fraud} fraud cases. High recall means little fraud slips through."),
        ("F1 score", pct(ev.f1), "One number balancing precision and recall. The decision threshold was chosen to maximise it on validation data."),
        ("ROC-AUC", pct(ev.roc_auc), "How well fraud is ranked above legitimate across all thresholds. Reads optimistic when fraud is this rare."),
        ("PR-AUC", pct(ev.pr_auc), "Ranking quality on the rare fraud class itself — the most informative score for imbalanced data."),
    ])
    left, right = st.columns([1, 1.05], gap="large")
    with left, card("mi-cm"):
        card_title("Confusion matrix", f"What happened to each test transaction at threshold {model.threshold:.4f}")
        charts.show(charts.confusion_matrix(ev.tn, ev.fp, ev.fn, ev.tp, height=300), key="mi_cm")
    with right, card("mi-practice"):
        card_title("What this means in practice", "The same held-out results in plain language")
        one_in = round(1 / ev.false_positive_rate) if ev.false_positive_rate else None
        html('<div class="airm-kv" style="grid-template-columns:1fr">'
             f'<div><span>Fraud caught</span><b>{ev.tp} of {ev.actual_fraud} fraud transactions were flagged ({pct(ev.recall)})</b></div>'
             f'<div><span>Fraud missed</span><b>{ev.fn} fraud transactions scored below the threshold ({pct(1 - ev.recall)})</b></div>'
             f'<div><span>False alarms</span><b>{ev.fp} legitimate transactions flagged'
             f'{f" — about 1 in {one_in:,} legitimate transactions" if one_in else ""}</b></div>'
             f'<div><span>Review workload</span><b>{ev.alerts} alerts for {ev.total:,} transactions, {pct(ev.precision)} of them real fraud</b></div>'
             '</div>')
    left, right = st.columns([1, 1.05], gap="large")
    with left, card("mi-balance"):
        card_title("Class imbalance", "Fraud versus legitimate transactions · log scale so fraud is visible")
        groups = []
        if rows:
            groups.append(("Full dataset", rows - fraud, fraud))
        groups.append(("Held-out test set", ev.actual_legitimate, ev.actual_fraud))
        charts.show(charts.class_balance(groups, height=210), key="mi_balance")
    with right, card("mi-dist"):
        if scores is not None:
            card_title("Scores by actual class", "Held-out fraud probabilities · dotted line = decision threshold")
            charts.show(charts.probability_by_class(scores.probabilities, scores.labels, model.threshold, height=230), key="mi_dist")
        else:
            card_title("Outcomes by actual class", "Each bar is 100% of that class in the held-out test set")
            charts.show(charts.test_outcomes(ev.tp, ev.fn, ev.tn, ev.fp, height=200), key="mi_outcomes")


# ---------- What drives predictions ----------

def _describe(name: str) -> str:
    if name in DESCRIPTIONS:
        return DESCRIPTIONS[name]
    if name.startswith("V") and name[1:].isdigit():
        return "Anonymized PCA component (no disclosed business meaning)."
    return "Model input feature."


def _drivers(model) -> None:
    note("Importance shows predictive influence, not causation. V1–V28 are anonymized PCA components released without business "
         "meaning, so no feature here can be read as a reason a customer committed fraud.", "How to read this.")
    features = pd.DataFrame(model.importance["features"]).copy()
    features["feature"] = features["feature"].str.split("__", n=1).str[-1]
    features["share"] = features["importance"] / features["importance"].sum()
    top = features.head(15)
    left, right = st.columns([1.2, 1], gap="large")
    with left, card("mi-global"):
        card_title("Most influential features overall", f"Share of importance among the {len(features)} top-ranked features in the fitted {model.model_name} model")
        charts.show(charts.importance_bars(top, height=470), key="mi_global")
    with right, card("mi-ref"):
        card_title("Feature reference", "What each feature represents")
        st.dataframe(pd.DataFrame({"Feature": top["feature"], "Share": top["share"], "Description": top["feature"].map(_describe)}),
                     hide_index=True, height=470, column_config={
                         "Feature": st.column_config.TextColumn(width=118),
                         "Share": st.column_config.NumberColumn(format="percent", width=70),
                         "Description": st.column_config.TextColumn(width="large")})
    with card("mi-local"):
        card_title("Explanations for individual transactions")
        st.markdown("Global importance says what the model relies on **in general**. Why one **specific** transaction scored high comes "
                    "from exact TreeSHAP contributions, shown with every result in **Analyze Transaction** and on every alert in "
                    "**Fraud Alerts & Investigation**.")


# ---------- Model details ----------

@st.cache_data(show_spinner=False)
def _file_info(path_str: str, mtime: float, size: int) -> str:
    digest = hashlib.sha256()
    with open(path_str, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()[:12]


def _status_row(label: str, ok: bool | None, value: str, detail: str = "") -> str:
    p = palette()
    color = p["risk"]["LOW"] if ok else p["text_3"] if ok is None else p["risk"]["CRITICAL"]
    return (f'<div class="airm-row"><span class="airm-status-dot" style="background:{color}"></span><span class="grow">{escape(label)}'
            f'{"<br><span class=sub>" + escape(detail) + "</span>" if detail else ""}</span><b style="font-weight:600">{escape(value)}</b></div>')


def _status(model, scores, problem) -> None:
    mismatches = runtime_mismatches()
    verified = scores.manifest.get("verification", {}).get("matches_saved_test_metrics") if scores else None
    rows = [
        _status_row("Model artifact loaded", True, model.model_name, "models/final_model.joblib · sklearn Pipeline with XGBClassifier"),
        _status_row("Model fingerprint", True, model.fingerprint, "SHA-256 prefix of the loaded file — identifies the exact model"),
        _status_row("Model version", None, "Not recorded", "The artifacts carry no version number or training date; the fingerprint is the identifier"),
        _status_row("Runtime libraries", not mismatches, "Match pins" if not mismatches else "Mismatch",
                    "; ".join(mismatches) if mismatches else " · ".join(f"{k} {v}" for k, v in MODEL_RUNTIME.items())),
        _status_row("Held-out re-verification", bool(verified) if scores else None,
                    "Reproduces saved metrics" if verified else "Not available",
                    f"Checked {local_time(scores.manifest.get('generated_at'))}" if scores else (problem or "")),
        _status_row("Decision threshold", True, f"{model.threshold:.4f}", model.threshold_info.get("selection_rule", "")),
    ]
    html('<div class="airm-list">' + "".join(rows) + "</div>")


def _history(model, scores) -> pd.DataFrame:
    validation = model.validation_comparison.get("validation_only", {})
    sizes = model.metadata.get("split_sizes", {})
    rows = []
    for name, m in validation.items():
        rows.append({"Evaluation": f"Model selection · {name.replace('_', ' ').title()}", "Data": f"Validation split ({sizes.get('validation', 0):,})",
                     "Threshold": m["decision_threshold"], "Precision": m["precision"], "Recall": m["recall"], "F1": m["f1"],
                     "PR-AUC": m["pr_auc"], "ROC-AUC": m["roc_auc"], "When": "Training run (date not recorded)"})
    t = model.test_metrics
    rows.append({"Evaluation": f"Final evaluation · {model.model_name}", "Data": f"Held-out test split ({sizes.get('test', 0):,})", "Threshold": t["decision_threshold"],
                 "Precision": t["precision"], "Recall": t["recall"], "F1": t["f1"], "PR-AUC": t["pr_auc"], "ROC-AUC": t["roc_auc"],
                 "When": "Training run (date not recorded)"})
    if scores:
        v = scores.manifest.get("verification", {})
        rows.append({"Evaluation": "Re-verification of the saved model", "Data": "Reproduced held-out split", "Threshold": scores.manifest["decision_threshold"],
                     "Precision": v.get("precision"), "Recall": v.get("recall"), "F1": v.get("f1"), "PR-AUC": np.nan, "ROC-AUC": np.nan,
                     "When": local_time(scores.manifest.get("generated_at"))})
    return pd.DataFrame(rows)


def _workspace(me_id: int, model) -> None:
    activity = repo.activity_frame(me_id)
    section("Predictions in this workspace", "Your scored transactions · no labels")
    if activity.empty:
        with card("mi-ws-empty"):
            empty_state("monitoring", "No workspace predictions yet", "Score transactions to see their score distribution and flag rate here.")
        return
    cm = model.test_metrics["confusion_matrix"]
    held_flag_rate = (cm[0][1] + cm[1][1]) / sum(sum(r) for r in cm)
    crosstab = repo.feedback_crosstab(me_id)
    decided = crosstab[crosstab["flagged"].astype(bool) & crosstab["verdict"].isin(["Confirmed fraud", "Legitimate transaction"])]
    confirmed = (decided["verdict"] == "Confirmed fraud").mean() if len(decided) else None
    metric_strip([
        Metric("Transactions scored", f"{len(activity):,}", "Single analyses and batch rows"),
        Metric("Workspace flag rate", pct(activity["flagged"].mean()), f"Held-out test flag rate {pct(held_flag_rate, 3)}"),
        Metric("Mean risk score", f"{activity['risk_score'].mean():.1f}", "Across all scored transactions"),
        Metric("Analyst-confirmed share of flags", "—" if confirmed is None else pct(confirmed, 1), f"{len(decided)} flagged with a fraud/legitimate verdict"),
        Metric("Last prediction", local_time(activity["created_at"].max(), "%d %b, %H:%M"), "Most recent scoring"),
    ])
    left, right = st.columns([1.3, 1], gap="large")
    with left, card("mi-ws-dist"):
        card_title("Workspace risk-score distribution", "5-point bins coloured by risk band")
        charts.show(charts.score_histogram(activity["risk_score"], model.threshold_score), key="mi_ws_dist")
    with right, card("mi-ws-monitor"):
        card_title("What is and is not monitored")
        st.markdown(
            "- **Shown:** volume, flag rate, and score distribution of predictions made here, compared with the held-out flag rate.\n"
            "- **Not shown — input drift:** V1–V28 inputs are never stored, so feature drift cannot be measured honestly.\n"
            "- **Not shown — live accuracy:** transactions scored here have no ground-truth labels. Analyst verdicts are judgements, "
            "so the confirmed share is a review signal, not precision.\n"
            "- A different flag rate can reflect what was uploaded (for example demo rows with extra fraud), not model decay.")


def _details(me_id: int, model, ev, scores, problem) -> None:
    left, right = st.columns([1, 1.2], gap="large")
    with left, card("mi-status"):
        card_title("Status", f"Checked {datetime.now(timezone.utc).astimezone().strftime('%d %b %Y, %H:%M')}")
        _status(model, scores, problem)
    with right, card("mi-roc"):
        if scores is not None:
            card_title("ROC curve", "Held-out test set · log-scale false positive rate · red dot = production threshold")
            charts.show(charts.roc_curve(scores.probabilities, scores.labels, model.threshold), key="mi_roc")
        else:
            card_title("Precision–recall curve", "Saved by the training pipeline")
            if (FIGURES_DIR / "precision_recall_curve.png").exists():
                st.image(str(FIGURES_DIR / "precision_recall_curve.png"), width="stretch")
    with card("mi-history"):
        head, action = st.columns([4, 1.3], vertical_alignment="bottom")
        with head:
            card_title("Evaluation history", "Every recorded evaluation of this model, from the saved artifacts")
        action.download_button("Performance summary (CSV)", data=to_csv_bytes(model_summary_frame(model, ev)),
                               file_name=f"model_performance_{datetime.now():%Y%m%d_%H%M}.csv", mime="text/csv", icon=":material/download:",
                               width="stretch", on_click=repo.log_export, args=(me_id, "model_performance"))
        history = _history(model, scores)
        st.dataframe(history, hide_index=True, height=table_height(len(history), 260), column_config={
            **{c: st.column_config.NumberColumn(format="percent") for c in ("Precision", "Recall", "F1", "PR-AUC", "ROC-AUC")},
            "Threshold": st.column_config.NumberColumn(format="%.4f"), "Evaluation": st.column_config.TextColumn(width="medium")})
        st.caption("Validation rows chose the model (the baseline uses threshold 0.5); the held-out test was evaluated once after selection. "
                   "Re-verification re-scores the reproduced test split with the unchanged model file and must match the saved confusion matrix.")
    _workspace(me_id, model)
    section("Artifact inventory", "Files the application reads at startup")
    with card("mi-artifacts"):
        rows = []
        for path in ARTIFACTS:
            if path.exists():
                stat = path.stat()
                rows.append({"File": path.relative_to(MODELS_DIR.parent).as_posix(), "Size": f"{stat.st_size / 1024:,.1f} KB",
                             "Modified": datetime.fromtimestamp(stat.st_mtime).strftime("%d %b %Y, %H:%M"),
                             "SHA-256": _file_info(str(path), stat.st_mtime, stat.st_size)})
            else:
                rows.append({"File": path.relative_to(MODELS_DIR.parent).as_posix(), "Size": "missing", "Modified": "—", "SHA-256": "—"})
        st.dataframe(pd.DataFrame(rows), hide_index=True, height=table_height(len(rows), 420))
        meta = model.metadata
        sizes, frauds = meta.get("split_sizes", {}), meta.get("split_fraud_counts", {})
        st.caption(f"Dataset {meta.get('dataset', '—')} · {meta.get('dataset_rows', 0):,} rows · split train/validation/test "
                   + " / ".join(f"{sizes.get(k, 0):,} ({frauds.get(k, 0)} fraud)" for k in ('train', 'validation', 'test'))
                   + f" · {meta.get('selection_note', '')}")


def render() -> None:
    me, model = user(), bundle()
    ev = evaluation_from_metrics(model.test_metrics)
    scores, problem = heldout()
    page_header("Model Insights", f"How the {model.model_name} fraud model performs and what drives it — read from the saved evaluation artifacts.")
    workflow(active=(1, 2))
    if st.session_state.get("mi_view") not in INSIGHT_VIEWS:
        st.session_state["mi_view"] = INSIGHT_VIEWS[0]
    view = st.segmented_control("View", INSIGHT_VIEWS, key="mi_view", label_visibility="collapsed", required=True) or INSIGHT_VIEWS[0]
    if view == "Performance":
        _performance(model, ev, scores)
    elif view == "What drives predictions":
        _drivers(model)
    elif view == "Threshold trade-off":
        simulator.body()
    else:
        _details(me.id, model, ev, scores, problem)
    note("Evaluation figures come from the training run's held-out test set and are the source of truth for model quality. Workspace "
         "figures describe predictions made in this application and are not accuracy measurements. The model is never retrained here.",
         "Scope.")
