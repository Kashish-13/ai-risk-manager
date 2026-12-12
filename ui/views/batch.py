"""Batch CSV scoring through the saved pipeline."""
from __future__ import annotations

import hashlib

import pandas as pd
import streamlit as st

from services import repository as repo
from services.batch import BatchFileError, read_csv_bytes, validate_batch
from services.demo import demo_batch
from services.inference import explain_rows, score_frame
from services.reports import to_csv_bytes
from services.settings import BATCH_CHUNK_ROWS, BATCH_EXPLAIN_LIMIT, BATCH_MAX_ROWS, RISK_CATEGORIES
from ui import charts
from ui.components import (Metric, card, card_title, empty_state, html, local_time, metric_strip, note, page_header, section, table_height,
                           tone_table)
from ui.nav import open_alerts
from ui.state import bundle, user


def _template_bytes(columns: list[str]) -> bytes:
    return (",".join(columns) + "\n").encode("utf-8")


def _sample_bytes(model) -> bytes:
    rows = [model.demos[key]["features"] for key in ("low_risk", "high_risk")]
    return to_csv_bytes(pd.DataFrame(rows)[model.raw_columns])


DEMO_FILENAME = "demo_heldout_rows.csv"


def _use_demo() -> None:
    st.session_state["bt_demo"] = True
    st.session_state.pop("bt_hash", None)
    st.session_state.pop("bt_result", None)


def _clear_demo() -> None:
    st.session_state.pop("bt_demo", None)
    st.session_state.pop("bt_result", None)
    st.session_state.pop("bt_hash", None)


def _upload_card(model) -> tuple[bytes, str] | None:
    demo = demo_batch(model)
    left, right = st.columns([1.6, 1], gap="large")
    with left, card("bt-upload"):
        card_title("Upload transactions", f"CSV with columns Amount and V1–V28 · up to {BATCH_MAX_ROWS:,} rows · 50 MB")
        upload = st.file_uploader("CSV file", type=["csv"], label_visibility="collapsed", key="bt_file")
        t1, t2, _ = st.columns([1, 1.25, 1.4])
        t1.download_button("CSV template", data=_template_bytes(model.raw_columns), file_name="batch_template.csv",
                           mime="text/csv", icon=":material/download:", width="stretch")
        t2.download_button("Sample file (2 rows)", data=_sample_bytes(model), file_name="batch_sample_heldout.csv",
                           mime="text/csv", icon=":material/download:", width="stretch",
                           help="Two real held-out test rows saved after evaluation (labels removed). For trying the workflow only.")
        st.caption("Extra columns are ignored. Invalid rows are rejected and listed — nothing is filled in.")
    with right, card("bt-demo"):
        card_title("Demo mode", "No CSV at hand? Score a prepared batch")
        if demo is None:
            st.caption("The demo batch is not available for this model. Run `python scripts/build_demo_transactions.py` to create it.")
        else:
            data, description = demo
            rows = data.count(b"\n") - 1
            html('<div style="display:flex;flex-wrap:wrap;gap:8px;margin:2px 0 6px">'
                 f'<span class="airm-badge neutral">{rows:,} held-out rows</span><span class="airm-badge neutral">Labels removed</span>'
                 '<span class="airm-badge neutral">Fraud over-represented</span></div>')
            st.caption(description)
            st.button("Score demo batch", type="primary", icon=":material/play_arrow:", width="stretch", on_click=_use_demo,
                      disabled=upload is not None, help="Remove the uploaded file first" if upload is not None else None)
            st.download_button("Download demo CSV", data=data, file_name=DEMO_FILENAME, mime="text/csv", icon=":material/download:",
                               type="tertiary")
    if upload is not None:
        st.session_state.pop("bt_demo", None)
        return upload.getvalue(), upload.name
    if st.session_state.get("bt_demo") and demo is not None:
        return demo[0], DEMO_FILENAME
    return None


