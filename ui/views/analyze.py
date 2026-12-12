"""Analyze Transaction: score one transaction, see why it scored that way, and send it for investigation.

The saved pipeline expects exactly the dataset's schema: Amount plus V1–V28, anonymized PCA
components with no business meaning. Nothing else (merchant, customer, device, location) exists
in the data, so nothing else is asked for. Demo mode loads real held-out test rows, clearly
labelled, so the product can be tried without preparing data.
"""
from __future__ import annotations

import math
from html import escape

import pandas as pd
import streamlit as st

from services import repository as repo
from services.amounts import DEMO_PRESETS, INPUT_MAX, INPUT_MIN, PRESET_NOTE, AmountProfile, check_amount, indian, load_profile
from services.demo import DemoTransaction, demo_transactions
from services.inference import explain_row, guidance, score_frame
from services.inputs import parse_components
from ui import bank_panel, charts
from ui.alert_panel import create_case_dialog
from ui.components import card, card_title, empty_state, html, note, page_header, panel, plain_explanation, probability, risk_badge
from ui.nav import open_alerts
from ui.state import bundle, user
from ui.theme import palette

V_NAMES = [f"V{i}" for i in range(1, 29)]
DEFAULT_AMOUNT = 100.0
OUTCOME = {  # (flagged, actually fraud) -> how the model did on a demo row whose true label is known
    (True, True): ("Correct — fraud caught", "LOW"),
    (False, False): ("Correct — legitimate cleared", "LOW"),
    (True, False): ("False alarm — legitimate transaction flagged", "HIGH"),
    (False, True): ("Missed fraud — scored below the decision threshold", "CRITICAL"),
}


# ---------- input state ----------

def _init() -> None:
    st.session_state.setdefault("az_amount", DEFAULT_AMOUNT)
    st.session_state.setdefault("az_v", [0.0] * 28)
    st.session_state.setdefault("az_ver", 0)
    st.session_state.setdefault("az_demo", None)


def _set_values(amount: float, components: list[float], demo_key: str | None) -> None:
    st.session_state["az_amount"] = float(amount)
    st.session_state["az_v"] = [float(v) for v in components]
    st.session_state["az_ver"] = st.session_state.get("az_ver", 0) + 1  # re-create the component editors with the new values
    st.session_state["az_demo"] = demo_key


def _load_demo(demo: DemoTransaction) -> None:
    _set_values(demo.features["Amount"], [demo.features[n] for n in V_NAMES], demo.key)
    st.session_state["az_run"] = True  # score it straight away


def _reset() -> None:
    _set_values(DEFAULT_AMOUNT, [0.0] * 28, None)
    st.session_state.pop("az_result", None)


def _apply_paste() -> None:
    components, amount, problem = parse_components(st.session_state.get("az_paste", ""))
    if problem:
        st.session_state["az_paste_error"] = problem
        return
    _set_values(st.session_state["az_amount"] if amount is None else amount, components, None)
    st.session_state["az_paste"] = ""
    st.session_state.pop("az_paste_error", None)


def _apply_preset(presets: dict[str, float]) -> None:
    choice = st.session_state.get("az_preset")
    if choice in presets:
        st.session_state["az_amount"] = presets[choice]
    st.session_state["az_preset"] = None  # a preset is a one-shot fill, not a mode


# ---------- demo mode ----------

def _demo_strip(model) -> None:
    demos = demo_transactions(model)
    if not demos:
        return
    with card("az-demo"):
        card_title("Demo mode — try a prepared transaction",
                   "Real rows from the public dataset's held-out test set (never synthetic, never used for training). One click scores it live.")
        for start in range(0, len(demos), 3):
            columns = st.columns(3, gap="small")
            for column, demo in zip(columns, demos[start:start + 3]):
                with column, st.container(key=f"demo-{demo.key}"):
                    st.button(demo.title, key=f"az-demo-{demo.key}", width="stretch", on_click=_load_demo, args=(demo,),
                              icon=":material/play_circle:")
                    html(f'<div class="airm-demo-meta">Actual label: <b>{demo.actual_text}</b> · {escape(demo.summary)}</div>')


# ---------- inputs ----------

