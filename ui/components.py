"""Reusable interface pieces. All dynamic text is HTML-escaped before rendering."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from html import escape

import pandas as pd
import streamlit as st

from ui.theme import STATUS_TONE, palette


@dataclass(frozen=True)
class Metric:
    label: str
    value: str
    note: str = ""
    suffix: str = ""


def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


WORKFLOW = [("Transaction", "receipt_long"), ("AI risk score", "query_stats"), ("Explanation", "account_tree"),
            ("Fraud alert", "notifications_active"), ("Investigation", "folder_managed"), ("Resolution", "task_alt")]


def workflow_markup(active: tuple[int, ...] = ()) -> str:
    """The product's fraud workflow as a row of steps; `active` highlights the steps this page covers."""
    parts = []
    for index, (label, icon) in enumerate(WORKFLOW):
        if index:
            parts.append('<span class="airm-flow-arrow">→</span>')
        parts.append(f'<span class="airm-flow-step{" on" if index in active else ""}"><span class="airm-icon">{icon}</span>{escape(label)}</span>')
    return f'<div class="airm-flow" aria-label="Fraud workflow">{"".join(parts)}</div>'


def page_header(title: str, subtitle: str, *, actions: list[float] | None = None, eyebrow: str | None = None,
                icon: str | None = None, steps: tuple[int, ...] | None = None):
    """The page's header band: icon, title, one-line subtitle, and (with `steps`) where the page sits in the fraud workflow.

    With `actions` (relative widths), returns columns to the right of the title for page-level actions.
    """
    tile = f'<div class="airm-page-icon airm-icon" aria-hidden="true">{escape(icon)}</div>' if icon else ""
    head = (f'<div class="airm-page-head">{tile}<div>{f"<div class=eyebrow>{escape(eyebrow)}</div>" if eyebrow else ""}'
            f'<h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div></div>')
    flow = workflow_markup(steps) if steps is not None else ""
    with st.container(key="pagehead"):
        if not actions:
            html(head + flow)
            return []
        lead = max(3.2, 8.0 - sum(actions))  # actions take up to roughly half the width; the title keeps the rest
        columns = st.columns([lead, *actions], vertical_alignment="center", gap="small")
        with columns[0]:
            html(head)
        if flow:
            html(flow)
    return columns[1:]


def explainers(items: list[tuple[str, str, str]]) -> None:
    """A ruled strip of (label, value, plain-language explanation) cells."""
    cells = "".join(f'<div class="airm-explain"><div class="label">{escape(label)}</div><div class="value">{escape(value)}</div>'
                    f'<p>{escape(text)}</p></div>' for label, value, text in items)
    html(f'<div class="airm-explain-grid" style="--cols:{len(items)}">{cells}</div>')


def _strength(value: float) -> str:
    size = abs(value)
    return "strongly" if size >= 2 else "noticeably" if size >= 0.75 else "slightly"


def plain_explanation(factors: list[tuple[str, float]], *, limit: int = 4) -> None:
    """The largest TreeSHAP contributions as plain sentences: which inputs pushed the score toward fraud or legitimate."""
    p = palette()
    toward_fraud = [f for f in factors if f[1] > 0]
    toward_legit = [f for f in factors if f[1] < 0]
    if not factors:
        return
    lead = toward_fraud[:3] if toward_fraud else toward_legit[:3]
    names = ", ".join(escape(str(name)) for name, _ in lead)
    summary = (f"The score is driven mainly by <b>{names}</b>, which pushed it toward fraud." if toward_fraud
               else f"Every major input — <b>{names}</b> — pushed the score toward legitimate.")
    items = []
    for name, value in sorted(factors, key=lambda f: abs(f[1]), reverse=True)[:limit]:
        up = value > 0
        color = p["contrib_pos"] if up else p["contrib_neg"]
        items.append(f'<li><span class="dir" style="background:{color}"></span><span><b>{escape(str(name))}</b> '
                     f'{"raised" if up else "lowered"} the fraud risk {_strength(value)} ({value:+.2f})</span></li>')
    html(f'<div style="font-size:13.5px;color:var(--text);margin:2px 0 4px">{summary}</div><ul class="airm-why">{"".join(items)}</ul>')


def section(title: str, scope: str | None = None, model_scope: bool = False) -> None:
    chip = f'<span class="airm-scope{" model" if model_scope else ""}"><i></i>{escape(scope)}</span>' if scope else ""
    html(f'<div class="airm-section"><h3>{escape(title)}</h3>{chip}</div>')


