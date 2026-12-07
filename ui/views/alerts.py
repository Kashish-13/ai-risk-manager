"""Alert Management: triage the transactions the model (or an analyst) raised for review."""
from __future__ import annotations

from datetime import datetime

import streamlit as st

from services import repository as repo
from services.reports import to_csv_bytes
from services.settings import REVIEW_STATUSES, RISK_CATEGORIES
from ui.alert_panel import alert_detail, create_case_dialog
from ui.components import card, card_title, empty_state, html, kpi_strip, kpi_tile, local_time, note, page_header, panel, table_height, tone_table
from ui.state import user
from ui.theme import palette

PRIORITY_LABELS = {"CRITICAL": "Critical", "HIGH": "High", "MEDIUM": "Medium", "LOW": "Low"}
DEFAULTS = {"al_statuses": ["Pending"], "al_priorities": [], "al_search": "", "al_score": (0.0, 100.0),
            "al_sort": "Highest risk first", "al_flagged": False}


def _apply(**state) -> None:
    for key, value in {**DEFAULTS, **state}.items():
        st.session_state[key] = value
    st.session_state["al_focus"] = None


def _kpis(me_id: int) -> None:
    counts = repo.alert_counts(me_id)
    p = palette()
    tiles = [
        ("pending", "Pending alerts", counts["Pending"], "Awaiting first review", None, dict(al_statuses=["Pending"])),
        ("critical", "Critical · pending", counts.get("Pending CRITICAL", 0), "Risk score 80–100", p["risk"]["CRITICAL"],
         dict(al_statuses=["Pending"], al_priorities=["CRITICAL"])),
        ("high", "High · pending", counts.get("Pending HIGH", 0), "Risk score 60–79.99", p["risk"]["HIGH"],
         dict(al_statuses=["Pending"], al_priorities=["HIGH"])),
        ("escalated", "Escalated", counts["Escalated"], "Linked to an investigation case", None, dict(al_statuses=["Escalated"])),
        ("reviewed", "Reviewed", counts["Reviewed"], "Checked, no case needed", None, dict(al_statuses=["Reviewed"])),
    ]
    for column, (key, label, value, note_text, color, state) in zip(kpi_strip("al", len(tiles)), tiles):
        with column:
            if kpi_tile(f"al-{key}", label, f"{value:,}", note_text, action="Show", color=color):
                _apply(**state)
                st.rerun()


def _filters() -> dict:
    for key, value in DEFAULTS.items():
        st.session_state.setdefault(key, value)
    a, b, c, d, e, f = st.columns([1.6, 1.3, 1.5, 1.25, 0.95, 0.5], vertical_alignment="bottom", gap="small")
    search = a.text_input("Search", placeholder="Alert, batch, or case ID", key="al_search", label_visibility="collapsed")
    priorities = b.multiselect("Priority", RISK_CATEGORIES, format_func=PRIORITY_LABELS.get, key="al_priorities", placeholder="Any priority",
                               label_visibility="collapsed")
    statuses = c.multiselect("Status", REVIEW_STATUSES, key="al_statuses", placeholder="Any status", label_visibility="collapsed")
    sort = d.selectbox("Sort by", list(repo.ALERT_SORTS), key="al_sort", label_visibility="collapsed")
    score_lo, score_hi = st.session_state["al_score"]
    extra = (score_lo, score_hi) != (0.0, 100.0) or st.session_state["al_flagged"]
    with e.popover("More · 1" if extra else "More", icon=":material/tune:", width="stretch"):
        score = st.slider("Risk score range", 0.0, 100.0, key="al_score", step=1.0, format="%.0f")
        flagged = st.toggle("Model-flagged only", key="al_flagged", help="Probability at or above the production decision threshold.")
    f.button("", icon=":material/filter_alt_off:", on_click=_apply, key="al-reset", help="Reset filters", width="stretch")
    return dict(search=search or None, categories=priorities or None, statuses=statuses or None, score_min=score[0], score_max=score[1],
                sort=sort, flagged_only=flagged)


