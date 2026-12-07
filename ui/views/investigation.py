"""Investigation Center: review queue, case file, notes, status changes, and analyst verdicts."""
from __future__ import annotations

from html import escape

import streamlit as st

from services import repository as repo
from services.inference import guidance
from services.settings import FEEDBACK_VERDICTS, REVIEW_STATUSES, RISK_CATEGORIES
from ui import charts
from ui.components import (table_height, amount, card, card_title, empty_state, html, local_time, note, page_header, probability, risk_badge,
                           status_badge, utc_day_bounds)
from ui.state import user
from ui.theme import palette

OPEN_STATUSES = ["Pending", "Escalated"]


def _event_text(event: dict) -> str:
    kind, old, new = event["event_type"], event["from_value"], event["to_value"]
    if kind == "created":
        return "Analysis created and placed in the review queue (Pending)"
    if kind == "auto_closed":
        return "Analysis created and closed automatically — not flagged and below HIGH risk"
    if kind == "status_changed":
        return f"Status changed from {old} to {new}"
    if kind == "note_added":
        return "Investigation note added"
    if kind == "feedback_recorded":
        return f"Analyst verdict recorded: {new}" + (f" (previously {old})" if old else "")
    return kind.replace("_", " ").capitalize()


def _change_status(user_id: int, analysis_id: str) -> None:
    value = st.session_state.get(f"inv_status_{analysis_id}")
    if value:
        repo.update_status(user_id, analysis_id, value)
        st.toast(f"{analysis_id} marked {value}.", icon=":material/check_circle:")


def _change_verdict(user_id: int, analysis_id: str) -> None:
    key = f"inv_verdict_{analysis_id}"
    value = st.session_state.get(key)
    if value:
        repo.set_feedback(user_id, analysis_id, value)
        st.toast(f"Verdict saved for {analysis_id}: {value}.", icon=":material/check_circle:")
    else:
        st.session_state[key] = repo.get_analysis(user_id, analysis_id)["feedback_verdict"]


def _queue(user_id: int) -> str | None:
    st.session_state.setdefault("inv_statuses", OPEN_STATUSES)
    st.session_state.setdefault("inv_categories", [])
    st.session_state.setdefault("inv_search", "")
    f1, f2 = st.columns(2)
    search = f1.text_input("Search ID", placeholder="AN-… or BT-…", key="inv_search")
    dates = f2.date_input("Date range", value=(), key="inv_dates", format="DD/MM/YYYY")
    f3, f4 = st.columns(2)
    statuses = f3.multiselect("Status", REVIEW_STATUSES, key="inv_statuses", placeholder="All statuses")
    categories = f4.multiselect("Risk", RISK_CATEGORIES, key="inv_categories", placeholder="All risk levels")
    start, end = (dates[0], dates[-1]) if isinstance(dates, (list, tuple)) and dates else (None, None)
    lo, hi = utc_day_bounds(start, end)
    frame = repo.list_analyses(user_id, categories=categories or None, statuses=statuses or None, date_from=lo, date_to=hi,
                               search=search or None)
    selected = st.session_state.get("inv_selected")
    with card("inv-queue"):
        label = "Open cases" if statuses == OPEN_STATUSES and not categories and not search else "Matching analyses"
        card_title(label, f"{len(frame):,} result(s) · select a row to open the case")
        if frame.empty:
            empty_state("inbox", "Nothing to review here",
                        "No analyses match these filters. Flagged and HIGH/CRITICAL analyses enter the queue automatically.")
            return selected
        view = frame.assign(
            Created=frame["created_at"].map(lambda v: local_time(v, "%d %b, %H:%M")),
            Verdict=frame["feedback_verdict"].map({"Confirmed fraud": "Fraud", "Legitimate transaction": "Legitimate",
                                                   "Inconclusive": "Inconclusive"}).fillna("—"),
        ).rename(columns={"id": "Analysis ID", "risk_category": "Risk", "risk_score": "Score", "review_status": "Status"})
        view = view[["Analysis ID", "Created", "Risk", "Score", "Status", "Verdict"]]
        event = st.dataframe(view, hide_index=True, on_select="rerun", selection_mode="single-row", key=f"inv_table_{len(frame)}_{hash(tuple(frame['id']))}",
                             height=table_height(len(view), 620), column_config={
                                 "Analysis ID": st.column_config.TextColumn(width=112),
                                 "Score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.1f", width="small")})
        if event.selection.rows:
            selected = view.iloc[event.selection.rows[0]]["Analysis ID"]
            st.session_state["inv_selected"] = selected
        elif selected is None:
            selected = view.iloc[0]["Analysis ID"]
    return selected


