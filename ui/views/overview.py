"""Dashboard: the product's front door and the fraud picture for this workspace.

Every figure is real. Live figures come only from transactions scored in this application; the
model's held-out evaluation is labelled as such and never mixed into live activity. The hero
visual is a product preview drawn from those same real values, not a mock-up with invented data.
"""
from __future__ import annotations

from datetime import datetime
from html import escape

import pandas as pd
import streamlit as st

from services import audit
from services import cases as cs
from services import repository as repo
from services.analytics import evaluation_from_metrics
from services.db import utc_offset
from services.reports import risk_summary_pdf, to_csv_bytes
from services.settings import RISK_CATEGORIES
from ui import charts
from ui.components import card, card_title, empty_state, html, local_time, note, pct, section, table_height, tone_table
from ui.nav import go, open_alerts
from ui.state import bundle, user
from ui.theme import palette

PERIODS = {"7D": 7, "30D": 30, "90D": 90, "All": None}
PERIOD_TEXT = {"7D": "last 7 days", "30D": "last 30 days", "90D": "last 90 days", "All": "all time"}
ACTIVE = ["Open", "Investigating", "Escalated"]


def _greeting(name: str) -> str:
    hour = datetime.now().hour
    part = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
    return f"Good {part}, {name.split()[0]}"


def _top_drivers(model, count: int = 3) -> list[tuple[str, float]]:
    features = pd.DataFrame(model.importance.get("features", []))
    if features.empty:
        return []
    features["feature"] = features["feature"].astype(str).str.split("__", n=1).str[-1]
    top = features.sort_values("importance", ascending=False).head(count)
    peak = float(top["importance"].max()) or 1.0
    return [(str(r.feature), float(r.importance) / peak) for r in top.itertuples()]


# ---------- 1. Hero ----------

def _hero_visual(model, ev, activity, pending: int, critical: int) -> str:
    p = palette()
    counts = activity["risk_category"].value_counts().to_dict() if len(activity) else {}
    total = sum(counts.values())
    bars = "".join(
        f'<div class="bar"><span>{c.title()}</span><div class="track"><div class="fill" style="width:{(counts.get(c, 0) / total * 100) if total else 0:.1f}%;'
        f'background:{p["risk"][c]}"></div></div><b>{counts.get(c, 0):,}</b></div>' for c in RISK_CATEGORIES)
    drivers = "".join(f'<div class="drv"><span>{escape(name)}</span><div class="track"><div class="fill" style="width:{share * 100:.0f}%"></div></div></div>'
                      for name, share in _top_drivers(model))
    return f"""
<div class="airm-hv" role="img" aria-label="Product preview built from this workspace's real figures">
  <div class="glass main">
    <div class="hv-head"><b>Fraud intelligence</b><span class="live"><i></i>This workspace</span></div>
    <div class="hv-body">
      <div class="ring" style="--pct:{ev.recall * 100:.1f}%"><div><b>{ev.recall * 100:.1f}%</b><span>fraud caught<br>on held-out test</span></div></div>
      <div class="bars"><div class="bars-title">Risk mix · {total:,} scored</div>{bars}</div>
    </div>
  </div>
  <div class="glass float-a"><div class="ico airm-icon">notifications_active</div><div><b>{pending:,} pending</b><span>{critical:,} critical alerts</span></div></div>
  <div class="glass float-b"><div class="t">Top model drivers</div>{drivers or '<div class="drv"><span>—</span></div>'}</div>
</div>"""


def _hero(me, model, ev, activity, pending: int, critical: int) -> None:
    with st.container(key="hero"):
        left, right = st.columns([1.1, 1], gap="large", vertical_alignment="center")
        with left:
            html(f'<div class="airm-hero"><span class="chip"><i></i>Dashboard · {escape(_greeting(me.full_name))}</span>'
                 '<h1>See Fraud <em>Before</em><br>It Happens.</h1>'
                 '<p>Score every transaction with a trained XGBoost model, see exactly why it looks risky, '
                 'and take suspicious activity from alert to resolution.</p></div>')
            a, b = st.columns(2, gap="small")
            # keys must not start with "hero": the hero container's CSS matches the st-key-hero prefix
            if a.button("Analyze Transaction", type="primary", icon=":material/query_stats:", width="stretch", key="ov-cta-analyze"):
                go("analyze")
            if b.button("Score the demo batch", icon=":material/upload_file:", width="stretch", key="ov-cta-batch"):
                go("batch", bt_demo=True)
            html('<div class="airm-hero-trust">'
                 f'<span><span class="airm-icon">verified</span>Held-out PR-AUC <b>{pct(ev.pr_auc, 1)}</b></span>'
                 '<span><span class="airm-icon">account_tree</span><b>TreeSHAP</b> explanations</span>'
                 f'<span><span class="airm-icon">fingerprint</span>Model <b>{escape(model.fingerprint)}</b></span></div>')
        with right:
            html(_hero_visual(model, ev, activity, pending, critical))


