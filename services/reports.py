"""CSV and PDF report builders. PDF pages are drawn with matplotlib (already a dependency)."""
from __future__ import annotations

import io
import math
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402

from services.analytics import Evaluation  # noqa: E402
from services.settings import RISK_CATEGORIES  # noqa: E402

RISK_HEX = {"LOW": "#1f9d63", "MEDIUM": "#ddac1e", "HIGH": "#c95d14", "CRITICAL": "#a01c3a"}
INK, MUTED, RULE, ACCENT = "#15171c", "#5b616e", "#e6e3dc", "#2b59c3"


def to_csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8")


def model_summary_frame(bundle, evaluation: Evaluation) -> pd.DataFrame:
    meta = bundle.metadata
    rows = [
        ("Model", bundle.model_name),
        ("Model artifact fingerprint (SHA-256, first 12)", bundle.fingerprint),
        ("Dataset", meta.get("dataset", "")),
        ("Dataset rows", meta.get("dataset_rows", "")),
        ("Dataset fraud cases", meta.get("dataset_fraud_count", "")),
        ("Raw input features", len(bundle.raw_columns)),
        ("Split method", meta.get("split_method", "")),
        ("Held-out test transactions", evaluation.total),
        ("Held-out test fraud cases", evaluation.actual_fraud),
        ("Decision threshold (fraud probability)", f"{bundle.threshold:.6f}"),
        ("Threshold selection rule", bundle.threshold_info.get("selection_rule", "")),
        ("Precision", f"{evaluation.precision:.4f}"),
        ("Recall (fraud capture rate)", f"{evaluation.recall:.4f}"),
        ("F1", f"{evaluation.f1:.4f}"),
        ("ROC-AUC", f"{evaluation.roc_auc:.4f}"),
        ("PR-AUC", f"{evaluation.pr_auc:.4f}"),
        ("True positives", evaluation.tp),
        ("False positives", evaluation.fp),
        ("True negatives", evaluation.tn),
        ("False negatives", evaluation.fn),
    ]
    return pd.DataFrame(rows, columns=["item", "value"])


def _page(pdf: PdfPages, title: str, subtitle: str, page_no: int):
    fig = plt.figure(figsize=(8.27, 11.69))
    fig.patch.set_facecolor("white")
    fig.text(0.07, 0.955, "AI RISK MANAGER", fontsize=8, color=ACCENT, weight="bold")
    fig.text(0.07, 0.93, title, fontsize=17, color=INK, weight="bold")
    fig.text(0.07, 0.91, subtitle, fontsize=9, color=MUTED)
    fig.add_artist(plt.Line2D([0.07, 0.93], [0.895, 0.895], color=RULE, linewidth=1))
    fig.text(0.93, 0.03, f"Page {page_no}", fontsize=7.5, color=MUTED, ha="right")
    fig.text(0.07, 0.03, "Decision-support output. Model scores are not proof of fraud.", fontsize=7.5, color=MUTED)
    return fig


def _table(fig, rect, rows: list[tuple[str, str]], header: tuple[str, str] | None = None) -> None:
    ax = fig.add_axes(rect)
    ax.axis("off")
    cells = [list(map(str, row)) for row in rows]
    table = ax.table(cellText=cells, colLabels=list(header) if header else None, loc="upper left", cellLoc="left", colLoc="left")
    table.auto_set_font_size(False)
    table.set_fontsize(8.5)
    table.scale(1, 1.45)
    for (r, _), cell in table.get_celld().items():
        cell.set_edgecolor(RULE)
        cell.set_text_props(color=INK)
        if header and r == 0:
            cell.set_facecolor("#f3f1ec")
            cell.set_text_props(weight="bold", color=INK)