def _case(user_id: int, analysis_id: str) -> None:
    try:
        case = repo.get_analysis(user_id, analysis_id)
    except repo.RecordNotFound:
        with card("inv-missing"):
            empty_state("search_off", f"{analysis_id} was not found", "It may have been cleared from history, or the ID is incorrect.")
        return
    p = palette()
    with card("inv-case"):
        html(f'<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap"><span class="mono" style="font-size:17px;font-weight:600">'
             f'{escape(case["id"])}</span>{risk_badge(case["risk_category"])}{status_badge(case["review_status"])}</div>')
        source = "Single analysis" if case["source"] == "single" else f"Batch {case['batch_id']} · data row {case['batch_row']}"
        html(f'<div class="airm-card-sub" style="margin-top:4px">Created {local_time(case["created_at"])} · {escape(source)} · '
             f'last updated {local_time(case["updated_at"])}</div>')
        decision = "Flagged for review" if case["flagged"] else "Below decision threshold"
        html(
            '<div class="airm-kv">'
            f'<div><span>Amount</span><b>{amount(case["amount"])}</b></div>'
            f'<div><span>Fraud probability</span><b>{probability(case["probability"])}</b></div>'
            f'<div><span>Risk score</span><b>{case["risk_score"]:.2f} / 100</b></div>'
            f'<div><span>Model decision</span><b>{decision}</b></div>'
            f'<div><span>Decision threshold</span><b>{case["decision_threshold"]:.4f}</b></div>'
            f'<div><span>Model artifact</span><b class="mono" style="font-size:13px">{escape(case["model_name"])} · {escape(case["model_fingerprint"])}</b></div>'
            '</div>'
        )
        title, body = guidance(case["risk_category"])
        html(f'<div class="airm-reco" style="background:{p["risk_bg"][case["risk_category"]]};border-color:transparent">'
             f'<div class="airm-reco-label" style="color:{p["risk_ink"][case["risk_category"]]}">Model recommendation</div>'
             f'<div class="airm-reco-title">{escape(title)}</div><p>{escape(body)}</p></div>')

    review, notes_tab, history, factors = st.tabs(["Review", f"Notes ({case['note_count']})", "History", "Model factors"])
    with review, card("inv-review"):
        card_title("Review status", "Changes are saved immediately and recorded in the case history")
        status_key = f"inv_status_{analysis_id}"
        st.session_state.setdefault(status_key, case["review_status"])
        st.segmented_control("Review status", REVIEW_STATUSES, key=status_key, required=True, on_change=_change_status, args=(user_id, analysis_id),
                             label_visibility="collapsed", width="stretch")
        st.space("small")
        card_title("Analyst verdict", "Your conclusion after investigation, stored separately from the model's prediction")
        verdict_key = f"inv_verdict_{analysis_id}"
        st.session_state.setdefault(verdict_key, case["feedback_verdict"])
        st.segmented_control("Analyst verdict", FEEDBACK_VERDICTS, key=verdict_key, on_change=_change_verdict, args=(user_id, analysis_id),
                             label_visibility="collapsed", width="stretch")
        st.caption("Verdicts are not verified ground truth and are never used to retrain the model automatically.")
    with notes_tab, card("inv-notes"):
        with st.form(f"note-form-{analysis_id}", clear_on_submit=True, border=False):
            body = st.text_area("Add an investigation note", max_chars=2000, height=96,
                                placeholder="What did you check, and what did you find? Avoid entering customer personal data.")
            if st.form_submit_button("Add note", type="primary", icon=":material/add_comment:"):
                try:
                    repo.add_note(user_id, analysis_id, body)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.toast("Note added.", icon=":material/check_circle:")
                    st.rerun()
        notes = repo.list_notes(user_id, analysis_id)
        if not notes:
            st.caption("No notes yet.")
        for item in notes:
            html(f'<div class="airm-notebox"><span>{local_time(item["created_at"])}</span>{escape(item["body"])}</div>')
    with history, card("inv-history"):
        events = repo.list_events(user_id, analysis_id)
        items = "".join(f'<li>{escape(_event_text(e))}<span>{local_time(e["created_at"])}</span></li>' for e in events)
        html(f'<ul class="airm-timeline">{items}</ul>')
    with factors, card("inv-factors"):
        if case["top_factors"]:
            card_title("Model factors at analysis time", "TreeSHAP contributions (log-odds) saved when this analysis ran")
            charts.show(charts.contribution_bars([tuple(f) for f in case["top_factors"]]), key=f"inv_contrib_{analysis_id}")
            st.caption("Predictive influence on this score, not causation.")
        else:
            empty_state("account_tree", "No factor breakdown stored",
                        "Per-transaction factors are saved for single analyses. Batch rows store model outputs only, because V1–V28 inputs are not retained.")


def render() -> None:
    me = user()
    page_header("Investigation Center", "Work the review queue: open a case, record notes, update its status, and log your verdict.")
    left, right = st.columns([1.1, 1], gap="medium")
    with left:
        selected = _queue(me.id)
    with right:
        if selected:
            _case(me.id, selected)
        else:
            with card("inv-none"):
                empty_state("policy", "No case selected", "Select a case from the queue to open its file.")
    note("Cases are analyses created in this application. Review statuses and verdicts support operational follow-up; they do not "
         "approve or block any real payment.", "Scope.")