# ---------- toolbar: period, report, exports ----------

def _toolbar(me, model, activity, period: str) -> None:
    with st.container(key="ovtools"):
        title, period_col, report_col, export_col = st.columns([3.2, 2.2, 1.5, 1.0], vertical_alignment="center", gap="small")
    with title:
        section("Workspace overview", PERIOD_TEXT[period].capitalize())
    period_col.segmented_control("Period", list(PERIODS), default="30D", key="ov_period", label_visibility="collapsed", width="stretch")
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    evaluation = evaluation_from_metrics(model.test_metrics)

    def summary_pdf() -> bytes:
        return risk_summary_pdf(user_name=me.full_name, bundle=model, evaluation=evaluation, activity=repo.activity_frame(me.id),
                                cases=repo.investigation_export(me.id), feedback=repo.feedback_crosstab(me.id))

    report_col.download_button("Summary report", data=summary_pdf, file_name=f"fraud_analysis_summary_{stamp}.pdf", mime="application/pdf",
                               icon=":material/picture_as_pdf:", width="stretch", type="primary", on_click=repo.log_report_generated,
                               args=(me.id, "risk_summary_pdf"),
                               help="PDF: workspace activity, risk mix, held-out model metrics, analyst feedback, and investigations")
    with export_col.popover("Export", icon=":material/download:", width="stretch"):
        st.caption("CSV exports · each download is recorded in the audit trail")
        history = lambda: to_csv_bytes(repo.list_analyses(me.id).drop(columns=["top_factors", "user_id"], errors="ignore"))  # noqa: E731
        st.download_button("Analysis history", data=history, file_name=f"analysis_history_{stamp}.csv", mime="text/csv", width="stretch",
                           icon=":material/receipt_long:", on_click=repo.log_export, args=(me.id, "analysis_history"))
        st.download_button("Alert review report", data=lambda: to_csv_bytes(repo.investigation_export(me.id)),
                           file_name=f"alert_review_{stamp}.csv", mime="text/csv", width="stretch", icon=":material/notifications:",
                           on_click=repo.log_export, args=(me.id, "investigation_report"))
        st.download_button("Investigation cases", data=lambda: to_csv_bytes(cs.cases_export(me.id)), file_name=f"cases_{stamp}.csv",
                           mime="text/csv", width="stretch", icon=":material/folder_managed:", on_click=repo.log_export, args=(me.id, "cases_csv"))
        audit_cols = ["created_at", "user_name", "category", "action", "event_type", "record_type", "record_id", "detail"]
        st.download_button("Audit trail", data=lambda: to_csv_bytes(audit.list_events(me.id)[audit_cols]), file_name=f"audit_trail_{stamp}.csv",
                           mime="text/csv", width="stretch", icon=":material/history:", on_click=repo.log_export, args=(me.id, "audit_csv"))
        st.download_button(f"Scored activity · {PERIOD_TEXT[period]}",
                           data=to_csv_bytes(activity.assign(created_at=activity["created_at"].astype(str))[
                               ["created_at", "source", "risk_score", "risk_category", "flagged"]]),
                           file_name=f"workspace_activity_{period.lower()}.csv", mime="text/csv", width="stretch", icon=":material/insights:",
                           disabled=activity.empty, on_click=repo.log_export, args=(me.id, f"dashboard_activity ({len(activity)} rows)"))


# ---------- 2. Key metrics ----------

def _tile(icon: str, tint: str, ink: str, label: str, value: str, note_text: str, dark: bool = False) -> None:
    html(f'<div class="airm-tile{" dark" if dark else ""}"><div class="ico airm-icon" style="background:{tint};color:{ink}">{icon}</div>'
         f'<div class="label">{escape(label)}</div><div class="value">{escape(value)}</div>'
         f'<div class="note" title="{escape(note_text)}">{escape(note_text)}</div></div>')


