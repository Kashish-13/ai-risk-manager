"""Plotly figure builders. Every figure plots real artifact or application data."""
from __future__ import annotations

import math
from datetime import timedelta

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
        y=[c.title() for c in RISK_CATEGORIES], x=values, orientation="h",
        marker=dict(color=[p["risk"][c] for c in RISK_CATEGORIES], line=dict(width=0), cornerradius=4),
        text=[f"{v:,}  ·  {v / total:.0%}" for v in values], textposition="outside", cliponaxis=False,
        textfont=dict(color=p["text"], size=12),
        hovertemplate="%{y}: %{x:,} transactions<extra></extra>",
    ))
    fig.update_layout(**plotly_layout(height, margin=dict(l=8, r=70, t=6, b=6), bargap=0.5))
    fig.update_yaxes(autorange="reversed", showgrid=False, ticklabelstandoff=10, tickfont=dict(color=p["text_2"], size=12))
    fig.update_xaxes(showgrid=False, showticklabels=False, range=[0, max(values + [1]) * 1.05])
    return fig


def risk_donut(counts: dict[str, int], height: int = 300) -> go.Figure:
    """Share of scored transactions per risk band, with the total in the centre."""
    p = palette()
    values = [int(counts.get(c, 0)) for c in RISK_CATEGORIES]
    total = sum(values)
    fig = go.Figure(go.Pie(
        labels=[f"{c.title()}  ·  {v:,}" for c, v in zip(RISK_CATEGORIES, values)], values=values, hole=0.68, sort=False, direction="clockwise",
        marker=dict(colors=[p["risk"][c] for c in RISK_CATEGORIES], line=dict(color=p["surface"], width=3)),
        textinfo="none", hovertemplate="%{label}: %{value:,} (%{percent})<extra></extra>",
    ))
    fig.update_layout(**plotly_layout(height, margin=dict(l=0, r=0, t=4, b=4), showlegend=True,
                                      legend=dict(orientation="h", x=0.5, xanchor="center", y=-0.04, yanchor="top",
                                                  font=dict(size=14, color=p["text_2"]))),
                      annotations=[dict(text=f"<b style='font-size:30px;color:{p['text']}'>{total:,}</b><br>"
                                              f"<span style='font-size:13px;color:{p['text_3']}'>scored</span>",
                                        x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False, font=dict(family="Plus Jakarta Sans, Inter"))])
    fig.update_traces(domain=dict(x=[0, 1], y=[0.12, 1]))
    fig.layout.annotations[0].y = 0.56
    return fig


def fraud_trend(frame: pd.DataFrame, height: int = 320) -> go.Figure:
    """Daily scored transactions with the model-flagged (suspected fraud) subset overlaid, from stored timestamps."""
    p = palette()
    local = frame.assign(day=frame["created_at"].dt.tz_convert(None).dt.floor("D"))
    daily = local.groupby("day").agg(total=("risk_score", "size"), flagged=("flagged", "sum"))
    days = pd.date_range(daily.index.min(), daily.index.max(), freq="D")
    daily = daily.reindex(days, fill_value=0)
    width = 86_400_000 * 0.56
    fig = go.Figure()
    fig.add_bar(x=daily.index, y=daily["total"], name="Transactions scored", width=width,
                marker=dict(color="rgba(31,94,255,.22)", line=dict(width=0), cornerradius=6),
                hovertemplate="%{x|%d %b %Y}<br>Scored: %{y:,}<extra></extra>")
    fig.add_bar(x=daily.index, y=daily["flagged"], name="Flagged as suspected fraud", width=width * 0.55,
                marker=dict(color=p["risk"]["CRITICAL"], line=dict(width=0), cornerradius=5),
                hovertemplate="%{x|%d %b %Y}<br>Flagged: %{y:,}<extra></extra>")
    if len(days) > 2:
        fig.add_scatter(x=daily.index, y=daily["flagged"], mode="lines", line=dict(color=p["risk"]["CRITICAL"], width=2, shape="spline"),
                        showlegend=False, hoverinfo="skip")
    fig.update_layout(**plotly_layout(height, barmode="overlay", margin=dict(l=8, r=8, t=34, b=8)))
    fig.update_xaxes(showgrid=False, tickformat="%d %b", dtick=86_400_000 if len(days) <= 14 else None)
    if len(days) < 7:
        pad = timedelta(hours=(7 - len(days)) * 12 + 12)
        fig.update_xaxes(range=[pd.Timestamp(days[0]) - pad, pd.Timestamp(days[-1]) + pad])
    fig.update_yaxes(title=None, rangemode="tozero")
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
                        marker=dict(color=p["risk"][category], line=dict(width=0)),
                        hovertemplate="%{x|%d %b %Y}<br>" + category.title() + ": %{y:,}<extra></extra>")
    fig.update_layout(**plotly_layout(height, barmode="stack", bargap=0.35, margin=dict(l=8, r=8, t=30, b=8)))
    fig.update_xaxes(showgrid=False, tickformat="%d %b", dtick=86_400_000 if len(days) <= 14 else None)
    if len(days) < 7:
        pad = timedelta(hours=(7 - len(days)) * 12 + 12)
        fig.update_xaxes(range=[pd.Timestamp(days[0]) - pad, pd.Timestamp(days[-1]) + pad])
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