def risk_summary_pdf(*, user_name: str, bundle, evaluation: Evaluation, activity: pd.DataFrame,
                     cases: pd.DataFrame, feedback: pd.DataFrame) -> bytes:
    generated = datetime.now().astimezone().strftime("%d %b %Y, %H:%M %Z")
    buffer = io.BytesIO()
    with PdfPages(buffer) as pdf:
        fig = _page(pdf, "Risk Summary Report", f"Generated {generated} · Prepared for {user_name}", 1)
        fig.text(0.07, 0.865, "1. Workspace activity (application analyses, not a bank ledger)", fontsize=10.5, weight="bold", color=INK)
        counts = activity["risk_category"].value_counts() if not activity.empty else pd.Series(dtype=int)
        activity_rows = [("Transactions scored", f"{len(activity):,}"),
                         ("Flagged by model (probability ≥ threshold)", f"{int(activity['flagged'].sum()) if not activity.empty else 0:,}")]
        activity_rows += [(f"{category} risk", f"{int(counts.get(category, 0)):,}") for category in RISK_CATEGORIES]
        _table(fig, [0.07, 0.66, 0.4, 0.19], activity_rows)
        ax = fig.add_axes([0.56, 0.68, 0.37, 0.16])
        values = [int(counts.get(c, 0)) for c in RISK_CATEGORIES]
        bars = ax.barh(list(RISK_CATEGORIES)[::-1], values[::-1], color=[RISK_HEX[c] for c in RISK_CATEGORIES][::-1], height=0.6)
        ax.bar_label(bars, labels=[f"{v:,}" for v in values[::-1]], padding=3, fontsize=8, color=INK)
        ax.set_title("Risk category distribution", fontsize=9, color=INK, loc="left")
        ax.tick_params(labelsize=8, colors=MUTED, length=0)
        ax.set_xticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)

        fig.text(0.07, 0.62, "2. Model evaluation (held-out test set, historical)", fontsize=10.5, weight="bold", color=INK)
        model_rows = [("Model", f"{bundle.model_name} · artifact {bundle.fingerprint}"),
                      ("Test transactions / fraud cases", f"{evaluation.total:,} / {evaluation.actual_fraud:,}"),
                      ("Fraud detected", f"{evaluation.tp} of {evaluation.actual_fraud} ({evaluation.capture_rate:.2%})"),
                      ("Precision", f"{evaluation.precision:.2%}"), ("Recall", f"{evaluation.recall:.2%}"),
                      ("F1", f"{evaluation.f1:.2%}"), ("PR-AUC", f"{evaluation.pr_auc:.2%}"), ("ROC-AUC", f"{evaluation.roc_auc:.2%}"),
                      ("Decision threshold", f"{bundle.threshold:.4f} (risk score {bundle.threshold_score:.1f})")]
        _table(fig, [0.07, 0.36, 0.45, 0.24], model_rows)
        ax = fig.add_axes([0.6, 0.38, 0.3, 0.2])
        matrix = [[evaluation.tn, evaluation.fp], [evaluation.fn, evaluation.tp]]
        shade = [[math.log10(v + 1) for v in row] for row in matrix]
        ax.imshow(shade, cmap="Blues", vmin=0, vmax=max(max(row) for row in shade) * 1.15)
        for r in range(2):
            for c in range(2):
                dark = shade[r][c] > max(max(row) for row in shade) * 0.6
                ax.text(c, r, f"{matrix[r][c]:,}", ha="center", va="center", fontsize=10, weight="bold", color="white" if dark else INK)
        ax.set_xlabel("Shading: log scale of counts", fontsize=6.5, color=MUTED)
        ax.set_xticks([0, 1], ["Pred. legit", "Pred. fraud"], fontsize=7.5)
        ax.set_yticks([0, 1], ["Actual legit", "Actual fraud"], fontsize=7.5)
        ax.tick_params(length=0, colors=MUTED)
        ax.set_title("Confusion matrix", fontsize=9, color=INK, loc="left")
        for spine in ax.spines.values():
            spine.set_visible(False)

        fig.text(0.07, 0.31, "3. Analyst feedback", fontsize=10.5, weight="bold", color=INK)
        if feedback.empty:
            fig.text(0.07, 0.285, "No analyst feedback has been recorded yet.", fontsize=9, color=MUTED)
        else:
            verdicts = feedback["verdict"].value_counts()
            _table(fig, [0.07, 0.17, 0.45, 0.11], [(v, f"{int(n):,}") for v, n in verdicts.items()], ("Verdict", "Analyses"))
        fig.text(0.07, 0.12, "Analyst feedback is recorded separately from model predictions, is not verified ground truth,\n"
                 "and is not used to retrain the model.", fontsize=8, color=MUTED)
        pdf.savefig(fig)
        plt.close(fig)

        fig = _page(pdf, "Investigation Details", "Analyses in the review queue, escalated, reviewed, or with notes/feedback", 2)
        if cases.empty:
            fig.text(0.07, 0.86, "No investigation cases yet.", fontsize=9.5, color=MUTED)
        else:
            shown = cases.head(32)
            rows = [(r.analysis_id, pd.Timestamp(r.created_at).tz_convert(None).strftime("%Y-%m-%d %H:%M"), f"{r.amount:,.2f}",
                     f"{r.risk_score:.1f}", r.risk_category, r.review_status, r.analyst_verdict or "—")
                    for r in shown.itertuples()]
            ax = fig.add_axes([0.07, 0.1, 0.86, 0.77])
            ax.axis("off")
            table = ax.table(cellText=rows, colLabels=["Analysis ID", "Created (UTC)", "Amount", "Score", "Risk", "Status", "Verdict"],
                             loc="upper left", cellLoc="left", colLoc="left")
            table.auto_set_font_size(False)
            table.set_fontsize(7.5)
            table.scale(1, 1.5)
            for (r, _), cell in table.get_celld().items():
                cell.set_edgecolor(RULE)
                if r == 0:
                    cell.set_facecolor("#f3f1ec")
                    cell.set_text_props(weight="bold")
            if len(cases) > len(shown):
                fig.text(0.07, 0.07, f"Showing {len(shown)} of {len(cases)} cases. Export the investigation CSV for the full list.", fontsize=8, color=MUTED)
        pdf.savefig(fig)
        plt.close(fig)
    return buffer.getvalue()