def _key_metrics(ev, activity, period: str, pending: int, critical: int) -> None:
    p = palette()
    flagged = int(activity["flagged"].sum()) if len(activity) else 0
    share = f"Flagged by the model · {flagged / len(activity):.1%} of analyzed" if len(activity) else "Flagged by the model"
    with st.container(key="stats-ov"):
        cols = st.columns(4)
        with cols[0]:
            _tile("receipt_long", "rgba(255,255,255,.14)", "#7fe0d8", "Transactions Analyzed", f"{len(activity):,}",
                  f"Single + batch · {PERIOD_TEXT[period]}", dark=True)
            if st.button("Analyze a transaction", type="tertiary", icon=":material/arrow_forward:", key="kpiaction-ov-analyzed"):
                go("analyze")
        with cols[1]:
            _tile("gpp_maybe", p["risk_bg"]["CRITICAL"], p["risk"]["CRITICAL"], "Fraud Detected", f"{flagged:,}", share)
            if st.button("Review flagged", type="tertiary", icon=":material/arrow_forward:", key="kpiaction-ov-suspicious"):
                open_alerts(statuses=None, flagged_only=True)
        with cols[2]:
            _tile("verified_user", p["teal_soft"], p["teal"], "Detection Rate", pct(ev.recall, 1),
                  f"Held-out test · {ev.tp} of {ev.actual_fraud} fraud caught")
            if st.button("Model insights", type="tertiary", icon=":material/arrow_forward:", key="kpiaction-ov-rate"):
                go("insights")
        with cols[3]:
            _tile("notifications_active", p["risk_bg"]["MEDIUM"], p["risk"]["MEDIUM"], "Pending Alerts", f"{pending:,}",
                  f"{critical:,} critical · awaiting review")
            if st.button("Open alert queue", type="tertiary", icon=":material/arrow_forward:", key="kpiaction-ov-pending"):
                open_alerts(statuses=["Pending"])


# ---------- 3. Analytics ----------

def _get_started() -> None:
    with card("ov-start"):
        empty_state("rocket_launch", "Nothing has been scored in this period",
                    "Score a demo transaction to see a risk score and its explanation, or score the demo batch to fill the alert queue.")
        _, a, b, _ = st.columns([0.8, 1, 1, 0.8])
        if a.button("Try a demo transaction", type="primary", width="stretch", icon=":material/play_circle:", key="ov-demo-tx"):
            go("analyze")
        if b.button("Score the demo batch", width="stretch", icon=":material/upload_file:", key="ov-demo-batch"):
            go("batch", bt_demo=True)


def _charts(activity, period: str) -> None:
    with st.container(key="ovrow-charts"):
        left, right = st.columns([1.75, 1], gap="medium")
    flagged = int(activity["flagged"].sum())
    with left, card("ov-trend"):
        card_title("Fraud trend", f"Transactions scored per day and how many the model flagged · {PERIOD_TEXT[period]}")
        charts.show(charts.fraud_trend(activity, height=330), key="ov_trend")
    with right, card("ov-mix"):
        card_title("Risk distribution", f"{flagged:,} suspicious · {len(activity) - flagged:,} below the threshold")
        charts.show(charts.risk_donut(activity["risk_category"].value_counts().to_dict(), height=330), key="ov_mix")


# ---------- 4. Recent alerts + model ----------