def class_balance(groups: list[tuple[str, int, int]], height: int = 230) -> go.Figure:
    """Legitimate vs fraud counts per data split on a log axis, so the rare class stays visible; labels give exact shares."""
    p = palette()
    fig = go.Figure()
    for name, index, color in (("Legitimate", 1, p["risk"]["LOW"]), ("Fraud", 2, p["risk"]["CRITICAL"])):
        values = [g[index] for g in groups]
        totals = [g[1] + g[2] for g in groups]
        fig.add_bar(y=[g[0] for g in groups], x=values, orientation="h", name=name, marker=dict(color=color, line=dict(width=0), cornerradius=3),
                    text=[f"{v:,} · {v / t:.2%}" for v, t in zip(values, totals)], textposition="outside", cliponaxis=False,
                    textfont=dict(color=p["text"], size=12), hovertemplate=f"%{{y}} · {name}: %{{x:,}}<extra></extra>")
    fig.update_layout(**plotly_layout(height, barmode="group", bargap=0.35, bargroupgap=0.12, margin=dict(l=8, r=110, t=30, b=8)))
    fig.update_xaxes(type="log", showgrid=True, gridcolor=p["grid"], title=dict(text="Transactions (log scale)", font=dict(size=11)))
    fig.update_yaxes(autorange="reversed", showgrid=False, ticklabelstandoff=8, tickfont=dict(color=p["text_2"], size=12))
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
        mode="gauge", value=score,  # the score itself is printed large next to the gauge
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


# ---- Threshold simulator & model health -------------------------------------------------------

def _threshold_markers(fig: go.Figure, current: float, proposed: float, p: dict) -> None:
    fig.add_vline(x=current, line=dict(color=p["text_2"], width=1.5, dash="dot"))
    fig.add_annotation(x=current, y=1, yref="paper", text="Production", showarrow=False, xanchor="right", yanchor="bottom",
                       font=dict(size=11, color=p["text_2"]))
    if abs(proposed - current) > 1e-9:
        fig.add_vline(x=proposed, line=dict(color=p["accent"], width=2))
        fig.add_annotation(x=proposed, y=1, yref="paper", text="Proposed", showarrow=False, xanchor="left", yanchor="bottom",
                           font=dict(size=11, color=p["accent_ink"]))


def threshold_curves(sweep: pd.DataFrame, current: float, proposed: float, x_range: tuple[float, float], height: int = 300) -> go.Figure:
    """Precision, recall, and F1 on the held-out set as the decision threshold moves."""
    p = palette()
    fig = go.Figure()
    for column, name, color, dash in (("precision", "Precision", p["accent"], "solid"), ("recall", "Recall", p["risk"]["CRITICAL"], "solid"),
                                      ("f1", "F1", p["text_2"], "dash")):
        fig.add_scatter(x=sweep["threshold"], y=sweep[column], name=name, mode="lines", line=dict(color=color, width=2, dash=dash),
                        hovertemplate="Threshold %{x:.4f}<br>" + name + " %{y:.2%}<extra></extra>")
    _threshold_markers(fig, current, proposed, p)
    fig.update_layout(**plotly_layout(height, margin=dict(l=8, r=12, t=34, b=8), hovermode="x unified"))
    fig.update_xaxes(range=list(x_range), title=dict(text="Decision threshold (fraud probability)", font=dict(size=11)), showgrid=False)
    fig.update_yaxes(range=[0, 1.02], tickformat=".0%")
    return fig


