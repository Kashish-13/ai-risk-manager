"""Alert detail panel and case-creation dialog, shared by the alert queue, cases, and Analyze Transaction."""
from __future__ import annotations

from html import escape

import streamlit as st

from services import cases as cs
from services import repository as repo
from services.inference import guidance
from services.settings import CASE_PRIORITIES, FEEDBACK_VERDICTS
from ui import charts
from ui.components import amount, empty_state, event_text, html, local_time, plain_explanation, probability, risk_badge, status_badge, timeline
from ui.nav import open_case
from ui.theme import palette

UNASSIGNED = "Unassigned"


def analyst_options(me_id: int) -> tuple[list[int | None], dict]:
    """Assignee choices: the current user first, then unassigned, then other analysts."""
    people = cs.list_analysts()
    names = {int(r.id): f"{r.full_name} ({r.email})" for r in people.itertuples()}
    names[me_id] = names.get(me_id, "Me") + " — me"
    order: list[int | None] = [me_id, None] + [pid for pid in names if pid != me_id]
    labels = {pid: (UNASSIGNED if pid is None else names[pid]) for pid in order}
    return order, labels


@st.dialog("Create investigation case", width="medium")
def create_case_dialog(me_id: int, analysis_ids: list[str]) -> None:
    alerts = [repo.get_analysis(me_id, a) for a in analysis_ids]
    linked = [a for a in alerts if a.get("case_id")]
    if linked:
        st.warning("Already in a case: " + ", ".join(f"{a['id']} ({a['case_id']})" for a in linked) + ". They will be skipped.")
    alerts = [a for a in alerts if not a.get("case_id")]
    suggested = cs.suggested_priority([a["risk_category"] for a in alerts])
    default_title = f"Investigate {alerts[0]['id']}" if len(alerts) == 1 else f"Investigate {len(alerts)} related alerts" if alerts else ""
    if alerts:
        html('<div class="airm-list">' + "".join(
            f'<div class="airm-row"><span class="id">{escape(a["id"])}</span>{risk_badge(a["risk_category"])}'
            f'<span class="grow sub">score {a["risk_score"]:.1f} · amount {amount(a["amount"])}</span></div>' for a in alerts[:8]) + "</div>")
        if len(alerts) > 8:
            st.caption(f"…and {len(alerts) - 8} more")
    with st.form("new-case", border=False):
        title = st.text_input("Case title", value=default_title, max_chars=120)
        description = st.text_area("Description", max_chars=2000, height=90,
                                   placeholder="What prompted this case and what should be checked? Avoid customer personal data.")
        left, right = st.columns(2)
        priority = left.selectbox("Priority", CASE_PRIORITIES, index=CASE_PRIORITIES.index(suggested),
                                  help="Suggested from the highest linked risk level; change it if needed.")
        order, labels = analyst_options(me_id)
        assignee = right.selectbox("Assign to", order, format_func=labels.get)
        submitted = st.form_submit_button("Create case", type="primary", width="stretch", icon=":material/create_new_folder:")
    if submitted:
        try:
            case_id = cs.create_case(me_id, title, description=description, priority=priority, assignee_id=assignee,
                                     analysis_ids=[a["id"] for a in alerts])
        except (cs.CaseError, repo.RecordNotFound) as exc:
            st.error(str(exc))
        else:
            st.session_state.pop("al_table_selection", None)
            open_case(case_id)


def _set_verdict(me_id: int, analysis_id: str, key: str) -> None:
    value = st.session_state.get(key)
    if value:
        repo.set_feedback(me_id, analysis_id, value)
        st.toast(f"Verdict saved for {analysis_id}: {value}.", icon=":material/check_circle:")
    else:  # a verdict cannot be removed, only changed; restore the stored value
        st.session_state[key] = repo.get_analysis(me_id, analysis_id)["feedback_verdict"]


def verdict_control(me_id: int, record: dict, key_prefix: str) -> None:
    key = f"{key_prefix}_verdict_{record['id']}"
    st.session_state[key] = record["feedback_verdict"]  # stored verdict wins; the callback saves before the rerun
    st.segmented_control("Analyst verdict", FEEDBACK_VERDICTS, key=key, on_change=_set_verdict, args=(me_id, record["id"], key),
                         width="stretch", help="Your conclusion after investigation. Stored separately from the model's prediction and "
                                               "never used to retrain the model.")


def alert_header(record: dict) -> None:
    case_badge = f'<span class="airm-badge neutral mono">Case {escape(record["case_id"])}</span>' if record.get("case_id") else ""
    html(f'<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap"><span class="mono" style="font-size:16px;font-weight:600">'
         f'{escape(record["id"])}</span>{risk_badge(record["risk_category"])}{status_badge(record["review_status"])}{case_badge}</div>')
    source = "Single analysis" if record["source"] == "single" else f"Batch {record['batch_id']} · data row {record['batch_row']}"
    html(f'<div class="airm-meta"><span>Scored <b>{local_time(record["created_at"])}</b></span><span>{escape(source)}</span>'
         f'<span>Updated <b>{local_time(record["updated_at"])}</b></span></div>')


