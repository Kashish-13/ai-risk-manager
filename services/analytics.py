"""Derived views of the saved held-out evaluation artifacts."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Evaluation:
    tn: int
    fp: int
    fn: int
    tp: int
    precision: float
    recall: float
    f1: float
    roc_auc: float
    pr_auc: float
    threshold: float

    @property
    def total(self) -> int:
        return self.tn + self.fp + self.fn + self.tp

    @property
    def actual_fraud(self) -> int:
        return self.tp + self.fn

    @property
    def actual_legitimate(self) -> int:
        return self.tn + self.fp

    @property
    def alerts(self) -> int:
        return self.tp + self.fp

    @property
    def capture_rate(self) -> float:
        return self.tp / self.actual_fraud if self.actual_fraud else 0.0

    @property
    def false_positive_rate(self) -> float:
        return self.fp / self.actual_legitimate if self.actual_legitimate else 0.0


def evaluation_from_metrics(test_metrics: dict) -> Evaluation:
    (tn, fp), (fn, tp) = test_metrics["confusion_matrix"]
    return Evaluation(
        tn=int(tn), fp=int(fp), fn=int(fn), tp=int(tp),
        precision=float(test_metrics["precision"]),
        recall=float(test_metrics["recall"]),
        f1=float(test_metrics["f1"]),
        roc_auc=float(test_metrics["roc_auc"]),
        pr_auc=float(test_metrics["pr_auc"]),
        threshold=float(test_metrics["decision_threshold"]),
    )
