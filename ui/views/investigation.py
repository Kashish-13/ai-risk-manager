"""Investigation Workspace: cases built from alerts, with assignment, priority, notes, evidence, verdicts, and a timeline."""
from __future__ import annotations

import json
from html import escape

import streamlit as st

from services import cases as cs
from services import repository as repo
from services.settings import ATTACHMENT_MAX_BYTES, ATTACHMENT_TYPES, CASE_PRIORITIES, CASE_STATUSES
from ui.alert_panel import alert_facts, analyst_options, create_case_dialog, factors, verdict_control
from ui.components import (card_title, empty_state, event_text, html, kpi_strip, kpi_tile, local_time, note, page_header, panel, risk_badge,
                           status_badge, table_height, timeline, tone_table)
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
    for column, (key, label, value, note_text, color, state) in zip(kpi_strip("cs", len(tiles)), tiles):
        with column:
            if kpi_tile(f"cs-{key}", label, f"{value:,}", note_text, action="Show", color=color):
                _apply(**state)
                st.rerun()


def _case_list(me_id: int) -> str | None:
    for key, value in DEFAULTS.items():
        st.session_state.setdefault(key, value)
    search_col, filter_col = st.columns([2.1, 1.3], vertical_alignment="bottom", gap="small")
    search = search_col.text_input("Search cases", placeholder="Case, title, or alert ID", key="cs_search", label_visibility="collapsed")
    active = len(st.session_state["cs_statuses"]) + len(st.session_state["cs_priorities"]) + (st.session_state["cs_assignee"] != "All cases")
    with filter_col.popover(f"Filters · {active}" if active else "Filters", icon=":material/tune:", width="stretch"):
        statuses = st.multiselect("Status", CASE_STATUSES, key="cs_statuses", placeholder="All statuses")
        priorities = st.multiselect("Priority", CASE_PRIORITIES, key="cs_priorities", placeholder="All priorities")
        assignee = st.selectbox("Assignee", list(ASSIGNEE_FILTERS), key="cs_assignee")
        st.button("Reset filters", type="tertiary", icon=":material/filter_alt_off:", on_click=_apply, key="cs-reset")
    frame = cs.list_cases(me_id, statuses=statuses or None, priorities=priorities or None, assignee=ASSIGNEE_FILTERS[assignee],
                          search=search or None)
    focus = st.session_state.get("cs_focus")
    html(f'<div class="airm-caption" style="margin:2px 0 6px">{len(frame):,} case{"s" if len(frame) != 1 else ""}'
         f'{" · filtered" if active or search else ""}</div>')
    if frame.empty:
        empty_state("folder_off", "No cases match", "Create a case from an alert, or with New case.")
        return focus
    # Fixed-width fields first; the title takes what is left and is fully visible in the case header.
    view = frame.rename(columns={"id": "Case", "title": "Title", "status": "Status", "priority": "Priority"})[["Case", "Priority", "Status", "Title"]]
    event = st.dataframe(tone_table(view, risk=("Priority",), status=("Status",)), hide_index=True, on_select="rerun", selection_mode="single-row",
                         height=table_height(len(view), 620), key=f"cs_table_{hash(tuple(frame['id']))}",
                         column_config={"Case": st.column_config.TextColumn(width=108), "Priority": st.column_config.TextColumn(width=64),
                                        "Status": st.column_config.TextColumn(width=96), "Title": st.column_config.TextColumn(width=160)})
    if event.selection.rows:
        focus = view.iloc[event.selection.rows[0]]["Case"]
    elif focus is None:
        focus = view.iloc[0]["Case"]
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


def _set_status(me_id: int, case_id: str, status: str) -> None:
    try:
        cs.update_case(me_id, case_id, status=status)
        st.toast(f"{case_id} is now {status}.", icon=":material/check_circle:")
    except cs.CaseError as exc:
        st.session_state["cs_error"] = str(exc)


