"""Report Center: CSV and PDF exports built from stored application data and saved artifacts."""
from __future__ import annotations

from datetime import datetime

import streamlit as st

from services import audit
from services import cases as cs
from services import repository as repo
from services.analytics import evaluation_from_metrics
from services.reports import model_summary_frame, risk_summary_pdf, to_csv_bytes
from ui.components import card, empty_state, html, local_time, note, page_header, section
from ui.state import bundle, user


def _row(title: str, description: str, meta: str):
    text, action = st.columns([3, 1.1], vertical_alignment="center")
    text.markdown(f"**{title}**  \n<span style='color:var(--text-2);font-size:13px'>{description}</span>  \n"
                  f"<span style='color:var(--text-3);font-size:12px'>{meta}</span>", unsafe_allow_html=True)
    return action


def render() -> None:
    model, me = bundle(), user()
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    page_header("Reports", "Export your workspace data and the model's evaluation for review, audit, or sharing.")
    history = repo.list_analyses(me.id)
    cases = repo.investigation_export(me.id)
    batches = repo.list_batches(me.id)
    case_files = cs.cases_export(me.id)
    events = audit.list_events(me.id)
    evaluation = evaluation_from_metrics(model.test_metrics)

    section("Summary report")
    with card("rp-pdf"):
        action = _row("Risk summary report · PDF",
                      "Workspace activity, risk distribution, held-out model metrics, confusion matrix, analyst feedback, and investigation details.",
                      f"2 pages · {len(history):,} analyses · {len(cases):,} investigation cases")
        if action.button("Generate PDF", icon=":material/picture_as_pdf:", width="stretch", type="primary", key="rp_make_pdf"):
            with st.spinner("Building report…"):
                st.session_state["rp_pdf"] = risk_summary_pdf(
                    user_name=me.full_name, bundle=model, evaluation=evaluation, activity=repo.activity_frame(me.id),
                    cases=cases, feedback=repo.feedback_crosstab(me.id))
            repo.log_report_generated(me.id, "risk_summary_pdf")
        if pdf := st.session_state.get("rp_pdf"):
            st.download_button("Download risk_summary.pdf", data=pdf, file_name=f"risk_summary_{stamp}.pdf", mime="application/pdf",
                               icon=":material/download:", on_click=repo.log_export, args=(me.id, "risk_summary_pdf"))
            st.caption("Generated just now. Select Generate PDF again after new activity to refresh it.")

    section("Data exports · CSV")
    with card("rp-csv"):
        action = _row("Analysis history", "Every analysis in your workspace with probability, score, category, decision, status, and verdict.",
                      f"{len(history):,} rows")
        action.download_button("Download", data=to_csv_bytes(history.drop(columns=["top_factors", "user_id"], errors="ignore")),
                               file_name=f"analysis_history_{stamp}.csv", mime="text/csv", icon=":material/download:", width="stretch",
                               disabled=history.empty, key="rp_hist", on_click=repo.log_export, args=(me.id, "analysis_history"))
        html('<div class="airm-rule"></div>')
        action = _row("Alert review report", "Alerts that were queued, escalated, reviewed, or annotated — with status, case, verdict, and notes.",
                      f"{len(cases):,} alerts")
        action.download_button("Download", data=to_csv_bytes(cases), file_name=f"investigation_report_{stamp}.csv", mime="text/csv",
                               icon=":material/download:", width="stretch", disabled=cases.empty, key="rp_cases",
                               on_click=repo.log_export, args=(me.id, "investigation_report"))
        html('<div class="airm-rule"></div>')
        action = _row("Investigation cases", "Every case you own or are assigned: status, priority, owner, assignee, linked alerts, verdict progress, and dates.",
                      f"{len(case_files):,} cases")
        action.download_button("Download", data=to_csv_bytes(case_files), file_name=f"cases_{stamp}.csv", mime="text/csv",
                               icon=":material/download:", width="stretch", disabled=case_files.empty, key="rp_case_files",
                               on_click=repo.log_export, args=(me.id, "cases_csv"))
        html('<div class="airm-rule"></div>')
        action = _row("Audit trail", "Sign-ins, analyses, alert and case actions, exports, and settings changes visible to you.",
                      f"{len(events):,} events")
        action.download_button("Download", data=to_csv_bytes(events[["created_at", "user_name", "category", "action", "event_type", "record_type",
                                                                     "record_id", "detail"]]),
                               file_name=f"audit_trail_{stamp}.csv", mime="text/csv", icon=":material/download:", width="stretch",
                               disabled=events.empty, key="rp_audit", on_click=repo.log_export, args=(me.id, "audit_csv"))
        html('<div class="airm-rule"></div>')
        action = _row("Model performance summary", "Held-out metrics, confusion-matrix counts, threshold, dataset, and artifact fingerprint.",
                      "From saved evaluation artifacts")
        action.download_button("Download", data=to_csv_bytes(model_summary_frame(model, evaluation)),
                               file_name=f"model_performance_{stamp}.csv", mime="text/csv", icon=":material/download:", width="stretch",
                               key="rp_model", on_click=repo.log_export, args=(me.id, "model_performance"))
        html('<div class="airm-rule"></div>')
        action = _row("Batch results", "Scored rows for one batch run: Amount, probability, score, category, and decision.",
                      f"{len(batches):,} batch run(s)")
        if batches.empty:
            action.button("Download", disabled=True, width="stretch", key="rp_batch_none", help="No batch runs yet")
        else:
            pick = st.selectbox("Batch run", batches["id"], key="rp_batch",
                                format_func=lambda b: f"{b} · {batches.set_index('id').loc[b, 'filename']} · "
                                                      f"{local_time(batches.set_index('id').loc[b, 'created_at'])}")
            action.download_button("Download", data=to_csv_bytes(repo.batch_results(me.id, pick)), file_name=f"{pick}_results.csv",
                                   mime="text/csv", icon=":material/download:", width="stretch", key="rp_batch_dl",
                                   on_click=repo.log_export, args=(me.id, f"batch_results {pick}"))
    if history.empty and batches.empty:
        with card("rp-empty"):
            empty_state("description", "Workspace exports are empty",
                        "Analyze transactions or upload a batch to populate history, investigation, and batch exports.")
    note("Exports contain application-generated IDs, amounts, model outputs, statuses, and your notes. They contain no credentials, "
         "and V1–V28 inputs are never stored. Each download is recorded in the audit log.", "Contents.")
