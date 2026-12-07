"""Transactions: the application's analysis history and batch runs (not a bank ledger)."""
from __future__ import annotations

import streamlit as st

from services import repository as repo
from services.reports import to_csv_bytes
from services.settings import REVIEW_STATUSES, RISK_CATEGORIES
from ui.components import (table_height, ANALYSIS_COLUMN_CONFIG, analysis_table_view, card, card_title, empty_state, local_time, page_header,
                           utc_day_bounds)
from ui.nav import go
from ui.state import user


def _analyses_tab(user_id: int) -> None:
    f1, f2, f3, f4, f5 = st.columns([1.4, 1.5, 1.6, 1, 1.5])
    search = f1.text_input("Search ID", placeholder="AN-… or BT-…", key="tx_search")
    categories = f2.multiselect("Risk", RISK_CATEGORIES, key="tx_categories")
    statuses = f3.multiselect("Status", REVIEW_STATUSES, key="tx_statuses")
    source = f4.selectbox("Source", ["All", "Single", "Batch"], key="tx_source")
    dates = f5.date_input("Date range", value=(), key="tx_dates", format="DD/MM/YYYY")
    start, end = (dates[0], dates[-1]) if isinstance(dates, (list, tuple)) and dates else (None, None)
    lo, hi = utc_day_bounds(start, end)
    frame = repo.list_analyses(user_id, categories=categories or None, statuses=statuses or None,
                               sources=None if source == "All" else [source.lower()], date_from=lo, date_to=hi,
                               search=search or None)
    with card("tx-table"):
        total = len(repo.list_analyses(user_id, limit=None))
        head, action = st.columns([3, 1], vertical_alignment="center")
        with head:
            card_title("Analysis history", f"{len(frame):,} of {total:,} analyses · select a row to open it")
        action.download_button("Export CSV", data=to_csv_bytes(frame.drop(columns=["top_factors", "user_id"], errors="ignore")),
                               file_name="analysis_history.csv", mime="text/csv", icon=":material/download:", width="stretch",
                               disabled=frame.empty, on_click=repo.log_export, args=(user_id, "analysis_history_filtered"))
        if frame.empty:
            if total:
                empty_state("filter_alt_off", "No analyses match these filters", "Clear or widen the filters to see more results.")
            else:
                empty_state("receipt_long", "No analyses yet", "Analyses you run, and high-risk batch rows you queue, are listed here.")
                if st.button("Analyze a transaction", type="primary", icon=":material/query_stats:"):
                    go("analyze")
            return
        view = analysis_table_view(frame)
        event = st.dataframe(view, hide_index=True, column_config=ANALYSIS_COLUMN_CONFIG, on_select="rerun",
                             selection_mode="single-row", key="tx_table", height=table_height(len(view), 560))
        if event.selection.rows:
            selected = view.iloc[event.selection.rows[0]]["Analysis ID"]
            if st.button(f"Open {selected} in Investigation Center", type="primary", icon=":material/policy:"):
                go("investigation", inv_selected=selected, inv_search="", inv_statuses=[], inv_categories=[])
        st.caption("This is the application's own analysis history. IDs are generated here; no customer, merchant, or account data is stored.")


def _batches_tab(user_id: int) -> None:
    batches = repo.list_batches(user_id)
    with card("tx-batches"):
        card_title("Batch runs", "CSV files scored with the model. Stored results contain Amount and model outputs only.")
        if batches.empty:
            empty_state("upload_file", "No batch runs yet", "Upload a CSV with Amount and V1–V28 to score many transactions at once.")
            if st.button("Go to Batch Analysis", type="primary", icon=":material/upload_file:"):
                go("batch")
            return
        view = batches.assign(created=batches["created_at"].map(local_time))[
            ["id", "created", "filename", "rows_received", "rows_scored", "rows_rejected", "flagged", "queued"]]
        st.dataframe(view, hide_index=True, column_config={
            "id": "Batch ID", "created": "Created", "filename": "File", "rows_received": "Rows received",
            "rows_scored": "Scored", "rows_rejected": "Rejected", "flagged": "Flagged", "queued": "Queued for review"},
            height=table_height(len(view), 420))
        pick, dl = st.columns([2, 1], vertical_alignment="bottom")
        batch_id = pick.selectbox("Download results for", batches["id"], format_func=lambda b: f"{b} · {batches.set_index('id').loc[b, 'filename']}")
        results = repo.batch_results(user_id, batch_id)
        dl.download_button("Download results CSV", data=to_csv_bytes(results), file_name=f"{batch_id}_results.csv", mime="text/csv",
                           icon=":material/download:", width="stretch", on_click=repo.log_export, args=(user_id, f"batch_results {batch_id}"))


def render() -> None:
    me = user()
    page_header("Transactions", "Every transaction scored in this workspace, with its risk, decision, and review status.")
    analyses, batches = st.tabs(["Analyses", "Batch runs"])
    with analyses:
        _analyses_tab(me.id)
    with batches:
        _batches_tab(me.id)
