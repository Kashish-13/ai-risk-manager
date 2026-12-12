"""Profile the Amount column of the training split for the Analyze Transaction input (no retraining).

Rebuilds the exact train/validation/test split used by `scripts/train_model.py` (same config,
seed, and duplicate-group stratification) and summarises Amount on the **training rows only**,
so no validation or test information reaches the app. Writes `models/amount_profile.json`:
the observed range, percentiles, and quick-select presets taken from those percentiles.

The benchmark does not state a currency, so none is recorded.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.inference import load_bundle  # noqa: E402
from services.settings import MODELS_DIR  # noqa: E402
from src.config import load_config  # noqa: E402
from src.data_loader import load_csv, split_features_target  # noqa: E402
from src.preprocessing import split_train_validation_test  # noqa: E402

OUTPUT = MODELS_DIR / "amount_profile.json"
PERCENTILES = [1, 5, 10, 25, 50, 75, 90, 95, 99, 99.9]
PRESETS = [(25, "Small", "25th percentile"), (50, "Typical", "Median"), (75, "Above typical", "75th percentile"),
           (95, "Large", "95th percentile"), (99, "Very large", "99th percentile")]


def main() -> int:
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
    expected = bundle.metadata.get("split_sizes", {}).get("train")
    if expected is not None and len(splits.X_train) != expected:
        print(f"Reproduced training split has {len(splits.X_train)} rows; the model metadata records {expected}. Aborting.", file=sys.stderr)
        return 1
    amount = splits.X_train["Amount"].astype(float)
    values = np.percentile(amount, PERCENTILES)
    by_pct = {str(p): round(float(v), 2) for p, v in zip(PERCENTILES, values)}
    profile = {
        "description": "Amount distribution of the training split, used for input presets and range checks. Currency is not specified by the dataset.",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_fingerprint": bundle.fingerprint,
        "source": "training split only (reproduced seed-42, duplicate-group-aware split)",
        "rows": int(len(amount)),
        "min": round(float(amount.min()), 2),
        "max": round(float(amount.max()), 2),
        "mean": round(float(amount.mean()), 2),
        "zero_share": round(float((amount == 0).mean()), 6),
        "percentiles": by_pct,
        "presets": [{"label": label, "basis": basis, "percentile": p, "amount": round(float(np.percentile(amount, p)), 2)}
                    for p, label, basis in PRESETS],
    }
    OUTPUT.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: profile[k] for k in ("rows", "min", "max", "mean", "percentiles")}, indent=2))
    print(f"Wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