def alert_facts(record: dict) -> None:
    decision = "Flagged for review" if record["flagged"] else "Below decision threshold"
    html('<div class="airm-kv">'
         f'<div><span>Amount</span><b>{amount(record["amount"])}</b></div>'
         f'<div><span>Fraud probability</span><b>{probability(record["probability"])}</b></div>'
         f'<div><span>Risk score</span><b>{record["risk_score"]:.2f} / 100</b></div>'
         f'<div><span>Model decision</span><b>{decision} ({record["decision_threshold"]:.4f})</b></div>'
         '</div>')


def recommendation(category: str) -> None:
    p = palette()
    title, body = guidance(category)
    html(f'<div class="airm-reco" style="background:{p["risk_bg"][category]};border-color:transparent">'
         f'<div class="airm-reco-label" style="color:{p["risk_ink"][category]}">Model recommendation</div>'
         f'<div class="airm-reco-title">{escape(title)}</div><p>{escape(body)}</p></div>')


def factors(record: dict, key: str, height: int = 260) -> None:
    if record["top_factors"]:
        contributions = [tuple(f) for f in record["top_factors"]]
        plain_explanation(contributions, limit=3)
        charts.show(charts.contribution_bars(contributions, height=height), key=key)
        st.caption("TreeSHAP contributions (log-odds) saved when this transaction was scored — predictive influence, not causation.")
    else:
        empty_state("account_tree", "No factor breakdown stored",
                    "Factors are stored when a transaction is scored in this version. Older batch rows hold model outputs only; "
                    "V1–V28 inputs are never retained, so they cannot be recomputed.")


def history(me_id: int, analysis_id: str) -> None:
    events = repo.list_events(me_id, analysis_id)
    timeline([(event_text(e["event_type"], e["from_value"], e["to_value"]), local_time(e["created_at"]), e.get("author") or "")
              for e in events])


def notes(me_id: int, analysis_id: str, key_prefix: str) -> None:
    with st.form(f"{key_prefix}-note-{analysis_id}", clear_on_submit=True, border=False):
        body = st.text_area("Add a note", max_chars=2000, height=80, placeholder="What did you check, and what did you find?")
        if st.form_submit_button("Add note", icon=":material/add_comment:"):
            try:
                repo.add_note(me_id, analysis_id, body)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.toast("Note added.", icon=":material/check_circle:")
                st.rerun()
    for item in repo.list_notes(me_id, analysis_id):
        html(f'<div class="airm-notebox"><span>{local_time(item["created_at"])} · {escape(item.get("author") or "")}</span>{escape(item["body"])}</div>')


def alert_detail(me_id: int, analysis_id: str, key_prefix: str = "al") -> None:
    """Full alert workspace: facts, recommendation, actions, verdict, factors, notes, and history."""
    try:
        record = repo.get_analysis(me_id, analysis_id)
    except repo.RecordNotFound:
        empty_state("search_off", f"{analysis_id} was not found", "It may have been cleared from history, or you no longer have access.")
        return
    alert_header(record)
    alert_facts(record)
    recommendation(record["risk_category"])
    b, a = st.columns(2, gap="small")  # primary action first; the panel is narrow, so two buttons per row
    status = record["review_status"]
    if a.button("Mark reviewed", icon=":material/task_alt:", width="stretch", key=f"{key_prefix}-rev-{analysis_id}",
                disabled=status in ("Reviewed", "Escalated"), help="Reviewed: checked, no case needed."):
        repo.update_status(me_id, analysis_id, "Reviewed")
        st.toast(f"{analysis_id} marked reviewed.", icon=":material/check_circle:")
        st.rerun()
    if record.get("case_id"):
        if b.button(f"Open {record['case_id']}", icon=":material/folder_open:", width="stretch", type="primary", key=f"{key_prefix}-open-{analysis_id}"):
            open_case(record["case_id"])
    elif b.button("Create case", icon=":material/create_new_folder:", width="stretch", type="primary", key=f"{key_prefix}-case-{analysis_id}"):
        create_case_dialog(me_id, [analysis_id])
    reopen_disabled = status == "Pending" or bool(record.get("case_id"))
    if not reopen_disabled and st.button("Reopen" if status != "Closed" else "Raise alert", icon=":material/undo:", type="tertiary",
                                         key=f"{key_prefix}-reopen-{analysis_id}", help="Return this transaction to the Pending queue."):
        repo.update_status(me_id, analysis_id, "Pending")
        st.toast(f"{analysis_id} returned to Pending.", icon=":material/check_circle:")
        st.rerun()
    verdict_control(me_id, record, key_prefix)
    why, notes_tab, hist = st.tabs(["Why this score", f"Notes ({record['note_count']})", "History"])
    with why:
        factors(record, key=f"{key_prefix}-factors-{analysis_id}")
    with notes_tab:
        notes(me_id, analysis_id, key_prefix)
    with hist:
        history(me_id, analysis_id)