def alert_volume(sweep: pd.DataFrame, current: float, proposed: float, x_range: tuple[float, float], height: int = 300) -> go.Figure:
    """Alerts raised (true + false) at each threshold — the analyst workload the threshold implies."""
    p = palette()
    fig = go.Figure()
    fig.add_scatter(x=sweep["threshold"], y=sweep["tp"], name="Fraud caught", mode="lines", stackgroup="one",
                    line=dict(color=p["risk"]["CRITICAL"], width=0.5), hovertemplate="Threshold %{x:.4f}<br>Fraud caught %{y:,}<extra></extra>")
    fig.add_scatter(x=sweep["threshold"], y=sweep["fp"], name="False alerts", mode="lines", stackgroup="one",
                    line=dict(color=p["risk"]["MEDIUM"], width=0.5), hovertemplate="Threshold %{x:.4f}<br>False alerts %{y:,}<extra></extra>")
    _threshold_markers(fig, current, proposed, p)
    fig.update_layout(**plotly_layout(height, margin=dict(l=8, r=12, t=34, b=8), hovermode="x unified"))
    fig.update_xaxes(range=list(x_range), title=dict(text="Decision threshold (fraud probability)", font=dict(size=11)), showgrid=False)
    fig.update_yaxes(type="log", title=dict(text="Alerts (log scale)", font=dict(size=11)))
    return fig


def pr_curve(sweep: pd.DataFrame, points: list[tuple[str, float, float, str]], height: int = 300) -> go.Figure:
    """Precision vs recall across thresholds, with named operating points (label, recall, precision, color)."""
    p = palette()
    curve = sweep.sort_values("recall")
    fig = go.Figure(go.Scatter(x=curve["recall"], y=curve["precision"], mode="lines", line=dict(color=p["text_3"], width=2), name="All thresholds",
                               customdata=curve["threshold"], hovertemplate="Recall %{x:.2%} · Precision %{y:.2%}<br>Threshold %{customdata:.4f}<extra></extra>"))
    for i, (name, recall, precision, color) in enumerate(points):
        # Alternate label sides so nearby points (production vs proposed) never overprint each other.
        fig.add_scatter(x=[recall], y=[precision], mode="markers+text", name=name, text=[name],
                        textposition="top left" if i % 2 == 0 else "bottom right",
                        marker=dict(size=11, color=color, line=dict(color=p["surface"], width=2)), textfont=dict(size=11, color=p["text"]),
                        hovertemplate=f"{name}<br>Recall %{{x:.2%}} · Precision %{{y:.2%}}<extra></extra>")
    fig.update_layout(**plotly_layout(height, margin=dict(l=8, r=12, t=8, b=8), showlegend=False))
    fig.update_xaxes(range=[0, 1.02], tickformat=".0%", title=dict(text="Recall (fraud caught)", font=dict(size=11)))
    fig.update_yaxes(range=[0, 1.04], tickformat=".0%", title=dict(text="Precision (alerts that are fraud)", font=dict(size=11)))
    return fig


