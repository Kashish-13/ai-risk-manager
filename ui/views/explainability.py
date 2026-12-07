"""Explainability: global importance from the fitted model and per-transaction TreeSHAP explanations."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from services import repository as repo
from services.inference import explain_row, score_frame
from ui import charts
from ui.components import card, card_title, empty_state, html, local_time, page_header, probability, section
from ui.state import bundle, user

DESCRIPTIONS = {
    "Amount": "Transaction amount as provided in the dataset (currency not specified).",
    "Amount_log1p": "log(1 + Amount); compresses very large amounts.",
    "Amount_sqrt": "Square root of Amount.",
    "Amount_is_zero": "1 when Amount is exactly zero, otherwise 0.",
    "Amount_squared": "Amount squared.",
}


def _describe(name: str) -> str:
    if name in DESCRIPTIONS:
        return DESCRIPTIONS[name]
    if name.startswith("V") and name[1:].isdigit():
        return "Anonymized PCA component."
    return "Model input feature."


def render() -> None:
    model, me = bundle(), user()
    page_header("Explainability", "Understand which signals drive the model, overall and for an individual transaction.")
    html('<div class="airm-note"><b>Feature importance represents predictive influence, not causation.</b> No feature here is proven '
         'to cause fraud, and V1–V28 have no disclosed business meaning.</div>')

    section("Global feature importance", f"Fitted {model.model_name} model · all predictions", model_scope=True)
    features = pd.DataFrame(model.importance["features"]).copy()
    features["feature"] = features["feature"].str.split("__", n=1).str[-1]
    features["share"] = features["importance"] / features["importance"].sum()
    top = features.head(15)
    left, right = st.columns([1.2, 1], gap="medium")
    with left, card("ex-global"):
        card_title("Top 15 features", f"Share of importance among the {len(features)} highest-ranked features saved in the artifact")
        charts.show(charts.importance_bars(top, height=470), key="ex_global")
    with right, card("ex-table"):
        card_title("Feature reference", "What each top feature represents")
        st.dataframe(pd.DataFrame({"Feature": top["feature"], "Share": top["share"], "Description": top["feature"].map(_describe)}),
                     hide_index=True, height=470, column_config={
                         "Feature": st.column_config.TextColumn(width=120),
                         "Share": st.column_config.NumberColumn(format="percent", width=72),
                         "Description": st.column_config.TextColumn(width="large")})
    with card("ex-howto"):
        card_title("How to interpret global importance")
        a, b, c = st.columns(3)
        a.markdown("**What it measures**  \nHow much the fitted model relies on each feature across all of its predictions (XGBoost's learned importance).")
        b.markdown("**What it does not measure**  \nDirection of effect, or why one specific transaction scored high. Use the individual explanation below for that.")
        c.markdown("**How to use it**  \nAs a model-governance check alongside performance metrics and human review — not as a reason code.")

    section("Individual transaction explanation", "TreeSHAP · one prediction at a time")
    sources = ["Held-out high-risk sample", "Held-out low-risk sample"]
    saved = repo.list_analyses(me.id, sources=["single"], limit=50)
    saved = saved[saved["top_factors"].notna()] if not saved.empty else saved
    if not saved.empty:
        sources.insert(0, "One of my saved analyses")
    choice = st.segmented_control("Explain", sources, default=sources[0], key="ex_source", label_visibility="collapsed")
    choice = choice or sources[0]
    if choice == "One of my saved analyses":
        pick = st.selectbox("Analysis", saved["id"], format_func=lambda i: (
            f"{i} · {saved.set_index('id').loc[i, 'risk_category']} · score {saved.set_index('id').loc[i, 'risk_score']:.1f} · "
            f"{local_time(saved.set_index('id').loc[i, 'created_at'])}"))
        record = repo.get_analysis(me.id, pick)
        factors, prob, subtitle = [tuple(f) for f in record["top_factors"]], record["probability"], f"{pick} · contributions saved at analysis time"
    else:
        key = "high_risk" if "high" in choice else "low_risk"
        row = pd.DataFrame([model.demos[key]["features"]])[model.raw_columns]
        explanation = explain_row(model, row)
        if explanation is None:
            with card("ex-na"):
                empty_state("info", "Local explanations unavailable", "The saved model is not an XGBoost model, so TreeSHAP is not available.")
            return
        factors, prob = explanation.factors, float(score_frame(model, row)["probability"].iloc[0])
        label = "fraud" if model.demos[key].get("actual_label") == 1 else "legitimate"
        subtitle = f"Real held-out test row (actual label: {label}), computed live"
    with card("ex-local"):
        card_title(f"Contributions to this prediction · fraud probability {probability(prob)}", subtitle)
        charts.show(charts.contribution_bars(factors, height=330), key="ex_local")
        st.caption("Bars show how far each feature moved this prediction's log-odds away from the model's average output. "
                   "Positive values pushed toward fraud; negative values toward legitimate. Values are exact TreeSHAP contributions "
                   "from XGBoost (pred_contribs); Amount combines its derived transforms. Influence on the score is not causation.")