def _score(model, data: bytes, filename: str) -> None:
    try:
        validation = validate_batch(read_csv_bytes(data, BATCH_MAX_ROWS), model.raw_columns)
    except BatchFileError as exc:
        st.session_state["bt_result"] = {"error": str(exc), "filename": filename}
        return
    valid = validation.valid
    parts = []
    if len(valid):
        progress = st.progress(0.0, text="Scoring transactions…")
        for start in range(0, len(valid), BATCH_CHUNK_ROWS):
            chunk = valid.iloc[start:start + BATCH_CHUNK_ROWS]
            parts.append(score_frame(model, chunk))
            done = min(start + BATCH_CHUNK_ROWS, len(valid))
            progress.progress(done / len(valid), text=f"Scored {done:,} of {len(valid):,} transactions")
        progress.empty()
    scored = pd.concat(parts) if parts else pd.DataFrame(columns=["probability", "risk_score", "risk_category", "flagged"])
    batch_id = queued = None
    if len(scored):
        stored = scored.assign(amount=valid["Amount"])
        factors = {}
        if user().pref_queue_batch_high:
            # Explain the rows that become alerts, so analysts see "why" without the inputs being stored.
            queued_rows = stored[stored["flagged"] | stored["risk_category"].isin(["HIGH", "CRITICAL"])].index[:BATCH_EXPLAIN_LIMIT]
            factors = {int(i): e.factors for i, e in explain_rows(model, valid.loc[queued_rows]).items()}
        batch_id, queued = repo.save_batch(user().id, filename, stored, validation.rows_received, len(validation.rejected),
                                           user().pref_queue_batch_high, threshold=model.threshold,
                                           model_name=model.model_name, fingerprint=model.fingerprint, factors=factors)
    enriched = valid.copy()
    enriched.insert(0, "row", enriched.index)
    enriched = enriched.join(scored.assign(model_decision=scored["flagged"].map({True: "Flagged", False: "Below threshold"}))
                             .drop(columns=["flagged"]) if len(scored) else scored)
    st.session_state["bt_result"] = {
        "filename": filename, "batch_id": batch_id, "queued": queued, "validation": validation, "enriched": enriched,
        "scored": scored, "queue_enabled": user().pref_queue_batch_high,
    }


def _results(model) -> None:
    result = st.session_state.get("bt_result")
    if not result:
        return
    if "error" in result:
        st.error(f"{result['filename']}: {result['error']}", icon=":material/error:")
        return
    validation, enriched, scored = result["validation"], result["enriched"], result["scored"]
    section("Results", f"{result['filename']}" + (f" · {result['batch_id']}" if result["batch_id"] else ""))
    flagged = int(scored["flagged"].sum()) if len(scored) else 0
    counts = scored["risk_category"].value_counts() if len(scored) else pd.Series(dtype=int)
    metric_strip([
        Metric("Rows received", f"{validation.rows_received:,}", f"{len(validation.ignored_columns)} extra column(s) ignored"),
        Metric("Scored", f"{len(scored):,}", f"{len(validation.rejected):,} rejected"),
        Metric("Flagged by model", f"{flagged:,}", f"Probability ≥ {model.threshold:.4f}"),
        Metric("High risk", f"{int(counts.get('HIGH', 0)):,}", "Score 60–79.99"),
        Metric("Critical risk", f"{int(counts.get('CRITICAL', 0)):,}", "Score 80–100"),
    ])
    if result["batch_id"]:
        if result["queue_enabled"]:
            st.success(f"Saved as {result['batch_id']}. {result['queued']:,} flagged or high-risk row(s) added to the review queue.",
                       icon=":material/check_circle:")
        else:
            st.success(f"Saved as {result['batch_id']}. Auto-queueing is off in Settings, so no rows were added to the review queue.",
                       icon=":material/check_circle:")
    if not validation.rejected.empty:
        with st.expander(f"{len(validation.rejected):,} rejected row(s) — not scored"):
            st.dataframe(validation.rejected.rename(columns={"row": "Data row", "reason": "Reason"}), hide_index=True,
                         height=table_height(len(validation.rejected), 360))
    if scored.empty:
        st.warning("No valid rows to score. Fix the rejected rows and upload again.")
        return

    left, right = st.columns([1, 1.4], gap="medium")
    with left, card("bt-dist"):
        card_title("Risk distribution", f"{len(scored):,} scored rows")
        charts.show(charts.risk_distribution(counts.to_dict(), height=250), key="bt_dist")
    with right, card("bt-hist"):
        card_title("Risk score distribution", "5-point bins")
        charts.show(charts.score_histogram(scored["risk_score"], model.threshold_score, height=250), key="bt_hist")

    with card("bt-table"):
        head, dl = st.columns([3, 1], vertical_alignment="center")
        with head:
            card_title("Scored transactions", "Filter by risk to focus on what needs review")
        dl.download_button("Download enriched CSV", data=to_csv_bytes(enriched), file_name=f"{result['batch_id'] or 'batch'}_scored.csv",
                           mime="text/csv", icon=":material/download:", width="stretch", type="primary",
                           on_click=repo.log_export, args=(user().id, f"batch_enriched {result['batch_id']}"))
        pick = st.pills("Risk filter", list(RISK_CATEGORIES), selection_mode="multi", default=["HIGH", "CRITICAL"], key="bt_filter",
                        label_visibility="collapsed")
        shown = enriched[enriched["risk_category"].isin(pick or RISK_CATEGORIES)].sort_values("risk_score", ascending=False)
        st.caption(f"Showing {len(shown):,} of {len(enriched):,} rows, highest risk first" + (" (first 1,000)" if len(shown) > 1000 else ""))
        if shown.empty:
            empty_state("check_circle", "No rows in the selected risk bands", "Choose other bands above to see more rows.")
        else:
            table = shown.head(1000)[["row", "Amount", "probability", "risk_score", "risk_category", "model_decision"]]
            table = table.assign(risk_category=table["risk_category"].str.title())
            st.dataframe(tone_table(table, risk=("risk_category",)), hide_index=True,
                         column_config={
                             "row": st.column_config.NumberColumn("Data row", format="%d"),
                             "Amount": st.column_config.NumberColumn("Amount", format="%.2f"),
                             "probability": st.column_config.NumberColumn("Fraud probability", format="%.6f"),
                             "risk_score": st.column_config.ProgressColumn("Risk score", min_value=0, max_value=100, format="%.1f"),
                             "risk_category": "Risk", "model_decision": "Model decision"},
                         height=table_height(len(shown.head(1000)), 460))
        if result["queued"]:
            if st.button("Review queued rows in the alert queue", icon=":material/notifications_active:"):
                open_alerts(statuses=None, search=result["batch_id"])