def _actions(me_id: int, case: dict) -> None:
    """Right rail: status, priority, assignee, verdict progress, and resolution."""
    case_id = case["id"]
    card_title("Case actions")
    for field, label, options, current in (("status", "Case status", list(CASE_STATUSES), case["status"]),
                                           ("priority", "Case priority", list(CASE_PRIORITIES), case["priority"])):
        key = f"cs_{field}_{case_id}"
        st.session_state[key] = current  # the database is the source of truth; callbacks write before the rerun
        st.selectbox(label, options, key=key, on_change=_update, args=(me_id, case_id, field, key, current), format_func=str)
    order, labels = analyst_options(me_id)
    if case["assignee_id"] is not None and case["assignee_id"] not in order:
        order.append(case["assignee_id"])
        labels[case["assignee_id"]] = case["assignee_name"] or "Unknown analyst"
    key = f"cs_assignee_{case_id}"
    st.session_state[key] = case["assignee_id"]
    st.selectbox("Case assignee", order, format_func=labels.get, key=key, on_change=_update, args=(me_id, case_id, "assignee", key, case["assignee_id"]))

    total, done = int(case["alert_count"]), int(case["verdict_count"])
    share = done / total if total else 0
    html(f'<div style="margin-top:6px;font-size:12.5px;color:var(--text-2)">Verdicts <b style="color:var(--text)">{done} of {total}</b>'
         f'<span style="float:right;color:var(--text-3)">{share:.0%}</span></div><div class="airm-progress"><div style="width:{share * 100:.0f}%"></div></div>')
    resolved = case["status"] == "Resolved"
    if resolved:
        st.button("Reopen case", icon=":material/undo:", width="stretch", key=f"cs-reopen-{case_id}",
                  on_click=_set_status, args=(me_id, case_id, "Investigating"))
    else:
        missing = case["missing_verdicts"]
        st.button("Resolve case", type="primary", icon=":material/task_alt:", width="stretch", key=f"cs-resolve-{case_id}",
                  disabled=bool(missing) or not total, on_click=_set_status, args=(me_id, case_id, "Resolved"),
                  help="Every linked transaction needs an analyst verdict before the case can be resolved." if missing or not total else
                       "Close the case; verdicts stay on each transaction.")
        if case["status"] != "Escalated":
            st.button("Escalate", icon=":material/priority_high:", width="stretch", key=f"cs-escalate-{case_id}",
                      on_click=_set_status, args=(me_id, case_id, "Escalated"), help="Flag for senior review")
        if missing:
            html(f'<div class="airm-caption">Needs a verdict: {escape(", ".join(missing[:4]))}{" …" if len(missing) > 4 else ""}</div>')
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


def _case_header(case: dict) -> None:
    html(f'<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap"><span class="mono" style="font-size:12.5px;color:var(--text-3)">'
         f'{escape(case["id"])}</span>{status_badge(case["status"])}{status_badge(case["priority"], "Priority")}</div>'
         f'<div style="font-size:19px;font-weight:650;margin:6px 0 0;color:var(--text);letter-spacing:-.012em">{escape(case["title"])}</div>'
         f'<div class="airm-meta"><span>Owner <b>{escape(case["owner_name"])}</b></span>'
         f'<span>Assignee <b>{escape(case["assignee_name"] or "Unassigned")}</b></span>'
         f'<span>Opened <b>{local_time(case["created_at"])}</b></span><span>Updated <b>{local_time(case["updated_at"])}</b></span>'
         + (f'<span>Resolved <b>{local_time(case["resolved_at"])}</b></span>' if case["resolved_at"] else "") + '</div>')
    if case["description"]:
        html(f'<div style="font-size:13.5px;color:var(--text-2);margin:8px 0 2px;white-space:pre-wrap;line-height:1.55">{escape(case["description"])}</div>')


def _case_body(me_id: int, case: dict) -> None:
    case_id = case["id"]
    tx, notes_tab, evidence, history = st.tabs([f"Transactions ({int(case['alert_count'])})", f"Notes ({case['note_count']})",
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
    (new_col,) = page_header("Investigation Workspace", "Work cases end to end: prioritise, assign, gather evidence, record verdicts, and resolve.",
                             actions=[1.2])
    if new_col.button("New case", type="primary", icon=":material/add:", width="stretch"):
        create_case_dialog(me.id, [])
    _kpis(me.id)
    left, center, right = st.columns([1.55, 1.7, 0.9], gap="medium")
    with left:
        focus = _case_list(me.id)
    case = None
    if focus:
        try:
            case = cs.get_case(me.id, focus)
        except repo.RecordNotFound:
            case = None
    if case is None:
        with center:
            empty_state("folder_managed", f"{focus} was not found" if focus else "No case selected",
                        "It may have been deleted, or it is not assigned to you." if focus else "Select a case from the list, or create one from an alert.")
        return
    with center:
        _case_header(case)
        _case_body(me.id, case)
    with right, panel("cs-actions"):
        _actions(me.id, case)
    note("Cases organise analyst work on transactions scored in this application. Verdicts are analyst judgements stored separately from "
         "model predictions; they are not verified ground truth and never retrain the model.", "Scope.")