def _alerts(me_id: int) -> None:
    with card("ov-alerts"):
        frame = repo.list_analyses(me_id, statuses=["Pending"], sort="Highest risk first", limit=8)
        head, link = st.columns([4, 1.4], vertical_alignment="bottom")
        with head:
            card_title("Recent fraud alerts", "Pending, highest risk first · select a row to open it")
        if link.button("View all alerts", type="tertiary", icon=":material/arrow_forward:", key="ov-all-alerts", width="stretch"):
            open_alerts(statuses=["Pending"])
        if frame.empty:
            empty_state("task_alt", "Queue is clear", "No alerts are waiting for review. Flagged and high-risk transactions you score appear here.")
            return
        view = frame.assign(Risk=frame["risk_category"].str.title(), Scored=frame["created_at"].map(lambda v: local_time(v, "%d %b, %H:%M")))
        view = view.rename(columns={"id": "Alert ID", "risk_score": "Risk score", "amount": "Amount", "review_status": "Status"})
        view = view[["Alert ID", "Risk", "Risk score", "Amount", "Status", "Scored"]]
        event = st.dataframe(tone_table(view, risk=("Risk",), status=("Status",)), hide_index=True, on_select="rerun",
                             selection_mode="single-row", key="ov_alert_table", height=table_height(len(view), 360), row_height=40,
                             column_config={"Risk score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.1f", width=120),
                                            "Amount": st.column_config.NumberColumn(format="%.2f"),
                                            "Alert ID": st.column_config.TextColumn(width=130),
                                            "Scored": st.column_config.TextColumn(width=120)})
        if event.selection.rows:
            target = view.iloc[event.selection.rows[0]]["Alert ID"]
            st.session_state.pop("ov_alert_table", None)  # do not reopen it when returning here
            open_alerts(statuses=["Pending"], focus=target)


def _model_card(model, ev) -> None:
    with card("ov-model"):
        card_title("Model performance", "Held-out test · fixed reference, not live activity")
        meters = [("Detection rate (recall)", ev.recall, f"{ev.tp} of {ev.actual_fraud} fraud transactions caught"),
                  ("Precision", ev.precision, f"{ev.tp} of {ev.alerts} flags were real fraud"),
                  ("PR-AUC", ev.pr_auc, "Ranking quality on rare fraud")]
        html("".join(f'<div class="airm-meter"><div class="top"><span>{escape(label)}</span><b>{pct(value, 1)}</b></div>'
                     f'<div class="track"><div class="fill" style="width:{value * 100:.1f}%"></div></div><small>{escape(detail)}</small></div>'
                     for label, value, detail in meters))
        st.caption(f"{model.model_name} · threshold {model.threshold:.4f}. Accuracy is not shown — with fraud this rare it misleads.")


# ---------- 5. Workflow ----------

def _workflow(me_id: int, model, activity, period: str) -> None:
    counts = cs.case_counts(me_id)
    active = sum(counts[s] for s in ACTIVE)
    steps = [("receipt_long", "Transaction", f"{len(activity):,}", f"scored · {PERIOD_TEXT[period]}"),
             ("query_stats", "AI Risk Score", f"{model.threshold * 100:.1f}", "flagging threshold · XGBoost"),
             ("account_tree", "Explanation", "TreeSHAP", "exact per-transaction drivers"),
             ("folder_managed", "Investigation", f"{active:,}", "active cases"),
             ("task_alt", "Resolution", f"{counts['Resolved']:,}", "cases resolved with verdicts")]
    section("How it works", "From transaction to resolution")
    html('<div class="airm-wf">' + "".join(
        f'<div class="airm-wf-step"><span class="n">0{i}</span><div class="ico airm-icon">{icon}</div><h4>{escape(title)}</h4>'
        f'<div class="fig">{escape(fig)}</div><p>{escape(text)}</p></div>' for i, (icon, title, fig, text) in enumerate(steps, 1)) + "</div>")


def render() -> None:
    model, me = bundle(), user()
    period = st.session_state.get("ov_period") or "30D"
    if period not in PERIODS:  # sessions from an earlier version stored other labels
        period = st.session_state["ov_period"] = "30D"
    days = PERIODS[period]
    activity = repo.activity_frame(me.id, utc_offset(days=-days) if days else None)
    ev = evaluation_from_metrics(model.test_metrics)
    counts = repo.alert_counts(me.id)
    pending, critical = counts["Pending"], counts.get("Pending CRITICAL", 0)

    _hero(me, model, ev, activity, pending, critical)
    _toolbar(me, model, activity, period)
    _key_metrics(ev, activity, period, pending, critical)
    if activity.empty:
        _get_started()
    else:
        _charts(activity, period)
    with st.container(key="ovrow-alerts"):
        left, right = st.columns([1.75, 1], gap="medium")
    with left:
        _alerts(me.id)
    with right:
        _model_card(model, ev)
    _workflow(me.id, model, activity, period)
    note("Live figures cover transactions scored in this application, including labelled demo rows. "
         "The source data has no customer, merchant, device, or location fields, and none are shown or invented.", "Data scope.")
