"""Investigation Workspace: cases built from alerts, with assignment, priority, notes, evidence, verdicts, and a timeline."""
from __future__ import annotations

import json
from html import escape

import streamlit as st

from services import cases as cs
from services import repository as repo
from services.settings import ATTACHMENT_MAX_BYTES, ATTACHMENT_TYPES, CASE_PRIORITIES, CASE_STATUSES
from ui.alert_panel import alert_facts, analyst_options, create_case_dialog, factors, verdict_control
from ui.components import (card, card_title, empty_state, event_text, html, kpi_tile, local_time, note, page_header, risk_badge, status_badge,
                           table_height, timeline)
from ui.nav import open_alerts
from ui.state import user
from ui.theme import palette

ASSIGNEE_FILTERS = {"All cases": "all", "Assigned to me": "me", "Unassigned": "unassigned"}
DEFAULTS = {"cs_statuses": ["Open", "Investigating", "Escalated"], "cs_priorities": [], "cs_search": "", "cs_assignee": "All cases"}


def _apply(**state) -> None:
    for key, value in {**DEFAULTS, **state}.items():
        st.session_state[key] = value
    st.session_state["cs_focus"] = None


def _kpis(me_id: int) -> None:
    counts = cs.case_counts(me_id)
    p = palette()
    tiles = [("open", "Open", counts["Open"], "Not yet started", p["accent"], dict(cs_statuses=["Open"])),
             ("investigating", "Investigating", counts["Investigating"], "Work in progress", p["risk"]["MEDIUM"], dict(cs_statuses=["Investigating"])),
             ("escalated", "Escalated", counts["Escalated"], "Needs senior review", p["risk"]["CRITICAL"], dict(cs_statuses=["Escalated"])),
             ("resolved", "Resolved", counts["Resolved"], "Closed with verdicts", p["risk"]["LOW"], dict(cs_statuses=["Resolved"])),
             ("mine", "Assigned to me", counts["Assigned to me"], "Unresolved, assigned to you", None, dict(cs_statuses=[], cs_assignee="Assigned to me"))]
    for column, (key, label, value, note_text, color, state) in zip(st.columns(len(tiles)), tiles):
        with column:
            if kpi_tile(f"cs-{key}", label, f"{value:,}", note_text, action="Show", color=color):
                _apply(**state)
                st.rerun()


def _case_list(me_id: int) -> str | None:
    for key, value in DEFAULTS.items():
        st.session_state.setdefault(key, value)
    with card("cs-list"):
        a, b = st.columns(2)
        search = a.text_input("Search", placeholder="Case ID, title, or alert ID", key="cs_search")
        assignee = b.selectbox("Assignee", list(ASSIGNEE_FILTERS), key="cs_assignee")
        c, d = st.columns(2)
        statuses = c.multiselect("Status", CASE_STATUSES, key="cs_statuses", placeholder="All statuses")
        priorities = d.multiselect("Priority", CASE_PRIORITIES, key="cs_priorities", placeholder="All priorities")
        frame = cs.list_cases(me_id, statuses=statuses or None, priorities=priorities or None, assignee=ASSIGNEE_FILTERS[assignee],
                              search=search or None)
        focus = st.session_state.get("cs_focus")
        card_title("Cases", f"{len(frame):,} case(s) · select one to open it")
        if frame.empty:
            empty_state("folder_off", "No cases match", "Create a case from an alert in Alert Management, or with New case above.")
            return focus
        view = frame.assign(Verdicts=frame["verdict_count"].astype(str) + "/" + frame["alert_count"].astype(str),
                            Assignee=frame["assignee_name"].fillna("Unassigned"),
                            Updated=frame["updated_at"].map(lambda v: local_time(v, "%d %b, %H:%M")))
        view = view.rename(columns={"id": "Case ID", "title": "Title", "status": "Status", "priority": "Priority"})
        view = view[["Case ID", "Title", "Priority", "Status", "Assignee", "Verdicts", "Updated"]]
        event = st.dataframe(view, hide_index=True, on_select="rerun", selection_mode="single-row", height=table_height(len(view), 520),
                             key=f"cs_table_{hash(tuple(frame['id']))}",
                             column_config={"Case ID": st.column_config.TextColumn(width=108), "Title": st.column_config.TextColumn(width="medium"),
                                            "Verdicts": st.column_config.TextColumn(help="Linked transactions with an analyst verdict")})
        if event.selection.rows:
            focus = view.iloc[event.selection.rows[0]]["Case ID"]
        elif focus is None:
            focus = view.iloc[0]["Case ID"]
        st.session_state["cs_focus"] = focus
        return focus


def _update(me_id: int, case_id: str, field: str, key: str, current) -> None:
    value = st.session_state.get(key)
    try:
        if field == "status":
            cs.update_case(me_id, case_id, status=value)
        elif field == "priority":
            cs.update_case(me_id, case_id, priority=value)
        else:
            cs.update_case(me_id, case_id, assignee_id=value)
        st.toast(f"{case_id} updated.", icon=":material/check_circle:")
    except cs.CaseError as exc:
        st.session_state[key] = current
        st.session_state["cs_error"] = str(exc)


