"""The app must score with the unchanged saved pipeline and report the saved metrics exactly."""
import json
import math

import numpy as np
import pandas as pd
import pytest

from services.analytics import evaluation_from_metrics
from services.inference import explain_row, load_bundle, score_frame
from services.settings import METRICS_DIR, MODELS_DIR
from src.predict import load_prediction_artifacts, score_raw_transactions


@pytest.fixture(scope="module")
def bundle():
    return load_bundle()


def demo_frame(bundle):
    return pd.DataFrame([bundle.demos["low_risk"]["features"], bundle.demos["high_risk"]["features"]])[bundle.raw_columns]


def test_bundle_reads_the_saved_artifacts(bundle):
    threshold = json.loads((MODELS_DIR / "threshold.json").read_text())["fraud_decision_threshold"]
    assert bundle.threshold == threshold
    assert bundle.model_name == "XGBoost"
    assert len(bundle.raw_columns) == 29 and "Amount" in bundle.raw_columns
    assert len(bundle.fingerprint) == 12


def test_displayed_metrics_equal_artifact_values(bundle):
    saved = json.loads((METRICS_DIR / "test_metrics.json").read_text())
    ev = evaluation_from_metrics(bundle.test_metrics)
    assert (ev.precision, ev.recall, ev.f1, ev.roc_auc, ev.pr_auc) == (
        saved["precision"], saved["recall"], saved["f1"], saved["roc_auc"], saved["pr_auc"])
    assert [[ev.tn, ev.fp], [ev.fn, ev.tp]] == saved["confusion_matrix"]
    assert ev.precision == pytest.approx(ev.tp / (ev.tp + ev.fp))
    assert ev.recall == pytest.approx(ev.capture_rate)


def test_scores_match_the_original_prediction_path(bundle):
    frame = demo_frame(bundle)
    service = score_frame(bundle, frame)
    model, metadata, threshold = load_prediction_artifacts(MODELS_DIR)
    original = score_raw_transactions(model, frame, metadata, bundle.risk_thresholds)
    assert service["probability"].tolist() == [a.probability for a in original]
    assert service["risk_category"].tolist() == [a.category for a in original]
    assert service["flagged"].tolist() == [a.probability >= threshold for a in original]
    assert service["risk_category"].tolist() == ["LOW", "CRITICAL"]


def test_predictions_are_deterministic(bundle):
    frame = demo_frame(bundle)
    first, second = score_frame(bundle, frame), score_frame(bundle, frame.copy())
    pd.testing.assert_frame_equal(first, second)


def test_treeshap_contributions_reconstruct_the_probability(bundle):
    row = demo_frame(bundle).iloc[[1]]
    explanation = explain_row(bundle, row, top_n=100)
    log_odds = explanation.base_log_odds + sum(value for _, value in explanation.factors)
    probability = float(score_frame(bundle, row)["probability"].iloc[0])
    assert 1 / (1 + math.exp(-log_odds)) == pytest.approx(probability, rel=1e-4)
    names = [name for name, _ in explanation.factors]
    assert "Amount" in names and not any(name.startswith("Amount_") for name in names)


def test_schema_mismatch_is_rejected(bundle):
    with pytest.raises(ValueError, match="schema mismatch"):
        score_frame(bundle, demo_frame(bundle).drop(columns=["V5"]))
    with pytest.raises(ValueError):
        score_frame(bundle, demo_frame(bundle).assign(Extra=np.ones(2)))
