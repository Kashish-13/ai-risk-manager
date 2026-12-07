"""Single-transaction analysis workspace."""
from __future__ import annotations

import math
from html import escape

import pandas as pd
import streamlit as st

from services import repository as repo
from services.inference import explain_row, guidance, score_frame
from ui import charts
from ui.components import card, card_title, empty_state, html, note, page_header, probability, risk_badge
from ui.nav import go
from ui.state import bundle, user
from ui.theme import palette

GROUPS = [("Components V1–V7", range(1, 8)), ("Components V8–V14", range(8, 15)),
          ("Components V15–V21", range(15, 22)), ("Components V22–V28", range(22, 29))]
DEFAULT_AMOUNT = 100.0


def _set_inputs(values: dict[str, float], label: str | None) -> None:
    for name, value in values.items():
        st.session_state[f"tx_{name}"] = float(value)
    st.session_state["tx_loaded"] = label
    st.session_state.pop("tx_result", None)


def _reset(columns: list[str]) -> None:
    _set_inputs({name: DEFAULT_AMOUNT if name == "Amount" else 0.0 for name in columns}, None)


def _input_panel(model) -> bool:
    columns = model.raw_columns
    for name in columns:
        st.session_state.setdefault(f"tx_{name}", DEFAULT_AMOUNT if name == "Amount" else 0.0)
    with card("az-inputs"):
        card_title("Transaction inputs", "Amount and the 28 anonymized components defined by the training schema")
        demo_low, demo_high, reset = st.columns(3)
        demo_low.button("Load low-risk sample", width="stretch", on_click=_set_inputs,
                        args=(model.demos["low_risk"]["features"], "Held-out test row · actual label: legitimate"))
        demo_high.button("Load high-risk sample", width="stretch", on_click=_set_inputs,
                         args=(model.demos["high_risk"]["features"], "Held-out test row · actual label: fraud"))
        reset.button("Reset form", width="stretch", icon=":material/restart_alt:", on_click=_reset, args=(columns,))
        if loaded := st.session_state.get("tx_loaded"):
            st.caption(f"Loaded sample — {loaded}. Samples are real held-out rows saved after final evaluation, for demonstration only.")
        with st.form("analyze-form", border=False):
            st.number_input("Amount", min_value=0.0, max_value=1e9, step=1.0, format="%.2f", key="tx_Amount",
                            help="Transaction amount from the dataset schema. The source data does not specify a currency.")
            st.caption("V1–V28 are PCA-transformed components released without business meaning. Typical values lie between −5 and 5.")
            for label, numbers in GROUPS:
                with st.expander(label, expanded=False):
                    cols = st.columns(4)
                    for index, number in enumerate(numbers):
                        name = f"V{number}"
                        cols[index % 4].number_input(name, min_value=-1e4, max_value=1e4, format="%.6f", key=f"tx_{name}",
                                                     help=f"Anonymized principal component {name}.")
            return st.form_submit_button("Analyze transaction", type="primary", width="stretch", icon=":material/query_stats:")


def _run_analysis(model) -> None:
    values = {name: st.session_state.get(f"tx_{name}") for name in model.raw_columns}
    invalid = [name for name, value in values.items() if value is None or not math.isfinite(float(value))]
    if invalid:
        st.error(f"Enter a numeric value for: {', '.join(invalid)}.")
        return
    row = pd.DataFrame([{name: float(value) for name, value in values.items()}])
    try:
        with st.spinner("Scoring with the saved XGBoost pipeline…"):
            scored = score_frame(model, row).iloc[0]
            explanation = explain_row(model, row)
    except (ValueError, KeyError, TypeError) as exc:
        st.error(f"The model could not score this transaction: {exc}")
        return
    item = repo.ScoredTransaction(
        amount=float(row["Amount"].iloc[0]), probability=float(scored["probability"]), risk_score=float(scored["risk_score"]),
        risk_category=str(scored["risk_category"]), flagged=bool(scored["flagged"]), decision_threshold=model.threshold,
        model_name=model.model_name, model_fingerprint=model.fingerprint,
        top_factors=explanation.factors if explanation else None,
    )
    try:
        analysis_id = repo.create_analysis(user().id, item)
        save_error = None
    except Exception as exc:  # the result is still shown when persistence fails
        analysis_id, save_error = None, str(exc)
    st.session_state["tx_result"] = {"item": item, "analysis_id": analysis_id, "save_error": save_error,
                                     "base": explanation.base_log_odds if explanation else None}