def _component_editor(names: list[str], key: str) -> list[float]:
    values = st.session_state["az_v"]
    start = V_NAMES.index(names[0])
    frame = pd.DataFrame({"Component": names, "Value": values[start:start + len(names)]})
    edited = st.data_editor(frame, key=key, hide_index=True, width="stretch", num_rows="fixed", height=35 * len(names) + 38,
                            column_config={"Component": st.column_config.TextColumn(disabled=True, width="small"),
                                           "Value": st.column_config.NumberColumn(format="%.6f", required=True, min_value=-1e4, max_value=1e4)})
    return [float(v) if pd.notna(v) else float("nan") for v in edited["Value"]]


def _amount(profile: AmountProfile | None):
    """Amount entry: free manual input plus illustrative quick-select presets. Returns the amount check."""
    help_text = (f"Accepted input: {indian(INPUT_MIN, 0)} to {indian(INPUT_MAX, 0)}. "
                 "The source data does not specify a currency.")
    if profile:
        help_text += (f" Training range {indian(profile.minimum)}–{indian(profile.maximum)}; median {indian(profile.median)}; "
                      f"99% of training amounts are at most {indian(profile.p99)}.")
    # No min/max on the widget: values are kept exactly as typed and explained below, never clipped.
    st.number_input("Amount", step=1.0, format="%.2f", key="az_amount", help=help_text)
    presets = {p.label: p.amount for p in DEMO_PRESETS}
    st.pills("Quick amounts", list(presets), key="az_preset", on_change=_apply_preset, args=(presets,), help=PRESET_NOTE)
    training = (f" The model was trained on amounts {indian(profile.minimum)} – {indian(profile.maximum)}; "
                "higher amounts are scored with a reliability warning.") if profile else ""
    st.caption(f"Accepted input {indian(INPUT_MIN, 0)} – {indian(INPUT_MAX, 0)}.{training} "
               "₹ presets are illustrative demo inputs; the dataset does not specify a currency.")
    check = check_amount(st.session_state.get("az_amount"), profile)
    if not check.can_score:
        st.error(check.message, icon=":material/error:")
    elif check.status in ("rare", "out_of_training"):
        st.warning(check.message, icon=":material/warning:")
    return check


def _inputs(model, profile: AmountProfile | None) -> bool:
    with panel("az-inputs"):
        card_title("Transaction details", "The model's input schema: Amount plus 28 anonymized components (V1–V28)")
        check = _amount(profile)
        st.caption("V1–V28 are the dataset's anonymized PCA components — load a demo above or paste a row's values.")
        with st.expander("Paste V1–V28 values", icon=":material/content_paste:"):
            st.text_area("Values", key="az_paste", height=80, label_visibility="collapsed",
                         placeholder="28 numbers for V1…V28, or 29 with Amount last — separated by commas, spaces, or new lines")
            st.button("Apply pasted values", on_click=_apply_paste, icon=":material/check:")
            if problem := st.session_state.get("az_paste_error"):
                st.error(problem)
        with st.expander("Edit components individually", icon=":material/tune:"):
            ver = st.session_state["az_ver"]
            left, right = st.columns(2, gap="small")
            with left:
                first = _component_editor(V_NAMES[:14], f"az_ed_a_{ver}")
            with right:
                second = _component_editor(V_NAMES[14:], f"az_ed_b_{ver}")
            st.session_state["az_v"] = first + second
        if demo_key := st.session_state.get("az_demo"):
            demo = next((d for d in demo_transactions(model) if d.key == demo_key), None)
            if demo:
                st.caption(f"Loaded: {demo.title} — {demo.provenance}.")
        run, reset = st.columns([2.2, 1], gap="small")
        clicked = run.button("Analyze transaction", type="primary", icon=":material/query_stats:", width="stretch",
                             disabled=not check.can_score)
        reset.button("Reset", icon=":material/restart_alt:", width="stretch", on_click=_reset)
    return clicked or st.session_state.pop("az_run", False)


# ---------- scoring ----------

def _current_demo(model) -> DemoTransaction | None:
    """The loaded demo, only if the inputs still equal it exactly (any edit makes it a manual transaction)."""
    key = st.session_state.get("az_demo")
    demo = next((d for d in demo_transactions(model) if d.key == key), None) if key else None
    if demo is None:
        return None
    same = demo.features["Amount"] == st.session_state["az_amount"] and all(
        demo.features[n] == v for n, v in zip(V_NAMES, st.session_state["az_v"]))
    return demo if same else None


