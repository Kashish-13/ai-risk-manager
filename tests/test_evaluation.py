"""Threshold simulation, held-out score artifact, scenarios, and dataset exploration."""
import json

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score

from services import auth
from services import repository as repo
from services.dataset import amount_band_rates, attach_scores, class_summary, feature_separation, filter_frame, row_id
from services.evaluation import (EvaluationDataError, HeldoutScores, confusion_at, load_heldout, matches_saved_metrics,
                                 threshold_sweep, tradeoff_summary)
from services.inference import load_bundle


@pytest.fixture(scope="module")
def bundle():
    return load_bundle()


@pytest.fixture(scope="module")
def heldout(bundle):
    return load_heldout(expected_fingerprint=bundle.fingerprint)


def test_heldout_scores_reproduce_the_saved_test_metrics(bundle, heldout):
    assert len(heldout.frame) == bundle.metadata["split_sizes"]["test"]
    assert int(heldout.labels.sum()) == bundle.metadata["split_fraud_counts"]["test"]
    assert heldout.manifest["model_fingerprint"] == bundle.fingerprint == "a3937118e023"
    assert matches_saved_metrics(heldout, bundle.threshold, bundle.test_metrics)
    c = confusion_at(heldout.probabilities, heldout.labels, bundle.threshold)
    saved = bundle.test_metrics
    assert (c.precision, c.recall, c.f1) == pytest.approx((saved["precision"], saved["recall"], saved["f1"]), abs=1e-15)


@pytest.mark.parametrize("threshold", [0.05, 0.5, 0.9, 0.9377919435501099, 0.99])
def test_confusion_matches_sklearn(heldout, threshold):
    y, p = heldout.labels, heldout.probabilities
    predicted = (p >= threshold).astype(int)
    c = confusion_at(p, y, threshold)
    assert [[c.tn, c.fp], [c.fn, c.tp]] == confusion_matrix(y, predicted, labels=[0, 1]).tolist()
    assert c.precision == pytest.approx(precision_score(y, predicted, zero_division=0))
    assert c.recall == pytest.approx(recall_score(y, predicted, zero_division=0))
    assert c.f1 == pytest.approx(f1_score(y, predicted, zero_division=0))


def test_sweep_agrees_with_pointwise_confusion(heldout):
    grid = np.array([0.01, 0.3, 0.9, 0.95, 0.999, 0.99999999])
    sweep = threshold_sweep(heldout.probabilities, heldout.labels, grid)
    for row in sweep.itertuples():
        c = confusion_at(heldout.probabilities, heldout.labels, row.threshold)
        assert (row.tp, row.fp, row.tn, row.fn) == (c.tp, c.fp, c.tn, c.fn)
        assert row.precision == pytest.approx(c.precision) and row.f1 == pytest.approx(c.f1)


def test_edge_cases_and_tradeoff_text():
    p, y = np.array([0.1, 0.2, 0.95]), np.array([0, 1, 1])
    none_flagged = confusion_at(p, y, 0.99)
    assert none_flagged.flagged == 0 and none_flagged.precision == 0.0 and none_flagged.f1 == 0.0
    lower = confusion_at(p, y, 0.15)
    text = tradeoff_summary(confusion_at(p, y, 0.5), lower)
    assert text.startswith("Lowering") and "1 more fraud case" in text


def test_loader_rejects_mismatched_model_and_bad_files(tmp_path, heldout):
    scores, manifest = tmp_path / "s.csv.gz", tmp_path / "m.json"
    with pytest.raises(EvaluationDataError, match="not been generated"):
        load_heldout(scores, manifest)
    heldout.frame.head(10).to_csv(scores, index=False, compression="gzip")
    manifest.write_text(json.dumps({"model_fingerprint": "000000000000"}))
    with pytest.raises(EvaluationDataError, match="Regenerate"):
        load_heldout(scores, manifest, expected_fingerprint="a3937118e023")
    pd.DataFrame({"row": [1], "probability": [1.5], "actual": [1]}).to_csv(scores, index=False, compression="gzip")
    with pytest.raises(EvaluationDataError, match="invalid"):
        load_heldout(scores, manifest)


def test_scenarios_are_saved_per_user_and_never_touch_production(app_db, bundle):
    me = auth.register("sim@example.com", "Sim User", "Riskdemo2026!")
    other = auth.register("other@example.com", "Other User", "Riskdemo2026!")
    metrics = {"precision": 0.9, "recall": 0.8, "f1": 0.85, "tp": 80, "fp": 9, "tn": 100, "fn": 20}
    scenario_id = repo.save_scenario(me.id, "Higher recall", 0.6, metrics, "More alerts, more fraud caught")
    assert list(repo.list_scenarios(me.id)["id"]) == [scenario_id]
    assert repo.list_scenarios(other.id).empty
    with pytest.raises(repo.RecordNotFound):
        repo.delete_scenario(other.id, scenario_id)
    with pytest.raises(ValueError):
        repo.save_scenario(me.id, "x", 1.5, metrics)
    repo.delete_scenario(me.id, scenario_id)
    assert load_bundle().threshold == bundle.threshold


def _toy_dataset():
    rng = np.random.default_rng(0)
    frame = pd.DataFrame({f"V{i}": rng.normal(size=200).astype("float32") for i in range(1, 29)})
    frame["Amount"] = np.r_[np.full(190, 20.0), np.full(10, 600.0)]
    frame["Class"] = np.r_[np.zeros(190, dtype="int8"), np.ones(10, dtype="int8")]
    frame.loc[frame["Class"] == 1, "V14"] -= 5
    return frame


def test_dataset_exploration_helpers():
    frame = _toy_dataset()
    scores = HeldoutScores(pd.DataFrame({"row": [195, 0], "probability": [0.99, 0.01], "actual": [1, 0]}), {})
    scored = attach_scores(frame, scores)
    assert scored["in_test"].sum() == 2 and scored.loc[195, "probability"] == 0.99
    assert len(filter_frame(scored, scope="test")) == 2
    assert len(filter_frame(scored, label="fraud", amount_min=500)) == 10
    summary = class_summary(frame).set_index("class")
    assert summary.loc["Fraud", "count"] == 10 and summary.loc["Fraud", "median_amount"] == 600
    bands = amount_band_rates(frame).set_index("band")
    assert bands.loc["500–1k", "fraud_rate"] == 1.0 and bands.loc["10–50", "fraud"] == 0
    separation = feature_separation(frame)
    assert separation.iloc[0]["feature"] in ("V14", "Amount")
    assert separation.set_index("feature").loc["V14", "effect_size"] < -2
    assert row_id(7) == "DS-000007"
