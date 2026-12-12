"""Demo mode uses real, correctly labelled held-out rows; navigation keeps older page keys working."""
import numpy as np
import pandas as pd
import pytest

from services.batch import read_csv_bytes, validate_batch
from services.demo import DEMO_PATH, demo_batch, demo_transactions
from services.evaluation import load_heldout
from services.inference import load_bundle, score_frame


@pytest.fixture(scope="module")
def bundle():
    return load_bundle()


def test_demo_rows_score_live_exactly_as_in_the_verified_heldout_file(bundle):
    if not DEMO_PATH.exists():
        pytest.skip("models/demo_transactions.json not built")
    demos = demo_transactions(bundle)
    assert len(demos) >= 4
    heldout = load_heldout(expected_fingerprint=bundle.fingerprint).frame.set_index("row")
    rows = pd.DataFrame([d.features for d in demos])[bundle.raw_columns]
    live = score_frame(bundle, rows)
    for demo, probability in zip(demos, live["probability"]):
        assert demo.source_row in heldout.index, "demo rows must come from the held-out test split"
        assert int(heldout.loc[demo.source_row, "actual"]) == demo.actual_label
        assert np.isclose(probability, heldout.loc[demo.source_row, "probability"], rtol=0, atol=1e-9)


def test_demo_scenarios_cover_correct_and_incorrect_outcomes(bundle):
    if not DEMO_PATH.exists():
        pytest.skip("models/demo_transactions.json not built")
    demos = demo_transactions(bundle)
    flagged = score_frame(bundle, pd.DataFrame([d.features for d in demos])[bundle.raw_columns])["flagged"].tolist()
    outcomes = {(bool(f), d.actual_label == 1) for f, d in zip(flagged, demos)}
    assert {(True, True), (False, False), (True, False), (False, True)} <= outcomes  # caught, cleared, false alarm, missed


def test_demo_batch_passes_validation_without_labels(bundle):
    batch = demo_batch(bundle)
    if batch is None:
        pytest.skip("models/demo_batch.csv.gz not built")
    data, note = batch
    frame = read_csv_bytes(data, 10_000)
    assert "Class" not in frame.columns
    result = validate_batch(frame, bundle.raw_columns)
    assert result.rejected.empty and len(result.valid) == len(frame) > 0
    assert "held-out" in note.lower()


def test_demo_falls_back_to_saved_samples_for_another_model(bundle, monkeypatch):
    import services.demo as demo

    monkeypatch.setattr(demo, "DEMO_PATH", demo.DEMO_PATH.with_name("missing_demo.json"))
    fallback = demo.demo_transactions(bundle)
    assert [d.actual_label for d in fallback] == [0, 1]
    assert demo.demo_batch(bundle) is None


@pytest.mark.parametrize(("text", "count", "amount", "ok"), [
    (", ".join(["0.5"] * 28), 28, None, True),
    ("\n".join(["1"] * 28 + ["149.62"]), 28, 149.62, True),
    ("1 2 3", None, None, False),
    (", ".join(["x"] * 28), None, None, False),
    (", ".join(["1"] * 28 + ["-5"]), None, None, False),
])
def test_pasted_component_values_are_parsed_strictly(text, count, amount, ok):
    from services.inputs import parse_components

    components, parsed_amount, problem = parse_components(text)
    assert (problem is None) is ok
    if ok:
        assert len(components) == count and parsed_amount == amount


def test_retired_pages_resolve_to_their_new_section():
    from ui.routes import ITEMS, resolve

    assert resolve("investigation") == ("alerts", {"inv_view": "Cases"})
    assert resolve("audit") == ("alerts", {"inv_view": "Audit trail"})
    assert resolve("simulator") == ("insights", {"mi_view": "Threshold trade-off"})
    assert resolve("performance")[0] == "insights" and resolve("reports")[0] == "overview"
    assert resolve("unknown-page") == ("overview", {})
    assert [k for k, item in ITEMS.items() if item.in_sidebar] == ["overview", "analyze", "batch", "alerts", "insights"]


def test_every_stored_landing_preference_still_opens_a_page():
    from services.settings import LANDING_PAGES
    from ui.routes import ITEMS, resolve

    for key in LANDING_PAGES:
        assert resolve(key)[0] in ITEMS