def _controls(me_id: int, case: dict) -> None:
    case_id = case["id"]
    a, b, c = st.columns(3)
    for column, field, label, options, current, fmt in (
            (a, "status", "Case status", list(CASE_STATUSES), case["status"], str),
            (b, "priority", "Case priority", list(CASE_PRIORITIES), case["priority"], str)):
        key = f"cs_{field}_{case_id}"
        st.session_state[key] = current  # the database is the source of truth; callbacks write before the rerun
        column.selectbox(label, options, key=key, on_change=_update, args=(me_id, case_id, field, key, current), format_func=fmt)
    order, labels = analyst_options(me_id)
    if case["assignee_id"] is not None and case["assignee_id"] not in order:
        order.append(case["assignee_id"])
        labels[case["assignee_id"]] = case["assignee_name"] or "Unknown analyst"
    key = f"cs_assignee_{case_id}"
    st.session_state[key] = case["assignee_id"]
    c.selectbox("Case assignee", order, format_func=labels.get, key=key, on_change=_update, args=(me_id, case_id, "assignee", key, case["assignee_id"]))
    if error := st.session_state.pop("cs_error", None):
        st.error(error, icon=":material/error:")


def _transactions(me_id: int, case: dict) -> None:
    alerts = case["alerts"]
    if alerts.empty:
        empty_state("link_off", "No transactions linked yet", "Link alerts below so their scores, factors, and verdicts are part of this case.")
    for record in alerts.to_dict("records"):
        record["top_factors"] = json.loads(record["top_factors"]) if record["top_factors"] else None
        verdict = record["feedback_verdict"] or "no verdict yet"
        with st.expander(f"{record['id']} · {record['risk_category']} · score {record['risk_score']:.1f} · {verdict}", expanded=len(alerts) == 1):
            html(f'<div style="display:flex;gap:8px;align-items:center">{risk_badge(record["risk_category"])}'
                 f'<span class="airm-meta" style="margin:0">Scored {local_time(record["created_at"])} · '
                 f'{"single analysis" if record["source"] == "single" else "batch " + escape(str(record["batch_id"]))}</span></div>')
            alert_facts(record)
            verdict_control(me_id, record, "cs")
            factors(record, key=f"cs-factors-{record['id']}", height=230)
            if st.button("Open in Alert Management", key=f"cs-open-{record['id']}", type="tertiary", icon=":material/open_in_new:"):
                open_alerts(statuses=None, focus=record["id"], search=record["id"])
    if case["owner_id"] == me_id:
        candidates = repo.list_analyses(me_id, statuses=["Pending", "Reviewed"], without_case=True, sort="Highest risk first", limit=200)
        if not candidates.empty:
            with st.form(f"link-{case['id']}", border=False):
                labels = {r.id: f"{r.id} · {r.risk_category} · score {r.risk_score:.1f}" for r in candidates.itertuples()}
                chosen = st.multiselect("Link more alerts", list(labels), format_func=labels.get, placeholder="Pending or reviewed alerts not in a case")
                if st.form_submit_button("Link alerts", icon=":material/add_link:") and chosen:
                    try:
                        added = cs.add_alerts(me_id, case["id"], chosen)
                    except cs.CaseError as exc:
                        st.error(str(exc))
                    else:
                        st.toast(f"Linked {added} alert(s).", icon=":material/check_circle:")
                        st.rerun()


def _notes(me_id: int, case_id: str) -> None:
    with st.form(f"case-note-{case_id}", clear_on_submit=True, border=False):
        body = st.text_area("Add a case note", max_chars=4000, height=90,
                            placeholder="Findings, checks performed, next steps. Avoid customer personal data.")
        if st.form_submit_button("Add note", type="primary", icon=":material/add_comment:"):
            try:
                cs.add_case_note(me_id, case_id, body)
            except cs.CaseError as exc:
                st.error(str(exc))
            else:
                st.toast("Note added.", icon=":material/check_circle:")
                st.rerun()
    items = cs.list_case_notes(me_id, case_id)
    if not items:
        st.caption("No case notes yet.")
    for item in items:
        html(f'<div class="airm-notebox"><span>{local_time(item["created_at"])} · {escape(item["author"] or "")}</span>{escape(item["body"])}</div>')


