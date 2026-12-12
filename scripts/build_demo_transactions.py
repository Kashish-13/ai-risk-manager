"""Pick demo transactions from the held-out test split (no retraining, nothing synthetic).

Demo mode lets someone try the product without preparing data. Every demo row is a real,
unmodified row of the public dataset's held-out test split — never generated — chosen
deterministically to show each kind of outcome the model produces:

  routine legitimate · borderline legitimate · legitimate but flagged (false alarm)
  fraud caught · fraud scored high but below the threshold · fraud missed

Writes, only after re-scoring every chosen row with the unchanged `models/final_model.joblib`
and confirming it reproduces the verified held-out probability:

  models/demo_transactions.json   the scenarios (features + actual label + source row)
  models/demo_batch.csv.gz        a demo batch of held-out rows, labels removed

Requires the dataset (python scripts/download_data.py) and the held-out score file
(python scripts/build_heldout_scores.py).
"""
from __future__ import annotations

import json
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.demo import DEMO_BATCH_PATH, DEMO_PATH  # noqa: E402
from services.evaluation import load_heldout  # noqa: E402
from services.inference import load_bundle, score_frame  # noqa: E402
from src.config import load_config  # noqa: E402
from src.data_loader import load_csv  # noqa: E402

SEED = 42
BATCH_FRAUD, BATCH_LEGITIMATE = 25, 225

# key, title, summary, actual label, probability window [lo, hi) and the target inside it.
SCENARIOS = [
    ("routine", "Routine legitimate transaction", "A typical legitimate row — most transactions look like this.", 0, (0.0, 0.30), "median"),
    ("borderline", "Unusual but legitimate", "A legitimate row with a moderate model signal: the kind analysts may check.", 0, (0.30, 0.60), "median"),
    ("false_alarm", "Legitimate, but flagged", "A legitimate row the model flagged — one of its few false alarms on the test set.", 0, ("threshold", 1.01), "median"),
    ("fraud_caught", "Fraud the model caught", "A confirmed fraud row scored far above the decision threshold.", 1, (0.99, 1.01), "median"),
    ("fraud_high", "Fraud scored high, not flagged", "A confirmed fraud row with high risk that still sits below the decision threshold.", 1, (0.60, "threshold"), "max"),
    ("fraud_missed", "Fraud the model missed", "A confirmed fraud row the model scored as low risk — a false negative.", 1, (0.0, 0.30), "median"),
]


def _pick(candidates: pd.DataFrame, how: str) -> int:
    """Deterministic choice: the row closest to the window's median probability, or the highest."""
    if how == "max":
        return int(candidates.sort_values(["probability", "row"], ascending=[False, True]).iloc[0]["row"])
    target = candidates["probability"].median()
    ranked = candidates.assign(distance=(candidates["probability"] - target).abs()).sort_values(["distance", "row"])
    return int(ranked.iloc[0]["row"])


def main() -> int:
    warnings.filterwarnings("ignore", message=".*older version of XGBoost.*")
    config = load_config()
    if not config.primary_file.exists():
        print(f"Dataset not found at {config.primary_file}. Run: python scripts/download_data.py", file=sys.stderr)
        return 1
    bundle = load_bundle()
    heldout = load_heldout(expected_fingerprint=bundle.fingerprint).frame
    data = load_csv(config.primary_file)
    columns = bundle.raw_columns

    chosen = []
    for key, title, summary, label, (lo, hi), how in SCENARIOS:
        lo = bundle.threshold if lo == "threshold" else lo
        hi = bundle.threshold if hi == "threshold" else hi
        pool = heldout[(heldout["actual"] == label) & (heldout["probability"] >= lo) & (heldout["probability"] < hi)]
        if pool.empty:
            print(f"No held-out row for scenario '{key}' in [{lo}, {hi}); skipped.", file=sys.stderr)
            continue
        row = _pick(pool, how)
        chosen.append((key, title, summary, label, row, float(pool.set_index("row").loc[row, "probability"])))

    rows = data.loc[[row for *_, row, _ in chosen], columns]
    live = score_frame(bundle, rows)["probability"].to_numpy()
    expected = np.array([probability for *_, probability in chosen])
    if not np.allclose(live, expected, rtol=0, atol=1e-9):
        print(f"Verification failed: live scores {live} differ from the held-out file {expected}. Nothing written.", file=sys.stderr)
        return 1

    rng = np.random.default_rng(SEED)
    fraud = heldout[heldout["actual"] == 1]["row"].to_numpy()
    legit = heldout[heldout["actual"] == 0]["row"].to_numpy()
    batch_rows = np.concatenate([rng.choice(fraud, BATCH_FRAUD, replace=False), rng.choice(legit, BATCH_LEGITIMATE, replace=False)])
    batch_rows = batch_rows[rng.permutation(len(batch_rows))]
    batch = data.loc[batch_rows, columns].reset_index(drop=True)
    batch_check = score_frame(bundle, batch)["probability"].to_numpy()
    if not np.allclose(batch_check, heldout.set_index("row").loc[batch_rows, "probability"].to_numpy(), rtol=0, atol=1e-9):
        print("Verification failed for the demo batch. Nothing written.", file=sys.stderr)
        return 1

    payload = {
        "description": "Real, unmodified rows from the public dataset's held-out test split, chosen to show each kind of model "
                       "outcome. Nothing here is synthetic, and the model never trained on these rows.",
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "dataset": bundle.metadata.get("dataset"),
        "model_fingerprint": bundle.fingerprint,
        "transactions": [
            {"key": key, "title": title, "summary": summary, "actual_label": label, "source_row": row,
             "heldout_probability": probability, "features": {c: float(v) for c, v in data.loc[row, columns].items()}}
            for key, title, summary, label, row, probability in chosen
        ],
        "batch": {"file": DEMO_BATCH_PATH.name, "rows": int(len(batch)), "fraud": BATCH_FRAUD, "legitimate": BATCH_LEGITIMATE,
                  "note": f"Held-out test rows with labels removed; fraud is deliberately over-represented ({BATCH_FRAUD} of "
                          f"{len(batch)}, versus about 0.17% in the data) so the review queue has examples. Seed {SEED}."},
    }
    batch.to_csv(DEMO_BATCH_PATH, index=False, float_format="%.17g", compression="gzip")
    DEMO_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    for key, title, _, label, row, probability in chosen:
        print(f"{key:13} row {row:>6}  actual={'fraud' if label else 'legit'}  probability={probability:.6f}  {title}")
    print(f"Wrote {DEMO_PATH.relative_to(ROOT)} and {DEMO_BATCH_PATH.relative_to(ROOT)} ({len(batch)} rows); "
          f"all scores re-verified with model {bundle.fingerprint}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