def card(key: str):
    """A ruled section: hairline on top, no box. Use for charts, tables, and lists on the page canvas."""
    return st.container(key=f"card-{key}")


def panel(key: str):
    """A bordered panel. Reserve for drawers, action rails, forms, and other content that must read as one object."""
    return st.container(key=f"panel-{key}")


def kpi_strip(key: str, count: int) -> list:
    """Columns for a single ruled metric strip with vertical separators (use with kpi_tile)."""
    with st.container(key=f"kpistrip-{key}"):
        return st.columns(count, gap=None)


def card_title(title: str, subtitle: str = "") -> None:
    sub = f'<div class="airm-card-sub">{escape(subtitle)}</div>' if subtitle else '<div style="height:8px"></div>'
    html(f'<div class="airm-card-title">{escape(title)}</div>{sub}')


def metric_strip(items: list[Metric]) -> None:
    cells = "".join(
        f'<div class="airm-metric"><div class="airm-metric-label" title="{escape(m.label)}">{escape(m.label)}</div>'
        f'<div class="airm-metric-value">{escape(m.value)}{f"<small>{escape(m.suffix)}</small>" if m.suffix else ""}</div>'
        f'<div class="airm-metric-note" title="{escape(m.note)}">{escape(m.note) or "&nbsp;"}</div></div>'
        for m in items
    )
    html(f'<div class="airm-strip" style="--cols:{len(items)}">{cells}</div>')


def risk_badge(category: str) -> str:
    p = palette()
    if category not in p["risk"]:
        return f'<span class="airm-badge neutral">{escape(str(category))}</span>'
    return (f'<span class="airm-badge" style="background:{p["risk_bg"][category]};color:{p["risk_ink"][category]}">'
            f'<i style="background:{p["risk"][category]}"></i>{escape(category)}</span>')


def status_badge(status: str, prefix: str = "") -> str:
    """Badge for an alert status, case status, or case priority. `prefix` adds context such as 'Priority'."""
    tone = STATUS_TONE.get(status)
    text = f"{prefix} {status}".strip()
    if tone is None:
        return f'<span class="airm-badge neutral">{escape(text)}</span>'
    p = palette()
    if tone == "ACCENT":
        return (f'<span class="airm-badge" style="background:{p["accent_soft"]};color:{p["accent_ink"]}">'
                f'<i style="background:{p["accent"]}"></i>{escape(text)}</span>')
    return (f'<span class="airm-badge" style="background:{p["risk_bg"][tone]};color:{p["risk_ink"][tone]}">'
            f'<i style="background:{p["risk"][tone]}"></i>{escape(text)}</span>')


def kpi_tile(key: str, label: str, value: str, note_text: str = "", *, action: str | None = None, color: str | None = None,
             help_text: str | None = None) -> bool:
    """One cell of a kpi_strip; returns True when its action link was clicked."""
    swatch = f'<i style="background:{color}"></i>' if color else ""
    html(f'<div class="airm-kpi-label" title="{escape(label)}">{swatch}<span>{escape(label)}</span></div>'
         f'<div class="airm-kpi-value">{escape(value)}</div>'
         f'<div class="airm-kpi-note" title="{escape(note_text)}">{escape(note_text) or "&nbsp;"}</div>')
    if action:
        return st.button(action, key=f"kpiaction-{key}", type="tertiary", icon=":material/arrow_forward:", help=help_text)
    return False


def tone_table(view: pd.DataFrame, *, risk: tuple[str, ...] = (), status: tuple[str, ...] = ()):
    """Colour the text of risk/priority and status cells with the design tokens (works with st.dataframe selection)."""
    p = palette()
    by_label = {k.title(): k for k in p["risk"]} | {k: k for k in p["risk"]}

    def risk_css(value) -> str:
        key = by_label.get(str(value))
        return f"color:{p['risk_ink'][key]};font-weight:600" if key else ""

    def status_css(value) -> str:
        tone = STATUS_TONE.get(str(value))
        if tone == "ACCENT":
            return f"color:{p['accent_ink']};font-weight:500"
        return f"color:{p['risk_ink'][tone]};font-weight:500" if tone else f"color:{p['text_2']}"

    styler = view.style
    if risk:
        styler = styler.map(risk_css, subset=[c for c in risk if c in view])
    if status:
        styler = styler.map(status_css, subset=[c for c in status if c in view])
    return styler


