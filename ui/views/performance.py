"""Model Health: model identity and loading status, saved evaluation, evaluation history, and workspace prediction monitoring."""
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
from services.settings import FIGURES_DIR, HELDOUT_MANIFEST_PATH, HELDOUT_SCORES_PATH, METRICS_DIR, MODELS_DIR
from ui import charts
from ui.components import Metric, card, card_title, html, local_time, metric_strip, note, page_header, pct, section, table_height
from ui.state import bundle, heldout, user
from ui.theme import palette

ARTIFACTS = [MODELS_DIR / "final_model.joblib", MODELS_DIR / "model_metadata.json", MODELS_DIR / "threshold.json",
             MODELS_DIR / "demo_samples.json", METRICS_DIR / "test_metrics.json", METRICS_DIR / "validation_metrics.json",
             METRICS_DIR / "model_comparison.json", METRICS_DIR / "feature_importance.json", HELDOUT_SCORES_PATH, HELDOUT_MANIFEST_PATH]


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
        with card("mh-empty"):
            html('<div class="airm-empty"><div class="airm-empty-icon">monitoring</div><h4>No workspace predictions yet</h4>'
                 '<p>Score transactions to see their score distribution and flag rate here.</p></div>')
        return
    held_flag_rate = (model.test_metrics["confusion_matrix"][0][1] + model.test_metrics["confusion_matrix"][1][1]) / sum(
        sum(r) for r in model.test_metrics["confusion_matrix"])
    crosstab = repo.feedback_crosstab(me_id)
    flagged_with_verdict = crosstab[crosstab["flagged"].astype(bool) & crosstab["verdict"].isin(["Confirmed fraud", "Legitimate transaction"])]
    analyst_precision = (flagged_with_verdict["verdict"] == "Confirmed fraud").mean() if len(flagged_with_verdict) else None
    last = activity["created_at"].max()
    metric_strip([
        Metric("Transactions scored", f"{len(activity):,}", "Single analyses and batch rows"),
        Metric("Workspace flag rate", pct(activity["flagged"].mean()), f"Held-out test flag rate {pct(held_flag_rate, 3)}"),
        Metric("Mean risk score", f"{activity['risk_score'].mean():.1f}", "Across all scored transactions"),
        Metric("Analyst-confirmed share of flags", "—" if analyst_precision is None else pct(analyst_precision, 1),
               f"{len(flagged_with_verdict)} flagged with fraud/legitimate verdict"),
        Metric("Last prediction", local_time(last, "%d %b, %H:%M"), "Most recent scoring"),
    ])
    left, right = st.columns([1.3, 1], gap="medium")
    with left, card("mh-dist"):
        card_title("Workspace risk-score distribution", "5-point bins coloured by risk band")
        charts.show(charts.score_histogram(activity["risk_score"], model.threshold_score), key="mh_dist")
    with right, card("mh-monitor"):
        card_title("What is and is not monitored")
        st.markdown(
            "- **Shown:** volume, flag rate, and score distribution of predictions made here, compared with the held-out flag rate.\n"
            "- **Not shown — input drift:** V1–V28 inputs are never stored, so feature drift cannot be measured honestly.\n"
            "- **Not shown — live accuracy:** transactions scored here have no ground-truth labels. Analyst verdicts are judgements, "
            "so the confirmed share above is a review signal, not precision.\n"
            "- A different flag rate can reflect what you chose to upload (for example samples of known fraud), not model decay.")


def render() -> None:
    me, model = user(), bundle()
    ev = evaluation_from_metrics(model.test_metrics)
    scores, problem = heldout()
    page_header("Model Health", "Model identity, loading status, saved evaluation results, and how predictions in this workspace look.")

    left, right = st.columns([1, 1.25], gap="medium")
    with left, card("mh-status"):
        card_title("Status", f"Checked {datetime.now(timezone.utc).astimezone().strftime('%d %b %Y, %H:%M')}")
        _status(model, scores, problem)
    with right, card("mh-cm"):
        card_title("Confusion matrix (saved evaluation)", f"Held-out test set at threshold {model.threshold:.4f} · log-scale shading")
        charts.show(charts.confusion_matrix(ev.tn, ev.fp, ev.fn, ev.tp, height=300), key="mh_cm")

    section("Saved evaluation", f"Held-out test set · {ev.total:,} transactions · {ev.actual_fraud} fraud · evaluated once", model_scope=True)
    metric_strip([Metric("Precision", pct(ev.precision), f"{ev.tp} of {ev.alerts} alerts were fraud"),
                  Metric("Recall", pct(ev.recall), f"{ev.tp} of {ev.actual_fraud} fraud caught"),
                  Metric("F1 score", pct(ev.f1), "Precision–recall balance"),
                  Metric("ROC-AUC", pct(ev.roc_auc), "Overall ranking"), Metric("PR-AUC", pct(ev.pr_auc), "Ranking on rare fraud")])
    if scores:
        a, b = st.columns(2, gap="medium")
        with a, card("mh-roc"):
            card_title("ROC curve", "Held-out test set · log-scale false positive rate · red dot = production threshold")
            charts.show(charts.roc_curve(scores.probabilities, scores.labels, model.threshold), key="mh_roc")
        with b, card("mh-prob"):
            card_title("Prediction distribution by actual class", "Held-out risk scores · dotted line = decision threshold")
            charts.show(charts.probability_by_class(scores.probabilities, scores.labels, model.threshold), key="mh_prob")
    else:
        a, b = st.columns(2, gap="medium")
        for column, name, title in ((a, "precision_recall_curve.png", "Precision–recall curve"), (b, "roc_curve.png", "ROC curve")):
            with column, card(f"mh-{name[:3]}"):
                card_title(title, "Saved by the training pipeline")
                if (FIGURES_DIR / name).exists():
                    st.image(str(FIGURES_DIR / name), width="stretch")

    section("Evaluation history", "Every recorded evaluation of this model, from the saved artifacts")
    with card("mh-history"):
        history = _history(model, scores)
        st.dataframe(history, hide_index=True, height=table_height(len(history), 260), column_config={
            **{c: st.column_config.NumberColumn(format="percent") for c in ("Precision", "Recall", "F1", "PR-AUC", "ROC-AUC")},
            "Threshold": st.column_config.NumberColumn(format="%.4f"), "Evaluation": st.column_config.TextColumn(width="medium")})
        st.caption("Validation rows chose the model (the baseline uses threshold 0.5); the held-out test was evaluated once after selection. "
                   "Re-verification re-scores the reproduced test split with the unchanged model file and must match the saved confusion matrix.")

    _workspace(me.id, model)

    section("Artifact inventory", "Files the application reads at startup")
    with card("mh-artifacts"):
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
    note("Saved evaluation metrics come from the training run's held-out test set and are the source of truth for model quality. "
         "Workspace figures describe predictions made in this application and are not accuracy measurements.", "Scope.")
