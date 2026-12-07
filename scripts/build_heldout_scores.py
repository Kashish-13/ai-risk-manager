"""Score the reproduced held-out test split with the saved model (no retraining).

Rebuilds the exact train/validation/test split used by `scripts/train_model.py` (same
config, seed, and duplicate-group stratification), scores the test rows with the unchanged
`models/final_model.joblib`, and writes:

  reports/metrics/heldout_scores.csv.gz          row, probability, actual
  reports/metrics/heldout_scores_manifest.json   provenance and verification

The files are written only if the confusion matrix at the production threshold, computed
from the written file, equals `reports/metrics/test_metrics.json` exactly.
"""
from __future__ import annotations

import hashlib
import json
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.evaluation import confusion_at, load_heldout  # noqa: E402
from services.inference import load_bundle  # noqa: E402
from services.settings import HELDOUT_MANIFEST_PATH, HELDOUT_SCORES_PATH  # noqa: E402
from src.config import load_config  # noqa: E402
from src.data_loader import load_csv, split_features_target  # noqa: E402
from src.preprocessing import split_train_validation_test  # noqa: E402


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    warnings.filterwarnings("ignore", message=".*older version of XGBoost.*")
    config = load_config()
    if not config.primary_file.exists():
        print(f"Dataset not found at {config.primary_file}. Run: python scripts/download_data.py", file=sys.stderr)
        return 1
    bundle = load_bundle()
    frame = load_csv(config.primary_file)
    features, labels = split_features_target(frame, config.target_column)
    groups = pd.util.hash_pandas_object(features, index=False)
    splits = split_train_validation_test(features, labels, test_size=config.test_size, validation_size=config.validation_size,
                                         random_seed=config.random_seed, stratify=True, groups=groups)
    expected = bundle.metadata.get("split_sizes", {}).get("test")
    if expected is not None and len(splits.X_test) != expected:
        print(f"Reproduced test split has {len(splits.X_test)} rows; the model metadata records {expected}. Aborting.", file=sys.stderr)
        return 1
    probabilities = np.asarray(bundle.model.predict_proba(splits.X_test[bundle.raw_columns]))[:, 1]
    scores = pd.DataFrame({"row": splits.X_test.index.astype("int64"), "probability": probabilities,
                           "actual": splits.y_test.to_numpy().astype("int8")})

    tmp_scores = HELDOUT_SCORES_PATH.with_suffix(".tmp.gz")
    scores.to_csv(tmp_scores, index=False, float_format="%.17g", compression="gzip")
    written = pd.read_csv(tmp_scores)
    check = confusion_at(written["probability"].to_numpy(), written["actual"].to_numpy(), bundle.threshold)
    reproduced = [[check.tn, check.fp], [check.fn, check.tp]]
    saved = bundle.test_metrics["confusion_matrix"]
    if reproduced != saved:
        tmp_scores.unlink(missing_ok=True)
        print(f"Verification failed: reproduced confusion matrix {reproduced} != saved {saved}. Nothing written.", file=sys.stderr)
        return 1

    manifest = {
        "description": "Fraud probabilities from the saved pipeline on the reproduced held-out test split. The model was not retrained.",
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "model_fingerprint": bundle.fingerprint,
        "model": bundle.model_name,
        "decision_threshold": bundle.threshold,
        "dataset": bundle.metadata.get("dataset"),
        "dataset_file": config.primary_file.name,
        "dataset_sha256": _sha256(config.primary_file),
        "dataset_rows": int(len(frame)),
        "split_method": bundle.metadata.get("split_method"),
        "random_seed": config.random_seed,
        "rows": int(len(scores)),
        "fraud": int(scores["actual"].sum()),
        "verification": {
            "confusion_matrix_at_production_threshold": reproduced,
            "matches_saved_test_metrics": True,
            "precision": check.precision,
            "recall": check.recall,
            "f1": check.f1,
        },
    }
    tmp_scores.replace(HELDOUT_SCORES_PATH)
    HELDOUT_MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    load_heldout(expected_fingerprint=bundle.fingerprint)  # final read-back through the app's loader
    print(f"Wrote {HELDOUT_SCORES_PATH.relative_to(ROOT)} ({len(scores):,} rows, {manifest['fraud']} fraud).")
    print(f"Verified: confusion matrix {reproduced} matches test_metrics.json; model fingerprint {bundle.fingerprint}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
