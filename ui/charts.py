"""Plotly figure builders. Every figure plots real artifact or application data."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from services.settings import RISK_CATEGORIES
from ui.theme import PLOTLY_CONFIG, palette, plotly_layout


def show(fig: go.Figure, key: str | None = None) -> None:
    st.plotly_chart(fig, config=PLOTLY_CONFIG, theme=None, key=key, width="stretch")


def risk_distribution(counts: dict[str, int], height: int = 220) -> go.Figure:
    p = palette()
    values = [int(counts.get(c, 0)) for c in RISK_CATEGORIES]
    total = sum(values) or 1
    fig = go.Figure(go.Bar(
        y=list(RISK_CATEGORIES), x=values, orientation="h",
        marker=dict(color=[p["risk"][c] for c in RISK_CATEGORIES], line=dict(width=0), cornerradius=4),
        text=[f"{v:,}  ·  {v / total:.0%}" for v in values], textposition="outside", cliponaxis=False,
        textfont=dict(color=p["text"], size=12),
        hovertemplate="%{y}: %{x:,} transactions<extra></extra>",
    ))
    fig.update_layout(**plotly_layout(height, margin=dict(l=8, r=70, t=6, b=6), bargap=0.38))
    fig.update_yaxes(autorange="reversed", showgrid=False, tickfont=dict(color=p["text_2"], size=12))
    fig.update_xaxes(showgrid=False, showticklabels=False, range=[0, max(values + [1]) * 1.05])
    return fig


def activity_over_time(frame: pd.DataFrame, height: int = 260) -> go.Figure:
    """Daily scored transactions by risk category, from stored analysis timestamps."""
    p = palette()
    local = frame.assign(day=frame["created_at"].dt.tz_convert(None).dt.floor("D"))
    pivot = local.pivot_table(index="day", columns="risk_category", values="risk_score", aggfunc="count", fill_value=0)
    days = pd.date_range(pivot.index.min(), pivot.index.max(), freq="D")
    pivot = pivot.reindex(days, fill_value=0)
    fig = go.Figure()
    for category in RISK_CATEGORIES:
        if category in pivot:
            fig.add_bar(x=pivot.index, y=pivot[category], name=category.title(), width=86_400_000 * 0.62,
                        marker=dict(color=p["risk"][category], line=dict(color=p["surface"], width=1)),
                        hovertemplate="%{x|%d %b %Y}<br>" + category.title() + ": %{y:,}<extra></extra>")
    fig.update_layout(**plotly_layout(height, barmode="stack", bargap=0.35, margin=dict(l=8, r=8, t=30, b=8)))
    fig.update_xaxes(showgrid=False, tickformat="%d %b", dtick=86_400_000 if len(days) <= 14 else None)
    if len(days) < 7:
        pad = pd.Timedelta(days=(7 - len(days)) / 2 + 0.5)
        fig.update_xaxes(range=[days[0] - pad, days[-1] + pad])
    fig.update_yaxes(title=None, rangemode="tozero")
    return fig


def score_histogram(scores: pd.Series, threshold_score: float, height: int = 260) -> go.Figure:
    """Risk-score histogram in 5-point bins; each bin falls inside one risk band."""
    p = palette()
    edges = np.arange(0, 105, 5)
    counts, _ = np.histogram(scores.clip(0, 100), bins=edges)
    centers = edges[:-1] + 2.5
    band = ["LOW" if c < 30 else "MEDIUM" if c < 60 else "HIGH" if c < 80 else "CRITICAL" for c in centers]
    fig = go.Figure(go.Bar(
        x=centers, y=counts, width=4.3,
        marker=dict(color=[p["risk"][b] for b in band], line=dict(width=0), cornerradius=3),
        customdata=np.stack([edges[:-1], edges[1:], band], axis=1),
        hovertemplate="Score %{customdata[0]}–%{customdata[1]} (%{customdata[2]})<br>%{y:,} transactions<extra></extra>",
    ))
    fig.add_vline(x=threshold_score, line=dict(color=p["text_2"], width=1.5, dash="dot"))
    fig.add_annotation(x=threshold_score, y=1, yref="paper", text=f"Decision threshold {threshold_score:.1f}",
                       showarrow=False, xanchor="right", yanchor="bottom", font=dict(size=11, color=p["text_2"]))
    fig.update_layout(**plotly_layout(height, margin=dict(l=8, r=8, t=22, b=8)))
    fig.update_xaxes(range=[-0.5, 101.5], tickvals=list(range(0, 101, 10)), showgrid=False, title=dict(text="Risk score", font=dict(size=11)))
    fig.update_yaxes(rangemode="tozero")
    return fig


def metric_bars(metrics: list[tuple[str, float]], height: int = 230) -> go.Figure:
    p = palette()
    labels = [m[0] for m in metrics]
    values = [m[1] for m in metrics]
    fig = go.Figure(go.Bar(
        y=labels, x=values, orientation="h",
        marker=dict(color=p["accent"], line=dict(width=0), cornerradius=4),
        text=[f"{v:.2%}" for v in values], textposition="outside", cliponaxis=False,
        textfont=dict(color=p["text"], size=12),
        hovertemplate="%{y}: %{x:.2%}<extra></extra>",
    ))
    fig.update_layout(**plotly_layout(height, margin=dict(l=8, r=60, t=6, b=6), bargap=0.42))
    fig.update_yaxes(autorange="reversed", showgrid=False, tickfont=dict(color=p["text_2"]))
    fig.update_xaxes(range=[0, 1.0], tickformat=".0%", dtick=0.25)
    return fig


def test_outcomes(tp: int, fn: int, tn: int, fp: int, height: int = 200) -> go.Figure:
    """Fraud vs legitimate held-out transactions, each normalised to 100% of its own class."""
    p = palette()
    rows = [("Actual fraud", tp, fn, "Detected", "Missed"), ("Actual legitimate", tn, fp, "Cleared", "False alert")]
    fig = go.Figure()
    for idx, (label, good, bad, good_name, bad_name) in enumerate(rows):
        total = good + bad
        ylab = f"{label} ({total:,})"
        fig.add_bar(y=[ylab], x=[good / total], orientation="h", name=good_name, showlegend=False,
                    marker=dict(color=p["risk"]["LOW"] if idx else p["accent"], line=dict(color=p["surface"], width=2)),
                    text=f"{good_name} {good:,}", textposition="inside", insidetextanchor="start",
                    textfont=dict(color="#ffffff", size=12),
                    hovertemplate=f"{good_name}: {good:,} of {total:,} ({good / total:.2%})<extra></extra>")
        fig.add_bar(y=[ylab], x=[bad / total], orientation="h", name=bad_name, showlegend=False,
                    marker=dict(color=p["risk"]["CRITICAL"] if idx == 0 else p["risk"]["HIGH"], line=dict(color=p["surface"], width=2)),
                    hovertemplate=f"{bad_name}: {bad:,} of {total:,} ({bad / total:.3%})<extra></extra>")
        share = bad / total
        fig.add_annotation(x=1, y=ylab, xanchor="left", xshift=8, showarrow=False,
                           text=f"{bad_name} {bad:,} ({share:.2%})" if share >= 0.0001 else f"{bad_name} {bad:,} (<0.01%)",
                           font=dict(size=12, color=p["text"]))
    fig.update_layout(**plotly_layout(height, barmode="stack", bargap=0.45, margin=dict(l=8, r=150, t=6, b=6)))
    fig.update_xaxes(range=[0, 1], tickformat=".0%", dtick=0.25)
    fig.update_yaxes(autorange="reversed", showgrid=False, tickfont=dict(color=p["text_2"]))
    return fig


def confusion_matrix(tn: int, fp: int, fn: int, tp: int, height: int = 320) -> go.Figure:
    p = palette()
    counts = [[tn, fp], [fn, tp]]
    shade = [[math.log10(v + 1) for v in row] for row in counts]
    peak = max(max(row) for row in shade) or 1
    names = [["True negative", "False positive"], ["False negative", "True positive"]]
    fig = go.Figure(go.Heatmap(
        z=shade, x=["Predicted legitimate", "Predicted fraud"], y=["Actual legitimate", "Actual fraud"],
        colorscale=[[i / (len(p["seq"]) - 1), c] for i, c in enumerate(p["seq"])], zmin=0, zmax=peak,
        showscale=False, xgap=3, ygap=3, customdata=[[f"{names[r][c]}: {counts[r][c]:,}" for c in range(2)] for r in range(2)],
        hovertemplate="%{customdata}<extra></extra>",
    ))
    for r in range(2):
        for c in range(2):
            dark = shade[r][c] > peak * 0.55
            fig.add_annotation(x=c, y=r, showarrow=False, text=f"<b>{counts[r][c]:,}</b><br><span style='font-size:11px'>{names[r][c]}</span>",
                               font=dict(size=17, color="#ffffff" if dark else p["text"]))
    fig.update_layout(**plotly_layout(height, margin=dict(l=8, r=8, t=8, b=8)))
    fig.update_xaxes(side="bottom", showgrid=False, tickfont=dict(color=p["text_2"]))
    fig.update_yaxes(autorange="reversed", showgrid=False, tickfont=dict(color=p["text_2"]))
    return fig


def importance_bars(features: pd.DataFrame, height: int = 420) -> go.Figure:
    p = palette()
    fig = go.Figure(go.Bar(
        y=features["feature"], x=features["share"], orientation="h",
        marker=dict(color=p["accent"], line=dict(width=0), cornerradius=4),
        text=[f"{v:.1%}" for v in features["share"]], textposition="outside", cliponaxis=False,
        textfont=dict(color=p["text"], size=12),
        hovertemplate="%{y}: %{x:.2%} of saved feature importance<extra></extra>",
    ))
    fig.update_layout(**plotly_layout(height, margin=dict(l=8, r=56, t=6, b=6), bargap=0.35))
    fig.update_yaxes(autorange="reversed", showgrid=False, tickfont=dict(color=p["text"], family="JetBrains Mono, monospace"))
    fig.update_xaxes(tickformat=".0%", rangemode="tozero")
    return fig


def contribution_bars(factors: list[tuple[str, float]], height: int = 300) -> go.Figure:
    """Signed TreeSHAP contributions in log-odds: positive pushes toward fraud."""
    p = palette()
    names = [f[0] for f in factors]
    values = [f[1] for f in factors]
    colors = [p["contrib_pos"] if v > 0 else p["contrib_neg"] for v in values]
    fig = go.Figure(go.Bar(
        y=names, x=values, orientation="h", marker=dict(color=colors, line=dict(width=0), cornerradius=3),
        text=[f"{v:+.2f}" for v in values], textposition="outside", cliponaxis=False, textfont=dict(color=p["text"], size=12),
        hovertemplate="%{y}: %{x:+.3f} log-odds<extra></extra>",
    ))
    span = max([abs(v) for v in values] + [0.5]) * 1.3
    fig.add_vline(x=0, line=dict(color=p["border_strong"], width=1))
    fig.update_layout(**plotly_layout(height, margin=dict(l=8, r=40, t=26, b=6), bargap=0.35))
    fig.add_annotation(x=span * 0.98, y=1.0, yref="paper", yanchor="bottom", xanchor="right", showarrow=False,
                       text="Toward fraud →", font=dict(size=11, color=p["risk_ink"]["CRITICAL"]))
    fig.add_annotation(x=-span * 0.98, y=1.0, yref="paper", yanchor="bottom", xanchor="left", showarrow=False,
                       text="← Toward legitimate", font=dict(size=11, color=p["accent_ink"]))
    fig.update_yaxes(autorange="reversed", showgrid=False, tickfont=dict(color=p["text"], family="JetBrains Mono, monospace"))
    fig.update_xaxes(range=[-span, span], zeroline=False, title=dict(text="Contribution (log-odds)", font=dict(size=11)))
    return fig


def risk_gauge(score: float, category: str, threshold_score: float, height: int = 230) -> go.Figure:
    p = palette()
    bands = [(0, 30, "LOW"), (30, 60, "MEDIUM"), (60, 80, "HIGH"), (80, 100, "CRITICAL")]
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=score,
        number=dict(suffix="", valueformat=".1f", font=dict(size=40, color=p["text"], family="Inter")),
        gauge=dict(
            axis=dict(range=[0, 100], tickvals=[0, 30, 60, 80, 100], tickfont=dict(size=11, color=p["text_3"]), tickwidth=0),
            bar=dict(color=p["risk"][category], thickness=0.32),
            bgcolor=p["muted_bg"], borderwidth=0,
            steps=[dict(range=[lo, hi], color=p["risk_bg"][name]) for lo, hi, name in bands],
            threshold=dict(line=dict(color=p["text"], width=2), thickness=0.85, value=threshold_score),
        ),
        domain=dict(x=[0, 1], y=[0, 1]),
    ))
    fig.update_layout(**plotly_layout(height, margin=dict(l=34, r=40, t=16, b=0)))
    return fig


def verdict_bars(crosstab: pd.DataFrame, height: int = 220) -> go.Figure:
    """Analyst verdicts split by the model's original decision."""
    p = palette()
    verdicts = ["Confirmed fraud", "Legitimate transaction", "Inconclusive"]
    fig = go.Figure()
    for flagged, name, color in ((True, "Model flagged", p["accent"]), (False, "Below threshold", p["text_3"])):
        counts = [int(((crosstab["verdict"] == v) & (crosstab["flagged"] == flagged)).sum()) for v in verdicts]
        fig.add_bar(y=verdicts, x=counts, orientation="h", name=name, marker=dict(color=color, line=dict(color=p["surface"], width=2)),
                    hovertemplate="%{y}<br>" + name + ": %{x:,}<extra></extra>")
    fig.update_layout(**plotly_layout(height, barmode="stack", bargap=0.42, margin=dict(l=8, r=8, t=30, b=6)))
    fig.update_yaxes(autorange="reversed", showgrid=False, tickfont=dict(color=p["text_2"]))
    fig.update_xaxes(dtick=1 if len(crosstab) <= 10 else None, rangemode="tozero")
    return fig