def roc_curve(probabilities: np.ndarray, labels: np.ndarray, threshold: float, height: int = 300) -> go.Figure:
    from sklearn.metrics import roc_curve as sk_roc

    p = palette()
    fpr, tpr, thresholds = sk_roc(labels, probabilities)
    fig = go.Figure(go.Scatter(x=fpr, y=tpr, mode="lines", line=dict(color=p["accent"], width=2), customdata=thresholds,
                               hovertemplate="False positive rate %{x:.4%}<br>True positive rate %{y:.2%}<extra></extra>"))
    fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=p["border_strong"], dash="dot", width=1), hoverinfo="skip")
    predicted = probabilities >= threshold
    op_fpr = float((predicted & (labels == 0)).sum() / max((labels == 0).sum(), 1))
    op_tpr = float((predicted & (labels == 1)).sum() / max((labels == 1).sum(), 1))
    fig.add_scatter(x=[op_fpr], y=[op_tpr], mode="markers", marker=dict(size=10, color=p["risk"]["CRITICAL"], line=dict(color=p["surface"], width=2)),
                    hovertemplate="Production threshold<br>FPR %{x:.4%} · TPR %{y:.2%}<extra></extra>")
    fig.update_layout(**plotly_layout(height, margin=dict(l=8, r=12, t=8, b=8), showlegend=False))
    fig.update_xaxes(type="log", range=[-5, 0], title=dict(text="False positive rate (log scale)", font=dict(size=11)))
    fig.update_yaxes(range=[0, 1.03], tickformat=".0%", title=dict(text="True positive rate (recall)", font=dict(size=11)))
    return fig


def probability_by_class(probabilities: np.ndarray, labels: np.ndarray, threshold: float, height: int = 280) -> go.Figure:
    """Held-out risk-score distribution per actual class, in 2-point bins (log counts)."""
    p = palette()
    edges = np.arange(0, 102, 2)
    fig = go.Figure()
    for value, name, color in ((0, "Actual legitimate", p["accent"]), (1, "Actual fraud", p["risk"]["CRITICAL"])):
        counts, _ = np.histogram(np.clip(probabilities[labels == value] * 100, 0, 100), bins=edges)
        fig.add_bar(x=edges[:-1] + 1, y=np.where(counts > 0, counts, np.nan), width=1.7, name=name, marker=dict(color=color, line=dict(width=0)),
                    customdata=np.stack([edges[:-1], edges[1:]], axis=1),
                    hovertemplate=name + "<br>Score %{customdata[0]}–%{customdata[1]}: %{y:,}<extra></extra>")
    fig.add_vline(x=threshold * 100, line=dict(color=p["text_2"], width=1.5, dash="dot"))
    fig.update_layout(**plotly_layout(height, barmode="overlay", margin=dict(l=8, r=8, t=30, b=8)))
    fig.update_traces(opacity=0.85)
    fig.update_xaxes(range=[-1, 101], title=dict(text="Risk score (probability × 100)", font=dict(size=11)), showgrid=False)
    fig.update_yaxes(type="log", title=dict(text="Transactions (log)", font=dict(size=11)))
    return fig


# ---- Pattern explorer -------------------------------------------------------------------------

# ---- Activity -------------------------------------------------------------------------------

def events_per_day(events: pd.DataFrame, height: int = 220) -> go.Figure:
    p = palette()
    palette_cycle = [p["accent"], p["risk"]["LOW"], p["risk"]["MEDIUM"], p["risk"]["HIGH"], p["risk"]["CRITICAL"], p["text_3"], p["seq"][2]]
    local = events.assign(day=pd.to_datetime(events["created_at"], utc=True).dt.tz_convert(None).dt.floor("D"))
    pivot = local.pivot_table(index="day", columns="category", values="id", aggfunc="count", fill_value=0)
    days = pd.date_range(pivot.index.min(), pivot.index.max(), freq="D")
    pivot = pivot.reindex(days, fill_value=0)
    fig = go.Figure()
    for index, column in enumerate(pivot.columns):
        fig.add_bar(x=pivot.index, y=pivot[column], name=column, width=86_400_000 * 0.6, marker=dict(color=palette_cycle[index % len(palette_cycle)]),
                    hovertemplate="%{x|%d %b}<br>" + column + ": %{y:,}<extra></extra>")
    fig.update_layout(**plotly_layout(height, barmode="stack", margin=dict(l=8, r=8, t=30, b=8)))
    fig.update_xaxes(showgrid=False, tickformat="%d %b")
    if len(days) < 7:
        pad = timedelta(hours=(7 - len(days)) * 12 + 12)
        fig.update_xaxes(range=[pd.Timestamp(days[0]) - pad, pd.Timestamp(days[-1]) + pad], dtick=86_400_000)
    return fig