def timeline(items: list[tuple[str, str, str]]) -> None:
    """Render (text, when, who) items as a vertical timeline."""
    if not items:
        st.caption("No activity recorded yet.")
        return
    rows = "".join(f'<li>{escape(text)}<span>{escape(when)}{" · " + escape(who) if who else ""}</span></li>' for text, when, who in items)
    html(f'<ul class="airm-timeline">{rows}</ul>')


def event_text(kind: str, old: str | None, new: str | None, record: str | None = None) -> str:
    """Plain-language description of an alert or case event."""
    target = f"{record}: " if record else ""
    texts = {
        "created": "Created" + (" and placed in the alert queue (Pending)" if new == "Pending" else f" ({new})" if new else ""),
        "auto_closed": "Scored and closed automatically — not flagged and below HIGH risk",
        "status_changed": f"Status changed from {old} to {new}",
        "note_added": "Note added",
        "feedback_recorded": f"Analyst verdict recorded: {new}" + (f" (previously {old})" if old else ""),
        "alert_linked": f"Alert {new} linked to this case",
        "priority_changed": f"Priority changed from {old} to {new}",
        "assigned": f"Assignee changed from {old} to {new}" if old else f"Assigned to {new}",
        "evidence_added": f"Evidence attached: {new}",
    }
    return target + texts.get(kind, kind.replace("_", " ").capitalize())


def note(text: str, title: str | None = None) -> None:
    lead = f"<b>{escape(title)}</b> " if title else ""
    html(f'<div class="airm-note"><span>{lead}{escape(text)}</span></div>')


def empty_state(icon: str, title: str, body: str) -> None:
    html(f'<div class="airm-empty"><div class="airm-empty-icon">{escape(icon)}</div><h4>{escape(title)}</h4><p>{escape(body)}</p></div>')


def pct(value: float, digits: int = 2) -> str:
    return f"{value * 100:.{digits}f}%"


def amount(value: float) -> str:
    return f"{value:,.2f}"


def local_time(value, fmt: str = "%d %b %Y, %H:%M") -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "—"
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    return stamp.tz_convert(datetime.now().astimezone().tzinfo).strftime(fmt)


def probability(value: float) -> str:
    if value < 0.0001:
        return "< 0.01%"
    if value > 0.9999:
        return "> 99.99%"
    return f"{value * 100:.2f}%"


def risk_column_config():
    return st.column_config.TextColumn("Risk", help="LOW 0–29.99 · MEDIUM 30–59.99 · HIGH 60–79.99 · CRITICAL 80–100")


def analysis_table_view(frame: pd.DataFrame) -> pd.DataFrame:
    """Shape an analyses frame into display columns."""
    view = pd.DataFrame({
        "Analysis ID": frame["id"],
        "Created": frame["created_at"].map(local_time),
        "Amount": frame["amount"],
        "Risk score": frame["risk_score"],
        "Risk": frame["risk_category"],
        "Model decision": frame["flagged"].map({True: "Flagged", False: "Below threshold"}),
        "Status": frame["review_status"],
    })
    if "feedback_verdict" in frame:
        view["Analyst verdict"] = frame["feedback_verdict"].fillna("—")
    if "source" in frame:
        view["Source"] = frame["source"].map({"single": "Single", "batch": "Batch"})
    return view


ANALYSIS_COLUMN_CONFIG = {
    "Analysis ID": st.column_config.TextColumn("Analysis ID", width=112),
    "Amount": st.column_config.NumberColumn("Amount", format="%.2f", help="Transaction amount as provided (no currency in the source schema)."),
    "Risk score": st.column_config.ProgressColumn("Risk score", min_value=0, max_value=100, format="%.1f",
                                                  help="Fraud probability × 100. A ranking signal, not a calibrated probability."),
    "Risk": st.column_config.TextColumn("Risk", help="LOW 0–29.99 · MEDIUM 30–59.99 · HIGH 60–79.99 · CRITICAL 80–100"),
}


def utc_day_bounds(start: date | None, end: date | None) -> tuple[str | None, str | None]:
    """Convert an inclusive local date range to [start, end) UTC ISO strings matching stored timestamps."""
    tz = datetime.now().astimezone().tzinfo

    def to_utc(day: date) -> str:
        return datetime.combine(day, time.min, tz).astimezone(timezone.utc).isoformat()

    return (to_utc(start) if start else None, to_utc(end + timedelta(days=1)) if end else None)


def table_height(rows: int, max_px: int):
    """Natural height for short tables; a fixed scrolling height for long ones."""
    return "auto" if rows <= max_px // 36 - 1 else max_px