def _history(me_id: int) -> None:
    batches = repo.list_batches(me_id)
    section("Previous batch runs", "Stored results hold Amount and model outputs only")
    with card("bt-history"):
        if batches.empty:
            empty_state("history", "No batch runs yet", "Each scored file is saved here with its counts and a downloadable result.")
            return
        view = batches.assign(created=batches["created_at"].map(local_time))[
            ["id", "created", "filename", "rows_received", "rows_scored", "rows_rejected", "flagged", "queued"]]
        st.dataframe(view, hide_index=True, height=table_height(len(view), 320), column_config={
            "id": st.column_config.TextColumn("Batch ID", width=124), "created": "Scored", "filename": "File", "rows_received": "Rows",
            "rows_scored": "Scored rows", "rows_rejected": "Rejected", "flagged": "Flagged", "queued": "Added to queue"})
        names = batches.set_index("id")["filename"].to_dict()
        pick, dl = st.columns([3, 1], vertical_alignment="bottom")
        batch_id = pick.selectbox("Download results for", batches["id"], format_func=lambda b: f"{b} · {names[b]}", key="bt_hist_pick")
        dl.download_button("Download results", data=lambda: to_csv_bytes(repo.batch_results(me_id, batch_id)), file_name=f"{batch_id}_results.csv",
                           mime="text/csv", icon=":material/download:", width="stretch", on_click=repo.log_export,
                           args=(me_id, f"batch_results {batch_id}"))


def render() -> None:
    model = bundle()
    page_header("Batch Analysis", "Score thousands of transactions in one upload, surface the suspicious ones, and download the results.",
                icon="upload_file", eyebrow="Bulk scoring", steps=(0, 1, 3))
    upload = _upload_card(model)
    if upload is None:
        st.session_state.pop("bt_result", None)
        st.session_state.pop("bt_hash", None)
        with card("bt-empty"):
            empty_state("upload_file", "Upload a CSV or score the demo batch",
                        "Required columns: Amount, V1–V28. The file is validated before anything is scored.")
    else:
        data, filename = upload
        digest = hashlib.sha256(data).hexdigest()
        if st.session_state.get("bt_hash") != digest:
            st.session_state.pop("bt_result", None)
            with card("bt-ready"):
                info, action, cancel = st.columns([3, 1, 0.6], vertical_alignment="center")
                info.markdown(f"**{filename}** · {len(data) / 1024:,.1f} KB ready for validation and scoring."
                              + (" Real held-out test rows — demo data, not live activity." if filename == DEMO_FILENAME else ""))
                if action.button("Validate and score", type="primary", icon=":material/play_arrow:", width="stretch"):
                    with st.spinner("Validating file…"):
                        _score(model, data, filename)
                    st.session_state["bt_hash"] = digest
                    st.rerun()
                if filename == DEMO_FILENAME:
                    cancel.button("Cancel", width="stretch", on_click=_clear_demo, key="bt-cancel-demo")
        _results(model)
    _history(user().id)
    note("Only Amount and model outputs are stored for each batch. V1–V28 inputs stay in memory for this session and are "
         "included in the enriched CSV you download.", "Data retention.")