def _run(model, profile: AmountProfile | None = None) -> None:
    values = {"Amount": st.session_state.get("az_amount"), **dict(zip(V_NAMES, st.session_state["az_v"]))}
    invalid = [name for name, value in values.items() if value is None or not math.isfinite(float(value))]
    if invalid:
        st.session_state["az_result"] = {"error": f"Enter a numeric value for: {', '.join(invalid)}."}
        return
    check = check_amount(values["Amount"], profile)
    if not check.can_score:  # the button is disabled too; this also covers runs triggered another way
        st.session_state["az_result"] = {"error": check.message}
        return
    signature = tuple(float(values[name]) for name in model.raw_columns)
    previous = st.session_state.get("az_result") or {}
    if previous.get("signature") == signature and previous.get("analysis_id"):
        # Same inputs as the result on screen: keep that saved analysis instead of recording a duplicate alert.
        st.toast(f"Already analyzed — showing saved result {previous['analysis_id']}.", icon=":material/info:")
        return
    row = pd.DataFrame([dict(zip(model.raw_columns, signature))])
    try:
        with st.spinner("Scoring with the saved XGBoost pipeline…"):
            scored = score_frame(model, row).iloc[0]
            explanation = explain_row(model, row)
    except (ValueError, KeyError, TypeError) as exc:
        st.session_state["az_result"] = {"error": f"The model could not score this transaction: {exc}"}
        return
    demo = _current_demo(model)
    item = repo.ScoredTransaction(
        amount=float(row["Amount"].iloc[0]), probability=float(scored["probability"]), risk_score=float(scored["risk_score"]),
        risk_category=str(scored["risk_category"]), flagged=bool(scored["flagged"]), decision_threshold=model.threshold,
        model_name=model.model_name, model_fingerprint=model.fingerprint, top_factors=explanation.factors if explanation else None)
    try:
        analysis_id = repo.create_analysis(user().id, item)
        if demo:  # record provenance on the saved analysis so it is never mistaken for live activity
            repo.add_note(user().id, analysis_id, f"{demo.provenance}. Loaded from Demo mode.")
        if check.out_of_training:  # keep the reliability caveat with the saved alert, not only on this page
            repo.add_note(user().id, analysis_id, check.message)
        save_error = None
    except Exception as exc:  # the result is still shown when persistence fails
        analysis_id, save_error = None, str(exc)
    st.session_state["az_result"] = {"item": item, "analysis_id": analysis_id, "save_error": save_error,
                                     "demo": demo.key if demo else None, "signature": signature,
                                     "amount_warning": check.message if check.out_of_training else None}


# ---------- result ----------

