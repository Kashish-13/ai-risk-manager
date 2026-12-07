"""Transaction Explorer: every transaction scored in this workspace (not a bank ledger), with a detail drawer."""
from __future__ import annotations

import math

import streamlit as st

from services import repository as repo
from services.reports import to_csv_bytes
from services.settings import REVIEW_STATUSES, RISK_CATEGORIES
from ui.alert_panel import alert_detail
from ui.components import card, card_title, empty_state, local_time, page_header, panel, table_height, tone_table, utc_day_bounds
from ui.nav import go
from ui.state import user

PAGE_SIZES = (25, 50, 100)
FILTER_DEFAULTS = {"tx_search": "", "tx_categories": [], "tx_statuses": [], "tx_source": "All sources", "tx_sort": "Newest first"}
VERDICT_SHORT = {"Confirmed fraud": "Fraud", "Legitimate transaction": "Legitimate", "Inconclusive": "Inconclusive"}


def _clear_filters() -> None:
    for key, value in FILTER_DEFAULTS.items():
        st.session_state[key] = value
    st.session_state["tx_dates"] = ()
    st.session_state["tx_page"] = 1


def _close_drawer(table_key: str) -> None:
    st.session_state.pop(table_key, None)


def _selected_rows(table_key: str) -> list[int]:
    """Rows selected in a keyed st.dataframe, read before it renders (so the layout can make room for the drawer)."""
    state = st.session_state.get(table_key)
    if state is None:
        return []
    selection = state.get("selection") if hasattr(state, "get") else getattr(state, "selection", None)
    if selection is None:
        return []
    rows = selection.get("rows") if hasattr(selection, "get") else getattr(selection, "rows", None)
    return list(rows or [])


def _toolbar() -> dict:
    for key, value in FILTER_DEFAULTS.items():
        st.session_state.setdefault(key, value)
    a, b, c, d, e, f = st.columns([1.6, 1.15, 1.3, 1.0, 1.55, 1.15], vertical_alignment="bottom", gap="small")
    search = a.text_input("Search", placeholder="Transaction (AN-) or batch (BT-) ID", key="tx_search", label_visibility="collapsed",
                          help="Search by transaction or batch ID")
    categories = b.multiselect("Risk", RISK_CATEGORIES, key="tx_categories", placeholder="Any risk", label_visibility="collapsed",
                               format_func=str.title)
    statuses = c.multiselect("Status", REVIEW_STATUSES, key="tx_statuses", placeholder="Any status", label_visibility="collapsed")
    source = d.selectbox("Source", ["All sources", "Single", "Batch"], key="tx_source", label_visibility="collapsed")
    dates = e.date_input("Scored between", value=(), key="tx_dates", format="DD/MM/YYYY", label_visibility="collapsed",
                         help="Scored between (inclusive)")
    sort = f.selectbox("Sort", list(repo.ALERT_SORTS), key="tx_sort", label_visibility="collapsed")
    start, end = (dates[0], dates[-1]) if isinstance(dates, (list, tuple)) and dates else (None, None)
    lo, hi = utc_day_bounds(start, end)
    return dict(categories=categories or None, statuses=statuses or None, sources=None if source == "All sources" else [source.lower()],
                date_from=lo, date_to=hi, search=search or None, sort=sort)


def _pager(total: int) -> tuple[int, int]:
    size = st.session_state.get("tx_size", PAGE_SIZES[0])
    pages = max(1, math.ceil(total / size))
    page = min(max(1, st.session_state.get("tx_page", 1)), pages)
    st.session_state["tx_page"] = page
    return page, size


def _pager_controls(total: int, page: int, size: int) -> None:
    pages = max(1, math.ceil(total / size))
    info, size_col, prev_col, next_col = st.columns([5, 1.1, 0.55, 0.55], vertical_alignment="center", gap="small")
    first, last = (page - 1) * size + 1, min(page * size, total)
    info.markdown(f'<div class="airm-caption">Showing <b>{first:,}–{last:,}</b> of <b>{total:,}</b> · page {page} of {pages}</div>',
                  unsafe_allow_html=True)
    size_col.selectbox("Rows per page", PAGE_SIZES, key="tx_size", label_visibility="collapsed", format_func=lambda n: f"{n} / page",
                       on_change=lambda: st.session_state.update(tx_page=1))
    prev_col.button("", icon=":material/chevron_left:", key="tx-prev", disabled=page <= 1, width="stretch", help="Previous page",
                    on_click=lambda: st.session_state.update(tx_page=page - 1))
    next_col.button("", icon=":material/chevron_right:", key="tx-next", disabled=page >= pages, width="stretch", help="Next page",
                    on_click=lambda: st.session_state.update(tx_page=page + 1))


