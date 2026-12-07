"""Model service: loads the saved training artifacts and scores transactions.

Scoring goes through the unchanged saved pipeline (`model.predict_proba`) and
`src.risk_engine.probability_to_risk`; nothing here alters features, threshold,
or preprocessing.
"""
from __future__ import annotations

import hashlib
import json
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from src.config import load_config
from src.predict import validate_prediction_input
from src.risk_engine import probability_to_risk
from services.settings import METRICS_DIR, MODELS_DIR

RISK_GUIDANCE = {
    "LOW": ("Standard processing", "The model estimates low fraud risk. No additional checks are suggested by the model."),
    "MEDIUM": ("Additional checks may be appropriate", "The model shows a moderate signal. Consider routine verification based on your policy."),
    "HIGH": ("Recommend manual verification", "The model estimates elevated fraud risk. An analyst should verify before relying on this transaction."),
    "CRITICAL": ("Escalate for investigation", "The model estimates a strong fraud signal. Escalate to an investigator for review."),
}


RESTORE_HINT = "Restore the files in models/ and reports/metrics/, then restart the app."
# Library versions that read the pickled pipeline correctly. XGBoost 3.x cannot unpickle this
# model ("input stream corrupted"). Keep these in step with the pins in requirements.txt.
MODEL_RUNTIME = {"xgboost": "2.1.4", "scikit-learn": "1.8.0"}


class ArtifactError(RuntimeError):
    """Raised when saved model artifacts are missing or unreadable."""

    def __init__(self, message: str, hint: str = RESTORE_HINT) -> None:
        super().__init__(message)
        self.hint = hint


def runtime_mismatches() -> list[str]:
    """Installed libraries whose version differs from the one the saved model needs."""
    from importlib.metadata import PackageNotFoundError, version

    problems = []
    for package, required in MODEL_RUNTIME.items():
        try:
            installed = version(package)
        except PackageNotFoundError:
            installed = "not installed"
        if installed != required:
            problems.append(f"{package} {installed} (requires {required})")
    return problems


@dataclass(frozen=True)
class ModelBundle:
    model: Any
    metadata: dict
    threshold: float
    threshold_info: dict
    test_metrics: dict
    validation_comparison: dict
    importance: dict
    demos: dict
    risk_thresholds: dict
    fingerprint: str

    @property
    def raw_columns(self) -> list[str]:
        return list(self.metadata["raw_feature_columns"])

    @property
    def model_name(self) -> str:
        return str(self.metadata.get("model", "Unknown model"))

    @property
    def threshold_score(self) -> float:
        return self.threshold * 100


@dataclass(frozen=True)
class Explanation:
    base_log_odds: float
    factors: list[tuple[str, float]]


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ArtifactError(f"Required artifact is missing: {path.name}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ArtifactError(f"Could not read artifact {path.name}.") from exc
    if not isinstance(value, dict):
        raise ArtifactError(f"Invalid artifact format: {path.name}")
    return value


def load_bundle(models_dir: Path = MODELS_DIR, metrics_dir: Path = METRICS_DIR) -> ModelBundle:
    model_path = models_dir / "final_model.joblib"
    try:
        model_bytes = model_path.read_bytes()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model = joblib.load(model_path)
    except FileNotFoundError as exc:
        raise ArtifactError("Required artifact is missing: final_model.joblib") from exc
    except Exception as exc:  # joblib can raise many unpickling errors
        if mismatches := runtime_mismatches():
            raise ArtifactError(
                f"final_model.joblib could not be loaded with the installed libraries: {'; '.join(mismatches)}. "
                f"The model file itself may be intact ({exc}).",
                hint="Install the pinned versions with `pip install -r requirements.txt` in this environment, then restart the app.",
            ) from exc
        raise ArtifactError(f"Could not load final_model.joblib: {exc}") from exc
    threshold_info = _read_json(models_dir / "threshold.json")
    try:
        return ModelBundle(
            model=model,
            metadata=_read_json(models_dir / "model_metadata.json"),
            threshold=float(threshold_info["fraud_decision_threshold"]),
            threshold_info=threshold_info,
            test_metrics=_read_json(metrics_dir / "test_metrics.json"),
            validation_comparison=_read_json(metrics_dir / "model_comparison.json"),
            importance=_read_json(metrics_dir / "feature_importance.json"),
            demos=_read_json(models_dir / "demo_samples.json"),
            risk_thresholds=load_config().risk_thresholds,
            fingerprint=hashlib.sha256(model_bytes).hexdigest()[:12],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ArtifactError(f"Model artifacts are incomplete: {exc}") from exc


def score_frame(bundle: ModelBundle, frame: pd.DataFrame) -> pd.DataFrame:
    """Score validated raw rows; returns probability, risk_score, risk_category, flagged."""
    rows = validate_prediction_input(frame, bundle.raw_columns)
    probabilities = np.asarray(bundle.model.predict_proba(rows))[:, 1].astype(float)
    assessments = [probability_to_risk(float(p), bundle.risk_thresholds) for p in probabilities]
    return pd.DataFrame(
        {
            "probability": [a.probability for a in assessments],
            "risk_score": [a.score for a in assessments],
            "risk_category": [a.category for a in assessments],
            "flagged": probabilities >= bundle.threshold,
        },
        index=frame.index,
    )


def explain_row(bundle: ModelBundle, row: pd.DataFrame, top_n: int = 8) -> Explanation | None:
    """Exact TreeSHAP contributions (log-odds) from XGBoost's built-in `pred_contribs`.

    Contributions of Amount and its derived transforms are summed into one
    "Amount" factor; SHAP values are additive, so the sum stays exact.
    Returns None when the fitted estimator is not an XGBoost model.
    """
    try:
        import xgboost as xgb
    except ImportError:
        return None
    estimator = bundle.model.steps[-1][1] if hasattr(bundle.model, "steps") else None
    if estimator is None or not hasattr(estimator, "get_booster"):
        return None
    explanations = _treeshap(bundle, estimator, xgb, row, top_n)
    return explanations[0]


def explain_rows(bundle: ModelBundle, frame: pd.DataFrame, top_n: int = 8) -> dict:
    """TreeSHAP explanations for several rows at once, keyed by the frame's index (empty if not XGBoost)."""
    try:
        import xgboost as xgb
    except ImportError:
        return {}
    estimator = bundle.model.steps[-1][1] if hasattr(bundle.model, "steps") else None
    if estimator is None or not hasattr(estimator, "get_booster") or frame.empty:
        return {}
    return dict(zip(frame.index, _treeshap(bundle, estimator, xgb, frame, top_n)))


def _treeshap(bundle: ModelBundle, estimator, xgb, frame: pd.DataFrame, top_n: int) -> list[Explanation]:
    validated = validate_prediction_input(frame, bundle.raw_columns)
    transformed = bundle.model[:-1].transform(validated)
    names = [str(name).split("__", 1)[-1] for name in bundle.model[-2].get_feature_names_out()]
    matrix = estimator.get_booster().predict(xgb.DMatrix(np.asarray(transformed)), pred_contribs=True)
    out = []
    for contributions in matrix:
        grouped: dict[str, float] = {}
        for name, value in zip(names, contributions[:-1]):
            label = "Amount" if name.startswith("Amount") else name
            grouped[label] = grouped.get(label, 0.0) + float(value)
        ordered = sorted(grouped.items(), key=lambda item: abs(item[1]), reverse=True)[:top_n]
        out.append(Explanation(base_log_odds=float(contributions[-1]), factors=ordered))
    return out


def guidance(category: str) -> tuple[str, str]:
    return RISK_GUIDANCE[category]