def _result(model) -> None:
    result = st.session_state.get("az_result")
    if not result:
        with card("az-empty"):
            card_title("Risk assessment")
            empty_state("query_stats", "No transaction analyzed yet",
                        "Pick a demo transaction above, or enter values and select Analyze transaction. The result explains the score "
                        "and is saved to your workspace.")
        return
    if "error" in result:
        st.error(result["error"], icon=":material/error:")
        return
    item: repo.ScoredTransaction = result["item"]
    p = palette()
    demo = next((d for d in demo_transactions(model) if d.key == result.get("demo")), None)
    with card("az-result"):
        card_title("Risk assessment", f"{result['analysis_id'] or 'Not saved'} · {model.model_name} · model {model.fingerprint}")
        if warning := result.get("amount_warning"):  # stays with the score it qualifies
            st.warning(warning, icon=":material/warning:")
        gauge, facts = st.columns([1, 1.1], vertical_alignment="center", gap="medium")
        with gauge:
            charts.show(charts.risk_gauge(item.risk_score, item.risk_category, model.threshold_score, height=200), key="az_gauge")
        decision = "Flagged for review" if item.flagged else "Below the decision threshold"
        with facts:
            html(f'<div class="airm-result"><div class="score" style="color:{p["risk_ink"][item.risk_category]}">{item.risk_score:.1f}'
                 f'<small>/ 100</small></div></div>'
                 f'<div style="margin:8px 0 6px">{risk_badge(item.risk_category)}</div>'
                 '<div class="airm-result"><div class="facts">'
                 f'<span>Fraud probability <b>{probability(item.probability)}</b></span>'
                 f'<span>Model decision <b>{decision}</b> (threshold {model.threshold_score:.1f})</span>'
                 + (f'<span>Actual label in the dataset <b>{demo.actual_text}</b></span>' if demo else "") + '</div></div>')
        if demo:
            text, tone = OUTCOME[(item.flagged, demo.actual_label == 1)]
            html(f'<div class="airm-badge" style="background:{p["risk_bg"][tone]};color:{p["risk_ink"][tone]};margin-top:4px">'
                 f'<i style="background:{p["risk"][tone]}"></i>Demo outcome: {escape(text)}</div>')
        title, body = guidance(item.risk_category)
        html(f'<div class="airm-reco" style="background:{p["risk_bg"][item.risk_category]};border-color:transparent;margin-top:6px">'
             f'<div class="airm-reco-label" style="color:{p["risk_ink"][item.risk_category]}">Recommended next step</div>'
             f'<div class="airm-reco-title">{escape(title)}</div><p>{escape(body)}</p></div>')
        _actions(result, item)
    if item.top_factors:
        with card("az-why"):
            card_title("Why the model scored it this way", "Exact TreeSHAP contributions for this transaction (log-odds)")
            plain_explanation(item.top_factors)
            charts.show(charts.contribution_bars(item.top_factors, height=280), key="az_contrib")
            st.caption("Positive values push toward fraud, negative toward legitimate. Amount includes its derived transforms. "
                       "Contributions show predictive influence on this score, not causation.")


def _actions(result: dict, item: repo.ScoredTransaction) -> None:
    analysis_id = result["analysis_id"]
    if result["save_error"]:
        st.warning(f"The result could not be saved to the workspace: {result['save_error']}")
        return
    if not analysis_id:
        return
    status = repo.initial_status(item.risk_category, item.flagged)
    if status == "Pending":
        st.success(f"{analysis_id} was raised as a fraud alert and added to the queue, ranked by risk.", icon=":material/notifications_active:")
    else:
        st.info(f"{analysis_id} was saved and closed automatically — it is not flagged and not HIGH or CRITICAL risk. "
                "You can still investigate it.", icon=":material/check_circle:")
    record = repo.get_analysis(user().id, analysis_id)
    left, right = st.columns(2, gap="small")
    if left.button("Open in alert queue", icon=":material/notifications_active:", width="stretch", key="az-open-alert"):
        open_alerts(statuses=None, focus=analysis_id, search=analysis_id)
    if record.get("case_id"):
        right.button(f"In case {record['case_id']}", icon=":material/folder_open:", width="stretch", disabled=True, key="az-in-case")
    elif right.button("Start investigation" if status == "Pending" else "Investigate anyway", type="primary",
                      icon=":material/create_new_folder:", width="stretch", key="az-case"):
        create_case_dialog(user().id, [analysis_id])


def render() -> None:
    model = bundle()
    profile = load_profile(model.fingerprint)
    _init()
    (action,) = page_header("Analyze Transaction", "Score one transaction, see exactly why it looks risky, and send it for investigation.",
                            icon="query_stats", eyebrow="Real-time scoring", steps=(0, 1, 2), actions=[1.9])
    with action:
        if st.button("Connect Bank Account", icon=":material/account_balance:", width="stretch", key="bank-connect",
                     help="Sandbox demo: fictional banks and synthetic transactions. Never asks for passwords, OTPs or PINs."):
            bank_panel.open_connect()
    _demo_strip(model)
    left, right = st.columns([1, 1.15], gap="large")
    with left:
        submitted = _inputs(model, profile)
    if submitted:
        _run(model, profile)
    with right:
        _result(model)
    note("The risk score is the model's fraud probability × 100, used for ranking and risk bands (Low < 30, Medium < 60, High < 80, "
         "Critical ≥ 80). It is not a calibrated likelihood. The flag decision uses a separate threshold chosen on validation data. "
         "Recommendations support analyst judgement; nothing is approved or blocked automatically.", "How to read this.")
    bank_panel.render()
