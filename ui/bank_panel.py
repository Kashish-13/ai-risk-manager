"""Bank transactions on the Analyze page: a sandbox bank connection and statement CSV import.

Everything here is kept apart from the fraud model. Imported rows live only in this browser session
(never in the database), are shown with "Not scored", and never reach `services.inference`.
The connection flow uses fictional sandbox institutions and never asks for bank credentials.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from html import escape

import pandas as pd
import streamlit as st

from services.banking import (MODEL_SCORING_NOTE, NOT_SCORED, TEMPLATE, ConsentError, ImportRecord, get_provider,
                              parse_statement, summarize)
from services.banking.providers import DATA_SCOPE, PURPOSE
from ui.components import Metric, card, card_title, empty_state, html, local_time, metric_strip, note, section, table_height

CONNECTION = "bk_connection"  # {"consent": Consent, "institution": Institution}
TRANSACTIONS = "bk_transactions"  # DataFrame of TRANSACTION_COLUMNS
HISTORY = "bk_history"  # list[ImportRecord], newest first
STEP = "bk_step"  # dialog step: choose, consent, done
PERIODS = {"Last 1 month": 1, "Last 3 months": 3, "Last 6 months": 6}


def _provider():
    return get_provider("sandbox")


def _record(record: ImportRecord) -> None:
    st.session_state.setdefault(HISTORY, []).insert(0, record)


def _add_transactions(frame: pd.DataFrame, source_prefix: str | None = None) -> None:
    current = st.session_state.get(TRANSACTIONS)
    if source_prefix and current is not None:  # replace an earlier import from the same source instead of duplicating it
        current = current[~current["Source"].str.startswith(source_prefix)]
    combined = frame if current is None or current.empty else pd.concat([current, frame], ignore_index=True)
    st.session_state[TRANSACTIONS] = combined.sort_values("Date", ascending=False, kind="stable").reset_index(drop=True)


# ---------- connect dialog ----------

def open_connect() -> None:
    st.session_state[STEP] = "choose"
    st.session_state.pop("bk_choice", None)
    _connect_dialog()


@st.dialog("Connect bank account", width="large")
def _connect_dialog() -> None:
    step = st.session_state.get(STEP, "choose")
    st.warning("**Sandbox demo.** These are fictional institutions with synthetic transactions. No real bank is contacted "
               "and no real account is connected.", icon=":material/science:")
    provider = _provider()
    institutions = {i.id: i for i in provider.institutions()}
    if step == "choose":
        st.markdown("**1 · Choose a sandbox institution**")
        choice = st.radio("Institution", list(institutions), format_func=lambda k: f"{institutions[k].name} — {institutions[k].kind}",
                          key="bk_choice", label_visibility="collapsed")
        st.caption("A licensed Account Aggregator integration can replace this sandbox later. You approve sharing in your "
                   "Account Aggregator app, so this app never sees your bank login.")
        if st.button("Continue", type="primary", icon=":material/arrow_forward:", key="bk-continue", disabled=choice is None):
            st.session_state["bk_institution"] = choice
            st.session_state[STEP] = "consent"
            st.rerun(scope="fragment")
    elif step == "consent":
        institution = institutions[st.session_state["bk_institution"]]
        st.markdown(f"**2 · Review consent — {escape(institution.name)}**")
        scope = "".join(f"<li>{escape(item)}</li>" for item in DATA_SCOPE)
        html(f'<div class="airm-note" style="display:block"><b>Purpose</b><br>{escape(PURPOSE)}<br><br><b>Data shared</b>'
             f'<ul style="margin:4px 0 8px">{scope}</ul><b>Frequency</b> One-time fetch &nbsp;·&nbsp; <b>Consent valid</b> 24 hours'
             '<br><b>Retention</b> This browser session only — not saved to the database; cleared when you sign out or disconnect.'
             '<br><b>Never requested</b> Passwords, OTPs, PINs, card numbers or any other banking credentials.</div>')
        period = st.segmented_control("Period", list(PERIODS), default="Last 3 months", key="bk_period")
        agreed = st.checkbox("I agree to share the data listed above for this purpose", key="bk_agree")
        back, go = st.columns([1, 2], gap="small")
        if back.button("Back", icon=":material/arrow_back:", width="stretch", key="bk-back"):
            st.session_state[STEP] = "choose"
            st.rerun(scope="fragment")
        if go.button("Approve and connect", type="primary", icon=":material/verified_user:", width="stretch", key="bk-approve",
                     disabled=not agreed or period is None):
            _connect(institution, PERIODS[period], agreed)
            st.rerun(scope="fragment")
    else:
        connection = st.session_state.get(CONNECTION)
        if not connection:
            st.error(st.session_state.get("bk_error", "The connection did not complete."))
        else:
            consent, institution = connection["consent"], connection["institution"]
            for text in (f"Consent approved for {institution.name}", f"Consent {consent.id} active until {local_time(consent.expires_at)}",
                         f"{connection['rows']} sandbox transactions imported into this session"):
                html(f'<div style="display:flex;gap:8px;align-items:center;margin:4px 0"><span class="airm-icon" '
                     f'style="color:var(--accent-ink)">check_circle</span>{escape(text)}</div>')
            st.caption(MODEL_SCORING_NOTE)
        if st.button("View imported transactions", type="primary", key="bk-done", icon=":material/table_view:"):
            st.rerun()


def _connect(institution, months: int, approved: bool) -> None:
    provider = _provider()
    try:
        consent = provider.request_consent(institution.id, months=months, approved=approved)
        frame = provider.fetch_transactions(consent)
    except (ConsentError, ValueError) as exc:
        st.session_state.pop(CONNECTION, None)
        st.session_state["bk_error"] = str(exc)
        _record(ImportRecord(f"IMP-{uuid.uuid4().hex[:6].upper()}", "Sandbox bank connection", institution.name,
                             datetime.now(timezone.utc), 0, 0, "Failed", True, messages=[str(exc)]))
    else:
        st.session_state[CONNECTION] = {"consent": consent, "institution": institution, "rows": len(frame)}
        _add_transactions(frame, source_prefix=institution.name)
        _record(ImportRecord(f"IMP-{uuid.uuid4().hex[:6].upper()}", "Sandbox bank connection", institution.name,
                             datetime.now(timezone.utc), len(frame), 0, "Imported", True, consent_id=consent.id))
    st.session_state[STEP] = "done"


def _disconnect() -> None:
    connection = st.session_state.pop(CONNECTION, None)
    if connection:
        revoked = _provider().revoke(connection["consent"])
        name = connection["institution"].name
        current = st.session_state.get(TRANSACTIONS)
        if current is not None:
            st.session_state[TRANSACTIONS] = current[~current["Source"].str.startswith(name)].reset_index(drop=True)
        _record(ImportRecord(f"IMP-{uuid.uuid4().hex[:6].upper()}", "Sandbox bank connection", name, datetime.now(timezone.utc),
                             0, 0, "Consent revoked", True, consent_id=revoked.id, messages=["Imported rows removed."]))


def _refresh() -> None:
    connection = st.session_state.get(CONNECTION)
    if not connection:
        return
    try:
        frame = _provider().fetch_transactions(connection["consent"])
    except ConsentError as exc:
        st.session_state["bk_refresh_error"] = str(exc)
        return
    _add_transactions(frame, source_prefix=connection["institution"].name)
    _record(ImportRecord(f"IMP-{uuid.uuid4().hex[:6].upper()}", "Sandbox bank connection", connection["institution"].name,
                         datetime.now(timezone.utc), len(frame), 0, "Refreshed", True, consent_id=connection["consent"].id))


def _clear() -> None:
    for key in (TRANSACTIONS, HISTORY, "bk_upload_result", "bk_last_upload"):
        st.session_state.pop(key, None)
    st.session_state["bk_upload_ver"] = st.session_state.get("bk_upload_ver", 0) + 1


# ---------- page section ----------

def render() -> None:
    section("Bank transactions", "Sandbox · not scored by the fraud model")
    left, right = st.columns([1, 1.15], gap="large")
    with left:
        _connection_card()
        _upload_card()
    with right:
        _preview_card()
        _history_card()


def _connection_card() -> None:
    connection = st.session_state.get(CONNECTION)
    with card("bk-connection"):
        card_title("Bank connection", "Consent-based and read-only. Demo institutions only.")
        if not connection:
            empty_state("account_balance", "No bank connected",
                        "Use Connect Bank Account at the top of the page to try the sandbox consent flow. "
                        "No passwords, OTPs or PINs are ever requested.")
            return
        consent, institution = connection["consent"], connection["institution"]
        html(f'<span class="airm-badge" style="background:var(--accent-soft);color:var(--accent-ink)"><i style="background:var(--accent)">'
             f'</i>Connected · Sandbox</span>&nbsp; <b>{escape(institution.name)}</b> — {escape(institution.kind)}')
        st.caption(f"Consent {consent.id} · data from {consent.period_from:%d %b %Y} to {consent.period_to:%d %b %Y} · "
                   f"valid until {local_time(consent.expires_at)} · one-time, session only")
        refresh, revoke = st.columns(2, gap="small")
        refresh.button("Refresh data", icon=":material/sync:", width="stretch", key="bk-refresh", on_click=_refresh)
        revoke.button("Disconnect", icon=":material/link_off:", width="stretch", key="bk-revoke", on_click=_disconnect,
                      help="Revokes the sandbox consent and removes its imported rows from this session.")
        if problem := st.session_state.pop("bk_refresh_error", None):
            st.error(problem)


def _upload_card() -> None:
    with card("bk-upload"):
        card_title("Import a bank statement (CSV)", "Alternative to connecting: Date, Description, and Amount or Debit/Credit columns")
        upload = st.file_uploader("Statement CSV", type=["csv"], key=f"bk_upload_{st.session_state.get('bk_upload_ver', 0)}",
                                  label_visibility="collapsed", max_upload_size=5)
        st.download_button("Download CSV template", TEMPLATE, file_name="statement_template.csv", mime="text/csv",
                           icon=":material/download:", key="bk-template")
        st.caption("Up to 5 MB and 10,000 rows. Long card or account numbers in descriptions are masked; columns that look like "
                   "credentials are ignored. Rows with problems are rejected and listed, never guessed.")
        if upload is None:
            return
        token = (upload.name, upload.size, getattr(upload, "file_id", None))
        if st.session_state.get("bk_last_upload") != token:  # parse each file once, not on every rerun
            st.session_state["bk_last_upload"] = token
            result = parse_statement(upload.getvalue(), upload.name)
            st.session_state["bk_upload_result"] = result
            if result.ok and not result.transactions.empty:
                _add_transactions(result.transactions, source_prefix=f"Statement CSV · {upload.name}")
            status = ("Failed" if not result.ok or result.transactions.empty else
                      "Imported with rejected rows" if len(result.rejected) else "Imported")
            _record(ImportRecord(f"IMP-{uuid.uuid4().hex[:6].upper()}", "Statement CSV", upload.name, datetime.now(timezone.utc),
                                 len(result.transactions), len(result.rejected), status, False,
                                 messages=result.problems + result.warnings))
        result = st.session_state.get("bk_upload_result")
        if result is None:
            return
        for problem in result.problems:
            st.error(problem, icon=":material/error:")
        for warning in result.warnings:
            st.warning(warning)
        if result.ok:
            if result.transactions.empty:
                st.error("No valid transactions were found in this file.", icon=":material/error:")
            else:
                st.success(f"Imported {len(result.transactions):,} transactions from {upload.name}.", icon=":material/check_circle:")
            if len(result.rejected):
                with st.expander(f"{len(result.rejected):,} rows rejected", icon=":material/report:"):
                    st.dataframe(result.rejected, hide_index=True, width="stretch", height=table_height(len(result.rejected), 280))


def _preview_card() -> None:
    frame = st.session_state.get(TRANSACTIONS)
    with card("bk-preview"):
        card_title("Imported transactions", "Descriptive view only — no fraud score is computed for these rows")
        if frame is None or frame.empty:
            empty_state("receipt_long", "No bank transactions imported",
                        "Connect a sandbox bank or upload a statement CSV. Imported rows stay in this session only.")
            return
        stats = summarize(frame)
        def total(value):
            return f"total {value:,.2f}" if value is not None else "mixed currencies"

        metric_strip([Metric("Transactions", f"{stats['count']:,}", f"{stats['first']:%d %b} – {stats['last']:%d %b}"),
                      Metric("Debits", f"{stats['debits']:,}", total(stats["debit_total"])),
                      Metric("Credits", f"{stats['credits']:,}", total(stats["credit_total"]))])
        view = frame.assign(**{"Model score": NOT_SCORED})
        st.dataframe(view, hide_index=True, width="stretch", height=table_height(len(view), 360),
                     column_order=["Date", "Direction", "Amount", "Model score", "Description", "Currency", "Balance", "Source", "Reference"],
                     column_config={"Date": st.column_config.DateColumn(format="DD MMM YYYY"),
                                    "Description": st.column_config.TextColumn(width="medium"),
                                    "Amount": st.column_config.NumberColumn(format="%.2f"),
                                    "Balance": st.column_config.NumberColumn(format="%.2f")})
        note(MODEL_SCORING_NOTE, "Why no risk score?")


def _history_card() -> None:
    history: list[ImportRecord] = st.session_state.get(HISTORY, [])
    with card("bk-history"):
        card_title("Import history", "This session only")
        if not history:
            st.caption("No imports yet.")
            return
        st.dataframe(pd.DataFrame([{"Time": local_time(r.created_at, "%H:%M:%S"), "Status": r.status, "Rows": r.rows,
                                    "Rejected": r.rejected, "Source": r.source, "Label": r.label,
                                    "Data": "Sandbox (synthetic)" if r.sandbox else "Uploaded file",
                                    "Details": "; ".join(r.messages)} for r in history]),
                     hide_index=True, width="stretch", height=table_height(len(history), 250))
        st.button("Clear imported data and history", icon=":material/delete_sweep:", key="bk-clear", on_click=_clear)
