"""Threshold Simulator: what-if analysis of the decision threshold on the labeled held-out test set."""
from __future__ import annotations

from html import escape

import numpy as np
import streamlit as st

from services import repository as repo
from services.evaluation import confusion_at, default_grid, threshold_sweep, tradeoff_summary
from ui import charts
from ui.components import card, card_title, empty_state, html, local_time, note, page_header, section, table_height
from ui.state import bundle, heldout, user
from ui.theme import palette

PRESETS = [("Production", None), ("0.50", 0.5), ("0.80", 0.8), ("0.95", 0.95), ("0.99", 0.99)]


def _set_threshold(value: float) -> None:
    st.session_state["sim_slider"] = float(value)
    st.session_state["sim_number"] = float(value)


def _from_slider() -> None:
    st.session_state["sim_number"] = float(st.session_state["sim_slider"])


def _from_number() -> None:
    st.session_state["sim_slider"] = float(st.session_state["sim_number"])


def _delta(new: float, old: float, *, pct: bool, good_when_up: bool | None) -> str:
    diff = new - old
    if abs(diff) < (1e-9 if pct else 0.5):
        return '<td class="muted">—</td>'
    text = f"{diff * 100:+.2f} pp" if pct else f"{diff:+,.0f}"
    if good_when_up is None:
        return f"<td>{text}</td>"
    cls = "airm-delta-up" if (diff > 0) == good_when_up else "airm-delta-down"
    return f'<td class="{cls}">{text}</td>'


def _comparison(current, proposed) -> None:
    per_10k = lambda c: c.flagged / c.total * 10_000  # noqa: E731
    rows = [
        ("Precision", f"{current.precision:.2%}", f"{proposed.precision:.2%}", _delta(proposed.precision, current.precision, pct=True, good_when_up=True)),
        ("Recall (fraud caught)", f"{current.recall:.2%}", f"{proposed.recall:.2%}", _delta(proposed.recall, current.recall, pct=True, good_when_up=True)),
        ("F1 score", f"{current.f1:.2%}", f"{proposed.f1:.2%}", _delta(proposed.f1, current.f1, pct=True, good_when_up=True)),
        ("True positives", f"{current.tp:,}", f"{proposed.tp:,}", _delta(proposed.tp, current.tp, pct=False, good_when_up=True)),
        ("False positives", f"{current.fp:,}", f"{proposed.fp:,}", _delta(proposed.fp, current.fp, pct=False, good_when_up=False)),
        ("False negatives", f"{current.fn:,}", f"{proposed.fn:,}", _delta(proposed.fn, current.fn, pct=False, good_when_up=False)),
        ("True negatives", f"{current.tn:,}", f"{proposed.tn:,}", _delta(proposed.tn, current.tn, pct=False, good_when_up=True)),
        ("Total flagged", f"{current.flagged:,}", f"{proposed.flagged:,}", _delta(proposed.flagged, current.flagged, pct=False, good_when_up=None)),
        ("Alerts per 10,000 transactions", f"{per_10k(current):.1f}", f"{per_10k(proposed):.1f}",
         _delta(per_10k(proposed), per_10k(current), pct=False, good_when_up=None)),
    ]
    body = "".join(f"<tr><td>{escape(name)}</td><td>{a}</td><td>{b}</td>{d}</tr>" for name, a, b, d in rows)
    html(f'<table class="airm-compare"><thead><tr><th>Metric</th><th>Production {current.threshold:.4f}</th>'
         f'<th>Proposed {proposed.threshold:.4f}</th><th>Change</th></tr></thead><tbody>{body}</tbody></table>')


def _scenarios(me_id: int, proposed) -> None:
    with card("sim-scenarios"):
        card_title("Saved scenarios", "Keep what-if thresholds for comparison and discussion. Saving never changes the production threshold.")
        with st.form("sim-save", border=False, clear_on_submit=True):
            a, b = st.columns([1.2, 2])
            name = a.text_input("Scenario name", max_chars=80, placeholder="e.g. Higher recall for review pilot")
            text = b.text_input("Note", max_chars=500, placeholder="Why this threshold is worth considering")
            if st.form_submit_button(f"Save scenario at {proposed.threshold:.4f}", icon=":material/bookmark_add:"):
                try:
                    repo.save_scenario(me_id, name, proposed.threshold, proposed.as_dict(), text)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.toast("Scenario saved.", icon=":material/check_circle:")
                    st.rerun()
        saved = repo.list_scenarios(me_id)
        if saved.empty:
            st.caption("No saved scenarios yet.")
            return
        view = saved.assign(Saved=saved["created_at"].map(lambda v: local_time(v, "%d %b %Y, %H:%M")))
        view = view.rename(columns={"name": "Scenario", "threshold": "Threshold", "precision": "Precision", "recall": "Recall", "f1": "F1",
                                    "fp": "False positives", "fn": "Missed fraud", "note": "Note"})
        st.dataframe(view[["Scenario", "Threshold", "Precision", "Recall", "F1", "False positives", "Missed fraud", "Note", "Saved"]],
                     hide_index=True, height=table_height(len(view), 300),
                     column_config={"Threshold": st.column_config.NumberColumn(format="%.4f"),
                                    **{c: st.column_config.NumberColumn(format="percent") for c in ("Precision", "Recall", "F1")}})
        a, b, c = st.columns([2, 1, 1], vertical_alignment="bottom")
        options = {int(r.id): f"{r.name} · {r.threshold:.4f}" for r in saved.itertuples()}
        pick = a.selectbox("Scenario", list(options), format_func=options.get, label_visibility="collapsed", key="sim_pick")
        thresholds = saved.set_index("id")["threshold"].to_dict()
        b.button("Load into simulator", icon=":material/upload:", width="stretch",
                 on_click=lambda: _set_threshold(float(thresholds[st.session_state["sim_pick"]])))
        if c.button("Delete", icon=":material/delete:", width="stretch"):
            repo.delete_scenario(me_id, pick)
            st.rerun()


