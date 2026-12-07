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


def page_header(title: str, subtitle: str) -> None:
    html(f'<div class="airm-page-head"><h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div>')


def section(title: str, scope: str | None = None, model_scope: bool = False) -> None:
    chip = f'<span class="airm-scope{" model" if model_scope else ""}"><i></i>{escape(scope)}</span>' if scope else ""
    html(f'<div class="airm-section"><h3>{escape(title)}</h3>{chip}</div>')


def card(key: str):
    return st.container(key=f"card-{key}")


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


def status_badge(status: str) -> str:
    tone = STATUS_TONE.get(status)
    if tone is None:
        return f'<span class="airm-badge neutral">{escape(status)}</span>'
    p = palette()
    return (f'<span class="airm-badge" style="background:{p["risk_bg"][tone]};color:{p["risk_ink"][tone]}">'
            f'<i style="background:{p["risk"][tone]}"></i>{escape(status)}</span>')


def note(text: str, title: str | None = None) -> None:
    lead = f"<b>{escape(title)}</b> " if title else ""
    html(f'<div class="airm-note">{lead}{escape(text)}</div>')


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
