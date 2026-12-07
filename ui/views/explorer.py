"""Pattern Explorer: compare fraud and legitimate transactions in the historical labeled dataset."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from services import repository as repo
from services.dataset import FEATURES, amount_band_rates, class_summary, correlation_matrix, feature_separation, filter_frame, row_id
from services.reports import to_csv_bytes
from src.risk_engine import probability_to_risk
from ui import charts
from ui.components import Metric, card, card_title, empty_state, metric_strip, note, page_header, section, table_height
from ui.nav import go
from ui.state import bundle, dataset, user

SCOPES = {"All labeled transactions": "all", "Held-out test set (with model scores)": "test"}
LABELS = {"All": "all", "Fraud": "fraud", "Legitimate": "legitimate"}
EXPORT_LIMIT = 50_000
TABLE_LIMIT = 1_000


def _load_into_analyze(row: pd.Series, label: str) -> None:
    for name in FEATURES:
        st.session_state[f"tx_{name}"] = float(row[name])
    st.session_state["tx_loaded"] = label
    st.session_state.pop("tx_result", None)
    go("analyze")


def render() -> None:
    me = user()
    page_header("Pattern Explorer", "Compare fraud and legitimate transactions in the historical labeled dataset.")
    frame, problem = dataset()
    if frame is None:
        with card("ex-missing"):
            empty_state("scatter_plot", "The labeled dataset is not on this machine", problem or "")
        return
    with card("ex-filters"):
        a, b, c, d = st.columns([1.6, 1, 0.8, 0.8], vertical_alignment="bottom")
        scope = a.segmented_control("Scope", list(SCOPES), default="All labeled transactions", key="ex_scope", required=True)
        label = b.segmented_control("Class", list(LABELS), default="All", key="ex_label", required=True)
        amount_min = c.number_input("Min amount", min_value=0.0, value=0.0, step=10.0, key="ex_min")
        amount_max = d.number_input("Max amount", min_value=0.0, value=float(np.ceil(frame["Amount"].max())), step=10.0, key="ex_max")
    view = filter_frame(frame, scope=SCOPES[scope], label=LABELS[label], amount_min=amount_min, amount_max=amount_max)
    if amount_min > amount_max:
        st.warning("The minimum amount is above the maximum amount.")
    section("Transactions in view", f"{'Held-out test split' if SCOPES[scope] == 'test' else 'OpenML 1597'} · historical, labeled")
    fraud = int(view["Class"].sum())
    summary = class_summary(view).set_index("class")
    fmt = lambda v: "—" if pd.isna(v) else f"{v:,.2f}"  # noqa: E731
    metric_strip([
        Metric("Transactions", f"{len(view):,}", f"of {len(frame):,} in the dataset"),
        Metric("Fraud", f"{fraud:,}", f"{fraud / len(view):.3%} of view" if len(view) else "—"),
        Metric("Median amount · fraud", fmt(summary.loc["Fraud", "median_amount"]), f"Mean {fmt(summary.loc['Fraud', 'mean_amount'])}"),
        Metric("Median amount · legitimate", fmt(summary.loc["Legitimate", "median_amount"]), f"Mean {fmt(summary.loc['Legitimate', 'mean_amount'])}"),
        Metric("Zero-amount share · fraud", "—" if pd.isna(summary.loc["Fraud", "zero_amount_share"]) else f"{summary.loc['Fraud', 'zero_amount_share']:.1%}",
               "Amount exactly 0"),
    ])
    if view.empty:
        with card("ex-empty"):
            empty_state("filter_alt_off", "No transactions match", "Widen the amount range or change the class filter.")
        return

    left, right = st.columns(2, gap="medium")
    with left, card("ex-amount"):
        card_title("Amount distribution by class", "Share of each class's transactions per amount range")
        charts.show(charts.amount_by_class(view), key="ex_amount")
    with right, card("ex-bands"):
        card_title("Fraud rate by amount band", "Bars: transactions (log scale) · line: share that is fraud")
        charts.show(charts.band_fraud_rates(amount_band_rates(view)), key="ex_bands")

    section("Feature patterns", "Anonymized PCA components V1–V28 and Amount")
    separation = feature_separation(view) if view["Class"].nunique() == 2 else pd.DataFrame()
    left, right = st.columns([1, 1], gap="medium")
    with left, card("ex-feature"):
        default = separation["feature"].iloc[0] if not separation.empty else "V14"
        st.session_state.setdefault("ex_feature", default)
        feature = st.selectbox("Feature", FEATURES, key="ex_feature")
        card_title(f"{feature} by class", "Distribution of the selected feature for fraud and legitimate rows")
        charts.show(charts.feature_by_class(view, feature), key="ex_feature_chart")
    with right, card("ex-separation"):
        card_title("Features that separate fraud from legitimate", "Standardized mean difference in this view — red: higher for fraud")
        if separation.empty:
            empty_state("compare_arrows", "Needs both classes", "Choose 'All' in the class filter to compare fraud with legitimate rows.")
        else:
            charts.show(charts.effect_sizes(separation), key="ex_effects")
    if not separation.empty:
        with card("ex-corr"):
            top = separation["feature"].head(10).tolist()
            card_title("Correlation among the most separating features", "Pearson correlation within the current view")
            charts.show(charts.correlation_heatmap(correlation_matrix(view, top)), key="ex_corr")
            st.caption("V1–V28 are principal components, so they are uncorrelated across the full dataset by construction; correlations "
                       "that appear inside a filtered view (for example fraud-only) describe that subset. Association is not causation.")

    section("Transactions", "Identified by source-file row (DS-…); the dataset has no customer, merchant, time, or location fields")
    with card("ex-table"):
        has_scores = bool(view["in_test"].any())
        ordered = view.sort_values("probability", ascending=False) if has_scores and SCOPES[scope] == "test" else view.sort_values("Amount", ascending=False)
        shown = ordered.head(TABLE_LIMIT)
        thresholds = bundle().risk_thresholds
        table = pd.DataFrame({
            "Row": [row_id(i) for i in shown.index],
            "Amount": shown["Amount"],
            "Class": shown["Class"].map({1: "Fraud", 0: "Legitimate"}),
            "Model risk score": (shown["probability"] * 100).round(2),
            "Risk": [probability_to_risk(float(p), thresholds).category if not np.isnan(p) else "—" for p in shown["probability"]],
        })
        card_title(f"Top {len(shown):,} of {len(view):,}", "Highest model score first (held-out scope) or largest amount first · select a row to analyze it")
        event = st.dataframe(table, hide_index=True, on_select="rerun", selection_mode="single-row", height=table_height(len(table), 420),
                             key=f"ex_rows_{len(view)}_{scope}_{label}",
                             column_config={"Amount": st.column_config.NumberColumn(format="%.2f"),
                                            "Model risk score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.1f",
                                                                                               help="Held-out test rows only; others were not scored")})
        a, b = st.columns(2)
        if event.selection.rows:
            row_index = shown.index[event.selection.rows[0]]
            row = frame.loc[row_index]
            label_text = f"Dataset row {row_id(row_index)} · actual label: {'fraud' if row['Class'] == 1 else 'legitimate'}"
            if a.button(f"Analyze {row_id(row_index)}", type="primary", icon=":material/query_stats:", width="stretch"):
                _load_into_analyze(row, label_text)
        else:
            a.button("Select a row to analyze it", disabled=True, width="stretch", icon=":material/query_stats:")
        export = view.head(EXPORT_LIMIT)

        def build_export() -> bytes:
            out = export[FEATURES + ["Class"]].copy()
            out.insert(0, "row_id", [row_id(i) for i in export.index])
            out["model_probability"] = export["probability"]
            return to_csv_bytes(out)

        b.download_button(f"Export view (CSV, {len(export):,} rows)", data=build_export, file_name="pattern_explorer_view.csv", mime="text/csv",
                          icon=":material/download:", width="stretch", on_click=repo.log_export, args=(me.id, f"explorer_csv ({len(export)} rows)"))
        if len(view) > EXPORT_LIMIT:
            st.caption(f"Exports include the first {EXPORT_LIMIT:,} rows of the view; narrow the filters to export a specific subset.")
    note("Historical data from OpenML dataset 1597 (ULB credit-card transactions). It is separate from transactions scored in this "
         "application. Statistics describe association in this dataset, not causes of fraud.", "Scope.")