def _analyses(me_id: int) -> None:
    filters = _toolbar()
    frame = repo.list_analyses(me_id, **filters)
    total_all = len(repo.list_analyses(me_id, limit=None))
    if frame.empty:
        with card("tx-empty"):
            if total_all:
                empty_state("filter_alt_off", "No transactions match these filters", "Clear or widen the filters to see more results.")
                st.button("Clear filters", icon=":material/filter_alt_off:", on_click=_clear_filters, key="tx-clear-empty")
            else:
                empty_state("receipt_long", "No transactions scored yet",
                            "Transactions you analyze, and batch rows queued for review, appear here with their risk and review status.")
                if st.button("Analyze a transaction", type="primary", icon=":material/query_stats:"):
                    go("analyze")
        return

    page, size = _pager(len(frame))
    shown = frame.iloc[(page - 1) * size: page * size]
    table_key = f"tx_table_{page}_{size}_{hash(tuple(shown['id']))}"
    drawer = bool(_selected_rows(table_key))

    view = shown.assign(
        Scored=shown["created_at"].map(lambda v: local_time(v, "%d %b %Y, %H:%M")),
        Risk=shown["risk_category"].str.title(),
        Decision=shown["flagged"].map({True: "Flagged", False: "Below threshold"}),
        Verdict=shown["feedback_verdict"].map(VERDICT_SHORT).fillna("—"),
        Source=shown["source"].map({"single": "Single", "batch": "Batch"}),
    ).rename(columns={"id": "Transaction ID", "amount": "Amount", "risk_score": "Risk score", "review_status": "Status"})
    columns = (["Transaction ID", "Risk", "Risk score", "Amount", "Status"] if drawer else
               ["Transaction ID", "Scored", "Amount", "Risk score", "Risk", "Decision", "Status", "Verdict", "Source"])
    view = view[columns]

    left, right = st.columns([1.55, 1], gap="large") if drawer else (st.container(), None)
    with left:
        head, export = st.columns([4, 1.2], vertical_alignment="bottom")
        with head:
            card_title(f"{len(frame):,} transaction{'s' if len(frame) != 1 else ''}",
                       f"of {total_all:,} scored in this workspace · select a row for details")
        export.download_button("Export CSV", data=to_csv_bytes(frame.drop(columns=["top_factors", "user_id"], errors="ignore")),
                               file_name="transactions.csv", mime="text/csv", icon=":material/download:", width="stretch",
                               on_click=repo.log_export, args=(me_id, f"transactions_filtered ({len(frame)} rows)"),
                               help="All rows matching the filters, not only this page")
        event = st.dataframe(tone_table(view, risk=("Risk",), status=("Status",)), hide_index=True, on_select="rerun",
                             selection_mode="single-row", key=table_key, height=table_height(len(view), 640),
                             column_config={
                                 "Transaction ID": st.column_config.TextColumn(width=124),
                                 "Amount": st.column_config.NumberColumn(format="%.2f", help="Amount as provided; the source schema has no currency."),
                                 "Risk score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.1f",
                                                                               help="Fraud probability × 100 — a ranking signal, not a calibrated probability."),
                                 "Risk": st.column_config.TextColumn(width=84, help="Low 0–29.99 · Medium 30–59.99 · High 60–79.99 · Critical 80–100"),
                             })
        _pager_controls(len(frame), page, size)
    if event.selection.rows:
        selected = view.iloc[event.selection.rows[0]]["Transaction ID"]
        with right if right is not None else st.container(), panel("tx-drawer"):
            top, close = st.columns([5, 1], vertical_alignment="center")
            top.markdown('<div class="airm-card-sub" style="margin:0">Transaction details</div>', unsafe_allow_html=True)
            close.button("", icon=":material/close:", key="tx-close", type="tertiary", help="Close details",
                         on_click=_close_drawer, args=(table_key,))
            alert_detail(me_id, selected, key_prefix="tx")


def _batches(me_id: int) -> None:
    batches = repo.list_batches(me_id)
    if batches.empty:
        with card("tx-batches-empty"):
            empty_state("upload_file", "No batch runs yet", "Upload a CSV with Amount and V1–V28 to score many transactions at once.")
            if st.button("Go to Batch Analysis", type="primary", icon=":material/upload_file:"):
                go("batch")
        return
    view = batches.assign(created=batches["created_at"].map(local_time))[
        ["id", "created", "filename", "rows_received", "rows_scored", "rows_rejected", "flagged", "queued"]]
    card_title(f"{len(batches):,} batch run{'s' if len(batches) != 1 else ''}", "CSV files scored with the model · results hold Amount and model outputs only")
    st.dataframe(view, hide_index=True, column_config={
        "id": st.column_config.TextColumn("Batch ID", width=124), "created": "Scored", "filename": "File", "rows_received": "Rows",
        "rows_scored": "Scored rows", "rows_rejected": "Rejected", "flagged": "Flagged", "queued": "Queued for review"},
        height=table_height(len(view), 420))
    pick, dl = st.columns([3, 1], vertical_alignment="bottom")
    batch_id = pick.selectbox("Download results for", batches["id"], format_func=lambda b: f"{b} · {batches.set_index('id').loc[b, 'filename']}")
    dl.download_button("Download results", data=lambda: to_csv_bytes(repo.batch_results(me_id, batch_id)), file_name=f"{batch_id}_results.csv",
                       mime="text/csv", icon=":material/download:", width="stretch", on_click=repo.log_export,
                       args=(me_id, f"batch_results {batch_id}"))


def render() -> None:
    me = user()
    (analyze_col,) = page_header("Transaction Explorer", "Every transaction scored in this workspace — risk, model decision, review status, and verdict.",
                                 actions=[1.5])
    if analyze_col.button("Analyze transaction", type="primary", icon=":material/add:", width="stretch"):
        go("analyze")
    analyses, batches = st.tabs(["Transactions", "Batch runs"])
    with analyses:
        _analyses(me.id)
    with batches:
        _batches(me.id)
    st.markdown('<div class="airm-caption">IDs are generated by this application. No customer, merchant, or account data exists in the source '
                'schema, and V1–V28 inputs are never stored.</div>', unsafe_allow_html=True)