def _result_panel(model) -> None:
    result = st.session_state.get("tx_result")
    with card("az-result"):
        if not result:
            card_title("Risk assessment")
            empty_state("query_stats", "No transaction analyzed yet",
                        "Enter values or load a held-out sample, then select Analyze transaction. The result appears here and is saved to your analysis history.")
            return
        item: repo.ScoredTransaction = result["item"]
        title_col, badge_col = st.columns([2, 1], vertical_alignment="center")
        with title_col:
            card_title("Risk assessment", f"{result['analysis_id'] or 'Not saved'} · {model.model_name}")
        badge_col.markdown(f'<div style="text-align:right">{risk_badge(item.risk_category)}</div>', unsafe_allow_html=True)
        charts.show(charts.risk_gauge(item.risk_score, item.risk_category, model.threshold_score), key="az_gauge")
        html('<div style="text-align:center;margin-top:-6px;font-size:12px;color:var(--text-3)">Risk score out of 100 · '
             f'black marker = decision threshold ({model.threshold_score:.1f})</div>')
        decision = "Flagged for review" if item.flagged else "Below decision threshold"
        html(
            '<div class="airm-kv">'
            f'<div><span>Fraud probability</span><b>{probability(item.probability)}</b></div>'
            f'<div><span>Risk score</span><b>{item.risk_score:.2f} / 100</b></div>'
            f'<div><span>Risk category</span><b>{escape(item.risk_category)}</b></div>'
            f'<div><span>Model decision</span><b>{decision}</b></div>'
            f'<div><span>Decision threshold</span><b>{model.threshold:.4f} probability</b></div>'
            f'<div><span>Model artifact</span><b class="mono" style="font-size:13px">{escape(model.model_name)} · {model.fingerprint}</b></div>'
            '</div>'
        )
        p = palette()
        title, body = guidance(item.risk_category)
        html(f'<div class="airm-reco" style="background:{p["risk_bg"][item.risk_category]};border-color:transparent">'
             f'<div class="airm-reco-label" style="color:{p["risk_ink"][item.risk_category]}">Recommended next step</div>'
             f'<div class="airm-reco-title">{escape(title)}</div><p>{escape(body)}</p></div>')
        note("The risk score is the model's fraud probability × 100, used for ranking and severity bands. It is not a calibrated "
             "likelihood of fraud. The flag decision uses a separate threshold chosen on validation data to maximise F1. "
             "Recommendations support analyst judgement; nothing is approved or blocked automatically.", "How to read this.")
        if result["save_error"]:
            st.warning(f"The result could not be saved to history: {result['save_error']}")
        elif result["analysis_id"]:
            status = repo.initial_status(item.risk_category, item.flagged)
            msg = "added to the review queue" if status == "Pending" else "saved and closed automatically (below review criteria)"
            st.success(f"{result['analysis_id']} {msg}.", icon=":material/check_circle:")
            if st.button("Open in Investigation Center", icon=":material/policy:", width="stretch"):
                go("investigation", inv_selected=result["analysis_id"], inv_search="", inv_statuses=[], inv_categories=[])

    if item.top_factors:
        with card("az-factors"):
            card_title("Why this score", "Largest TreeSHAP contributions for this transaction (log-odds)")
            charts.show(charts.contribution_bars(item.top_factors), key="az_contrib")
            st.caption("Exact per-transaction contributions from XGBoost's built-in TreeSHAP. Amount includes its derived "
                       "transforms. Contributions show predictive influence on this score, not causation.")


def render() -> None:
    model = bundle()
    page_header("Analyze Transaction", "Score one transaction with the production model and get a recommended next step.")
    left, right = st.columns([1.1, 1], gap="medium")
    with left:
        submitted = _input_panel(model)
    if submitted:
        with right:
            _run_analysis(model)
    with right:
        _result_panel(model)