def _queue(me_id: int, frame) -> tuple[str | None, list[str]]:
    focus = st.session_state.get("al_focus")
    with card("al-queue"):
        card_title(f"{len(frame):,} alert{'s' if len(frame) != 1 else ''}", "Select rows for bulk actions · the first selected row opens in the panel")
        if frame.empty:
            empty_state("notifications_off", "No alerts match these filters",
                        "Flagged and HIGH/CRITICAL transactions you score become Pending alerts automatically. Widen the filters to see "
                        "reviewed, escalated, or closed alerts.")
            return None, []
        view = frame.assign(
            Scored=frame["created_at"].map(lambda v: local_time(v, "%d %b, %H:%M")),
            Priority=frame["risk_category"].map(PRIORITY_LABELS),
            Case=frame["case_id"].fillna("—"),
            Verdict=frame["feedback_verdict"].map({"Confirmed fraud": "Fraud", "Legitimate transaction": "Legitimate",
                                                   "Inconclusive": "Inconclusive"}).fillna("—"),
            Decision=frame["flagged"].map({True: "Flagged", False: "—"}),
        ).rename(columns={"id": "Alert ID", "risk_score": "Score", "review_status": "Status", "amount": "Amount"})
        view = view[["Alert ID", "Priority", "Score", "Amount", "Status", "Case", "Verdict"]]
        event = st.dataframe(tone_table(view, risk=("Priority",), status=("Status",)), hide_index=True, on_select="rerun",
                             selection_mode="multi-row", key=f"al_table_{hash(tuple(frame['id']))}", height=table_height(len(view), 600),
                             column_config={
                                 "Alert ID": st.column_config.TextColumn(width=116),
                                 "Priority": st.column_config.TextColumn(width=70),
                                 "Score": st.column_config.NumberColumn(format="%.1f", width=58, help="Risk score 0–100"),
                                 "Amount": st.column_config.NumberColumn(format="%.2f", width=76),
                                 "Status": st.column_config.TextColumn(width=86),
                                 "Case": st.column_config.TextColumn(width=104),
                                 "Verdict": st.column_config.TextColumn(width=84),
                             })
        selected = [view.iloc[i]["Alert ID"] for i in event.selection.rows]
        if selected:
            if focus not in selected:
                focus = selected[0]
        elif focus not in set(frame["id"]):
            focus = frame.iloc[0]["id"]
        st.session_state["al_focus"] = focus
        _bulk_bar(me_id, frame, selected)
    return focus, selected


def _bulk_bar(me_id: int, frame, selected: list[str]) -> None:
    count = len(selected)
    label = f"<b>{count}</b> selected" if count else "No rows selected — bulk actions apply to selected rows"
    html(f'<div class="airm-bulk" style="margin-top:10px">{label}</div>')
    a, b, c = st.columns(3)
    if a.button(f"Mark reviewed ({count})", icon=":material/task_alt:", width="stretch", disabled=not count, key="al-bulk-review"):
        changed = repo.bulk_update_status(me_id, selected, "Reviewed")
        st.toast(f"{changed} alert(s) marked reviewed.", icon=":material/check_circle:")
        st.rerun()
    if b.button(f"Create case ({count})", icon=":material/create_new_folder:", width="stretch", disabled=not count, key="al-bulk-case"):
        create_case_dialog(me_id, selected)
    rows = frame[frame["id"].isin(selected)] if count else frame
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    c.download_button(f"Export {'selected' if count else 'view'} (CSV)", data=to_csv_bytes(repo.alerts_export(rows)),
                      file_name=f"alerts_{stamp}.csv", mime="text/csv", icon=":material/download:", width="stretch",
                      on_click=repo.log_export, args=(me_id, f"alerts_csv ({len(rows)} rows)"))


def render() -> None:
    me = user()
    page_header("Alert Management", "Triage transactions raised by the model: prioritise, review in bulk, and escalate to a case.")
    _kpis(me.id)
    st.space("small")
    filters = _filters()
    frame = repo.list_analyses(me.id, **filters)
    left, right = st.columns([1.3, 1], gap="large")
    with left:
        focus, _ = _queue(me.id, frame)
    with right, panel("al-detail"):
        if focus:
            alert_detail(me.id, focus, key_prefix="al")
        else:
            empty_state("notifications", "No alert selected", "Select an alert in the queue to see its details and take action.")
    note("Alerts are transactions scored in this application — never generated or simulated. Priority follows the risk band "
         "(LOW 0–29.99 · MEDIUM 30–59.99 · HIGH 60–79.99 · CRITICAL 80–100). Reviewing an alert does not approve or block any payment.",
         "Scope.")
