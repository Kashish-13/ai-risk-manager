"""Threshold analysis on the held-out test set.

`reports/metrics/heldout_scores.csv.gz` holds the saved pipeline's fraud probability for every
held-out test transaction, produced by `scripts/build_heldout_scores.py` without retraining.
That script only writes the file when the reproduced confusion matrix at the production
threshold equals the saved `test_metrics.json`, so the simulator starts from the same numbers
the model was evaluated with. A transaction is flagged when probability >= threshold,
exactly as in inference; precision/recall/F1 use zero_division=0 like `src/evaluate.py`.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from services.settings import HELDOUT_MANIFEST_PATH, HELDOUT_SCORES_PATH


class EvaluationDataError(RuntimeError):
    """The held-out score file is missing, malformed, or does not match the loaded model."""


@dataclass(frozen=True)
class Confusion:
    threshold: float
    tp: int
    fp: int
    tn: int
    fn: int

    @property
    def flagged(self) -> int:
        return self.tp + self.fp

    @property
    def total(self) -> int:
        return self.tp + self.fp + self.tn + self.fn

    @property
    def precision(self) -> float:
        return self.tp / self.flagged if self.flagged else 0.0

    @property
    def recall(self) -> float:
        positives = self.tp + self.fn
        return self.tp / positives if positives else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    @property
    def false_positive_rate(self) -> float:
        negatives = self.fp + self.tn
        return self.fp / negatives if negatives else 0.0

    @property
    def flag_rate(self) -> float:
        return self.flagged / self.total if self.total else 0.0

    def as_dict(self) -> dict:
        return {**asdict(self), "precision": self.precision, "recall": self.recall, "f1": self.f1,
                "flagged": self.flagged, "false_positive_rate": self.false_positive_rate}


@dataclass(frozen=True)
class HeldoutScores:
    frame: pd.DataFrame  # columns: row (dataset row index), probability, actual (0/1)
    manifest: dict

    @property
    def probabilities(self) -> np.ndarray:
        return self.frame["probability"].to_numpy()

    @property
    def labels(self) -> np.ndarray:
        return self.frame["actual"].to_numpy()


def confusion_at(probabilities: np.ndarray, labels: np.ndarray, threshold: float) -> Confusion:
    predicted = np.asarray(probabilities) >= threshold
    actual = np.asarray(labels).astype(bool)
    return Confusion(
        threshold=float(threshold),
        tp=int(np.sum(predicted & actual)), fp=int(np.sum(predicted & ~actual)),
        tn=int(np.sum(~predicted & ~actual)), fn=int(np.sum(~predicted & actual)),
    )


def threshold_sweep(probabilities: np.ndarray, labels: np.ndarray, thresholds: np.ndarray) -> pd.DataFrame:
    """Confusion counts and metrics at each threshold, computed by sorting (exact, O(n log n))."""
    probs = np.asarray(probabilities, dtype=float)
    actual = np.asarray(labels).astype(bool)
    order = np.argsort(probs)
    sorted_probs, sorted_actual = probs[order], actual[order]
    # Fraud cases at or above each sorted position (suffix sums).
    fraud_suffix = np.concatenate([np.cumsum(sorted_actual[::-1])[::-1], [0]])
    first = np.searchsorted(sorted_probs, thresholds, side="left")  # first index with p >= threshold
    flagged = len(probs) - first
    tp = fraud_suffix[first]
    positives = int(actual.sum())
    fp = flagged - tp
    fn = positives - tp
    tn = len(probs) - positives - fp
    with np.errstate(divide="ignore", invalid="ignore"):
        precision = np.where(flagged > 0, tp / np.maximum(flagged, 1), 0.0)
        recall = np.where(positives > 0, tp / max(positives, 1), 0.0)
        f1 = np.where(precision + recall > 0, 2 * precision * recall / np.maximum(precision + recall, 1e-12), 0.0)
    return pd.DataFrame({"threshold": thresholds, "precision": precision, "recall": recall, "f1": f1,
                         "tp": tp, "fp": fp, "tn": tn, "fn": fn, "flagged": flagged})


def default_grid() -> np.ndarray:
    """Dense near 1.0, where this model's decision boundary lives."""
    coarse = np.linspace(0.01, 0.90, 90)
    fine = np.linspace(0.90, 0.9995, 400)
    return np.unique(np.round(np.concatenate([coarse, fine]), 6))


def load_heldout(path: Path = HELDOUT_SCORES_PATH, manifest_path: Path = HELDOUT_MANIFEST_PATH,
                 expected_fingerprint: str | None = None) -> HeldoutScores:
    if not path.exists() or not manifest_path.exists():
        raise EvaluationDataError("Held-out scores have not been generated. Run: python scripts/build_heldout_scores.py")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        frame = pd.read_csv(path, dtype={"row": "int64", "probability": "float64", "actual": "int8"})
    except (OSError, ValueError) as exc:
        raise EvaluationDataError(f"Held-out scores could not be read: {exc}") from exc
    if list(frame.columns) != ["row", "probability", "actual"] or frame.empty:
        raise EvaluationDataError("Held-out scores file has an unexpected format.")
    if not frame["actual"].isin([0, 1]).all() or not frame["probability"].between(0, 1).all():
        raise EvaluationDataError("Held-out scores contain invalid labels or probabilities.")
    if expected_fingerprint and manifest.get("model_fingerprint") != expected_fingerprint:
        raise EvaluationDataError(
            f"Held-out scores were produced by model {manifest.get('model_fingerprint')}, but the loaded model is "
            f"{expected_fingerprint}. Regenerate them with: python scripts/build_heldout_scores.py")
    return HeldoutScores(frame=frame, manifest=manifest)


def matches_saved_metrics(scores: HeldoutScores, threshold: float, saved_test_metrics: dict) -> bool:
    c = confusion_at(scores.probabilities, scores.labels, threshold)
    return [[c.tn, c.fp], [c.fn, c.tp]] == saved_test_metrics.get("confusion_matrix")


def tradeoff_summary(current: Confusion, proposed: Confusion) -> str:
    """Plain-language description of what moving the threshold changes on the held-out set."""
    if abs(proposed.threshold - current.threshold) < 1e-9:
        return "The proposed threshold equals the production threshold."
    caught = proposed.tp - current.tp
    false_alerts = proposed.fp - current.fp
    direction = "Lowering" if proposed.threshold < current.threshold else "Raising"
    caught_text = (f"catches {caught:,} more fraud case{'s' if caught != 1 else ''}" if caught > 0 else
                   f"misses {-caught:,} more fraud case{'s' if caught != -1 else ''}" if caught < 0 else "catches the same fraud cases")
    alert_text = (f"raises {false_alerts:,} more false alert{'s' if false_alerts != 1 else ''}" if false_alerts > 0 else
                  f"raises {-false_alerts:,} fewer false alert{'s' if false_alerts != -1 else ''}" if false_alerts < 0 else
                  "raises the same number of false alerts")
    return (f"{direction} the threshold from {current.threshold:.4f} to {proposed.threshold:.4f} {caught_text} and {alert_text} "
            f"on these {proposed.total:,} held-out transactions (recall {current.recall:.1%} → {proposed.recall:.1%}, "
            f"precision {current.precision:.1%} → {proposed.precision:.1%}).")