def render() -> None:
    me, model = user(), bundle()
    page_header("Threshold Simulator", "Explore how the decision threshold trades fraud caught against false alerts — without retraining.")
    scores, problem = heldout()
    if scores is None:
        with card("sim-missing"):
            empty_state("tune", "Held-out scores are not available", problem or "")
        return
    probs, labels = scores.probabilities, scores.labels
    production = model.threshold
    st.session_state.setdefault("sim_slider", float(production))
    st.session_state.setdefault("sim_number", float(production))

    section("Decision threshold", f"Held-out test set · {len(probs):,} labeled transactions · {int(labels.sum())} fraud", model_scope=True)
    with card("sim-controls"):
        a, b = st.columns([3, 1], vertical_alignment="bottom")
        a.slider("Proposed threshold (fraud probability)", 0.0001, 0.9999, key="sim_slider", step=0.0001, format="%.4f", on_change=_from_slider)
        b.number_input("Exact value", 0.0001, 0.9999, key="sim_number", step=0.0005, format="%.4f", on_change=_from_number)
        cols = st.columns(len(PRESETS) + 1, vertical_alignment="center")
        cols[0].caption("Presets")
        for col, (label, value) in zip(cols[1:], PRESETS):
            target = production if value is None else value
            col.button(label if value is not None else f"Production {production:.4f}", key=f"sim-preset-{label}", width="stretch",
                       on_click=_set_threshold, args=(target,), type="secondary")
    proposed_value = float(st.session_state["sim_number"])
    current = confusion_at(probs, labels, production)
    proposed = confusion_at(probs, labels, proposed_value)

    left, right = st.columns([1.15, 1], gap="medium")
    with left, card("sim-compare"):
        card_title("Production vs proposed", "Counts on the held-out test set at each threshold")
        _comparison(current, proposed)
        html(f'<div class="airm-note" style="margin-top:12px"><b>Trade-off.</b> {escape(tradeoff_summary(current, proposed))}</div>')
    with right, card("sim-cm"):
        card_title("Confusion matrix at the proposed threshold", f"Threshold {proposed.threshold:.4f} · log-scale shading")
        charts.show(charts.confusion_matrix(proposed.tn, proposed.fp, proposed.fn, proposed.tp, height=300), key="sim_cm")

    grid = np.unique(np.concatenate([default_grid(), [production, proposed_value]]))
    sweep = threshold_sweep(probs, labels, grid)
    zoom = st.segmented_control("Threshold range", ["0.90–1.00", "0.00–1.00"], default="0.90–1.00", key="sim_zoom", required=True)
    x_range = (0.9, 1.0) if zoom == "0.90–1.00" else (0.0, 1.0)
    if proposed_value < x_range[0]:
        x_range = (0.0, 1.0)
    c1, c2 = st.columns(2, gap="medium")
    with c1, card("sim-curves"):
        card_title("Precision, recall, and F1 by threshold", "Higher thresholds flag fewer transactions: precision tends to rise, recall falls")
        charts.show(charts.threshold_curves(sweep, production, proposed_value, x_range), key="sim_curves")
    with c2, card("sim-volume"):
        card_title("Alert volume by threshold", "Fraud caught and false alerts raised — the review workload the threshold implies")
        charts.show(charts.alert_volume(sweep, production, proposed_value, x_range), key="sim_volume")
    p = palette()
    c3, c4 = st.columns([1, 1], gap="medium")
    with c3, card("sim-pr"):
        card_title("Precision–recall trade-off", "Every threshold is a point on this curve")
        charts.show(charts.pr_curve(sweep, [("Production", current.recall, current.precision, p["text_2"]),
                                            ("Proposed", proposed.recall, proposed.precision, p["accent"])]), key="sim_pr")
    with c4, card("sim-read"):
        card_title("How to read this")
        st.markdown(
            "- **No threshold is universally better.** Lowering it catches more fraud but raises more false alerts; raising it does the "
            "reverse. The right choice depends on the cost of a missed fraud versus the cost of reviewing a false alert.\n"
            f"- **Production stays at {production:.4f}.** It was chosen on *validation* data (maximum F1) during training. This page "
            "never changes it, and saved scenarios are for comparison only.\n"
            "- **These are test-set numbers.** The held-out set was already used for the final evaluation. Choosing a threshold by "
            "optimising on it would overstate performance; a production change should be re-selected on validation data and re-evaluated.\n"
            "- **Small fraud counts.** With 99 fraud cases, one case moves recall by about 1 percentage point.")
    _scenarios(me.id, proposed)
    note(f"Probabilities come from the unchanged saved pipeline (fingerprint {model.fingerprint}) on the reproduced held-out split; "
         "the file is verified to reproduce the saved confusion matrix exactly. A transaction is flagged when its probability is at or "
         "above the threshold, as in production scoring.", "Data provenance.")