def _evidence(me_id: int, case_id: str) -> None:
    upload = st.file_uploader("Attach evidence", type=sorted(ATTACHMENT_TYPES), key=f"ev-{case_id}-{st.session_state.get('ev_nonce', 0)}",
                              help=f"PDF, PNG, JPG, CSV, or TXT up to {ATTACHMENT_MAX_BYTES // (1024 * 1024)} MB. Stored in the local database "
                                   "with a SHA-256 checksum. Do not upload customer personal data.")
    if upload is not None and st.button("Attach file", type="primary", icon=":material/attach_file:", key=f"ev-save-{case_id}"):
        try:
            cs.add_attachment(me_id, case_id, upload.name, upload.getvalue())
        except cs.CaseError as exc:
            st.error(str(exc))
        else:
            st.session_state["ev_nonce"] = st.session_state.get("ev_nonce", 0) + 1
            st.toast(f"Attached {upload.name}.", icon=":material/check_circle:")
            st.rerun()
    items = cs.list_attachments(me_id, case_id)
    if not items:
        st.caption("No evidence attached yet.")
    for item in items:
        left, right = st.columns([3, 1], vertical_alignment="center")
        left.markdown(f'<div class="airm-row" style="border:0;padding:4px 0"><span class="material-symbols-rounded" style="font-family:\'Material Symbols Rounded\';'
                      f'color:var(--text-3)">draft</span><span class="grow"><b>{escape(item["filename"])}</b><br><span class="sub">'
                      f'{item["size_bytes"] / 1024:,.1f} KB · {local_time(item["created_at"])} · {escape(item["author"] or "")} · '
                      f'sha256 {item["sha256"][:12]}</span></span></div>', unsafe_allow_html=True)
        right.download_button("Download", data=lambda i=item["id"]: cs.get_attachment(me_id, case_id, i)["content"], file_name=item["filename"],
                              mime=item["media_type"], key=f"ev-dl-{item['id']}", icon=":material/download:", width="stretch",
                              on_click="ignore")


def _timeline(me_id: int, case_id: str) -> None:
    events = cs.timeline(me_id, case_id)
    timeline([(event_text(e.event_type, e.from_value, e.to_value, e.record_id if e.scope == "transaction" else None),
               local_time(e.created_at), e.author or "") for e in events.itertuples()])


def _case_file(me_id: int, case_id: str) -> None:
    try:
        case = cs.get_case(me_id, case_id)
    except repo.RecordNotFound:
        empty_state("search_off", f"{case_id} was not found", "It may have been deleted, or it is not assigned to you.")
        return
    html(f'<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap"><span class="mono" style="font-size:13px;color:var(--text-3)">'
         f'{escape(case["id"])}</span>{status_badge(case["status"])}{status_badge(case["priority"], "Priority")}</div>'
         f'<div style="font-size:19px;font-weight:650;margin:4px 0 0;color:var(--text)">{escape(case["title"])}</div>'
         f'<div class="airm-meta"><span>Owner <b>{escape(case["owner_name"])}</b></span>'
         f'<span>Assignee <b>{escape(case["assignee_name"] or "Unassigned")}</b></span>'
         f'<span>Opened <b>{local_time(case["created_at"])}</b></span><span>Updated <b>{local_time(case["updated_at"])}</b></span>'
         + (f'<span>Resolved <b>{local_time(case["resolved_at"])}</b></span>' if case["resolved_at"] else "") + '</div>')
    if case["description"]:
        html(f'<div style="font-size:13.5px;color:var(--text-2);margin:6px 0 4px;white-space:pre-wrap">{escape(case["description"])}</div>')
    _controls(me_id, case)
    total, done = int(case["alert_count"]), int(case["verdict_count"])
    share = done / total if total else 0
    html(f'<div style="font-size:12.5px;color:var(--text-2);margin-top:4px">Verdicts recorded for <b>{done} of {total}</b> linked transaction(s)'
         f'{" — every transaction needs a verdict before the case can be resolved" if case["missing_verdicts"] else ""}</div>'
         f'<div class="airm-progress"><div style="width:{share * 100:.0f}%"></div></div>')
    tx, notes_tab, evidence, history = st.tabs([f"Transactions ({total})", f"Notes ({case['note_count']})",
                                                 f"Evidence ({case['attachment_count']})", "Timeline"])
    with tx:
        _transactions(me_id, case)
    with notes_tab:
        _notes(me_id, case_id)
    with evidence:
        _evidence(me_id, case_id)
    with history:
        _timeline(me_id, case_id)


def render() -> None:
    me = user()
    head, action = st.columns([5, 1], vertical_alignment="bottom")
    with head:
        page_header("Investigation Workspace", "Work cases end to end: assign, prioritise, gather evidence, and record verdicts.")
    if action.button("New case", type="primary", icon=":material/create_new_folder:", width="stretch"):
        create_case_dialog(me.id, [])
    _kpis(me.id)
    st.space("small")
    left, right = st.columns([1, 1.35], gap="medium")
    with left:
        focus = _case_list(me.id)
    with right, card("cs-file"):
        if focus:
            _case_file(me.id, focus)
        else:
            empty_state("folder_managed", "No case selected", "Select a case from the list, or create one from an alert.")
    note("Cases organise analyst work on transactions scored in this application. Verdicts are analyst judgements stored separately from "
         "model predictions; they are not verified ground truth and never retrain the model.", "Scope.")
