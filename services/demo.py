"""Demo mode: labelled held-out rows that let someone try the product without preparing data.

The rows come from `scripts/build_demo_transactions.py`: real, unmodified rows of the public
dataset's held-out test split (never synthetic). The model scores them live when they are
used; the stored held-out probability exists only so tests can confirm the two agree.
When the demo file is absent, the two samples in `models/demo_samples.json` are used.
"""
from __future__ import annotations

import io
import json
from dataclasses import dataclass

import pandas as pd

from services.settings import MODELS_DIR

DEMO_PATH = MODELS_DIR / "demo_transactions.json"
DEMO_BATCH_PATH = MODELS_DIR / "demo_batch.csv.gz"


@dataclass(frozen=True)
class DemoTransaction:
    key: str
    title: str
    summary: str
    actual_label: int  # 1 = fraud, 0 = legitimate (from the dataset's Class column)
    source_row: int | None  # 0-based row in the source CSV, when known
    features: dict[str, float]

    @property
    def actual_text(self) -> str:
        return "Fraud" if self.actual_label == 1 else "Legitimate"

    @property
    def provenance(self) -> str:
        row = f"row {self.source_row:,} of " if self.source_row is not None else ""
        return f"Demo transaction · real held-out test {row}the public dataset · actual label: {self.actual_text.lower()}"


def _read() -> dict | None:
    try:
        return json.loads(DEMO_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def demo_transactions(bundle) -> list[DemoTransaction]:
    """Demo scenarios for the loaded model; falls back to the two saved held-out samples."""
    payload = _read()
    if payload and payload.get("model_fingerprint") == bundle.fingerprint and payload.get("transactions"):
        return [DemoTransaction(t["key"], t["title"], t["summary"], int(t["actual_label"]), t.get("source_row"),
                                {c: float(t["features"][c]) for c in bundle.raw_columns}) for t in payload["transactions"]]
    fallback = []
    for key, title, summary in (("low_risk", "Legitimate sample", "A held-out row labelled legitimate."),
                                ("high_risk", "Fraud sample", "A held-out row labelled fraud.")):
        sample = bundle.demos.get(key)
        if sample:
            fallback.append(DemoTransaction(key, title, summary, int(sample.get("actual_label", 0)), None,
                                            {c: float(sample["features"][c]) for c in bundle.raw_columns}))
    return fallback


def demo_batch(bundle) -> tuple[bytes, str] | None:
    """(CSV bytes, description) for the demo batch, or None when it is not available for this model."""
    payload = _read()
    if not payload or payload.get("model_fingerprint") != bundle.fingerprint or not DEMO_BATCH_PATH.exists():
        return None
    try:
        frame = pd.read_csv(DEMO_BATCH_PATH)
    except (OSError, ValueError):
        return None
    buffer = io.StringIO()
    frame.to_csv(buffer, index=False, float_format="%.17g")
    return buffer.getvalue().encode("utf-8"), payload.get("batch", {}).get("note", "")
