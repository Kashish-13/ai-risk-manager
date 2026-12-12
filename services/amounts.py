"""Amount validation and quick-select presets for single-transaction analysis.

Two different limits apply:

* The **input limit** (0 to 50,00,000) is a product decision: what the Analyze page accepts.
* The **training range** comes from `models/amount_profile.json` (built by `scripts/build_amount_profile.py`
  from the model's training split). Amounts above it can still be scored, but are flagged as
  out-of-training-range because the model's reliability there has not been validated.

Values are never clipped or rewritten here: the caller gets a verdict and a message.
The benchmark does not specify a currency; the ₹ presets are illustrative demo inputs only.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass

from services.settings import MODELS_DIR

PROFILE_PATH = MODELS_DIR / "amount_profile.json"
INPUT_MIN = 0.0
INPUT_MAX = 5_000_000.0  # 50 lakh
OUT_OF_TRAINING_WARNING = ("Out-of-training-range amount: This transaction amount exceeds the maximum observed in the model's "
                           "training data. The model can generate a score, but its prediction reliability at this amount has "
                           "not been validated.")
PRESET_NOTE = ("₹ presets are illustrative INR-style demo inputs. The training dataset does not specify a currency, "
               "so they are not verified currency values from it.")


@dataclass(frozen=True)
class AmountPreset:
    label: str
    basis: str
    amount: float


# Illustrative demo inputs (not derived from the training data, whose currency is unspecified).
DEMO_PRESETS = tuple(AmountPreset(label, "Illustrative INR-style demo input", amount) for label, amount in [
    ("₹500", 500), ("₹1,000", 1_000), ("₹5,000", 5_000), ("₹10,000", 10_000), ("₹50,000", 50_000), ("₹1 lakh", 100_000),
    ("₹5 lakh", 500_000), ("₹10 lakh", 1_000_000), ("₹25 lakh", 2_500_000), ("₹50 lakh", 5_000_000)])


@dataclass(frozen=True)
class AmountProfile:
    minimum: float
    maximum: float
    median: float
    p99: float
    p999: float
    rows: int
    presets: tuple[AmountPreset, ...]  # training percentiles, kept for reference


@dataclass(frozen=True)
class AmountCheck:
    status: str  # "ok", "rare", "out_of_training" (all scoreable), "invalid", "over_limit"
    message: str

    @property
    def can_score(self) -> bool:
        return self.status in ("ok", "rare", "out_of_training")

    @property
    def out_of_training(self) -> bool:
        return self.status == "out_of_training"


def indian(value: float, decimals: int = 2) -> str:
    """Format with Indian digit grouping: 5000000 -> '50,00,000.00'."""
    sign = "-" if value < 0 else ""
    whole, _, frac = f"{abs(value):.{decimals}f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join([head, *groups, tail]) if head else ",".join([*groups, tail])
    return sign + whole + (f".{frac}" if frac else "")


def load_profile(fingerprint: str | None = None) -> AmountProfile | None:
    """The training-split Amount profile, or None if it is missing, malformed, or built for another model."""
    try:
        raw = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        if fingerprint and raw.get("model_fingerprint") != fingerprint:
            return None
        pct = raw["percentiles"]
        presets = tuple(AmountPreset(p["label"], p["basis"], float(p["amount"])) for p in raw.get("presets", []))
        return AmountProfile(minimum=float(raw["min"]), maximum=float(raw["max"]), median=float(pct["50"]), p99=float(pct["99"]),
                             p999=float(pct["99.9"]), rows=int(raw["rows"]), presets=presets)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def check_amount(value, profile: AmountProfile | None) -> AmountCheck:
    """Classify an entered Amount against the input limit and the training range. Never modifies the value."""
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return AmountCheck("invalid", "Enter a numeric amount.")
    if not math.isfinite(amount):
        return AmountCheck("invalid", "Enter a finite numeric amount.")
    if amount < INPUT_MIN:
        return AmountCheck("invalid", "Amount cannot be negative. Enter an amount between 0 and 50,00,000.")
    if amount > INPUT_MAX:
        return AmountCheck("over_limit", f"{indian(amount)} is above the input limit of {indian(INPUT_MAX, 0)}. "
                                         f"Enter an amount between 0 and {indian(INPUT_MAX, 0)}.")
    if profile is None:
        return AmountCheck("ok", "")
    if amount > profile.maximum:
        return AmountCheck("out_of_training", OUT_OF_TRAINING_WARNING)
    if amount > profile.p999:
        return AmountCheck("rare", f"Unusually large: fewer than 0.1% of training transactions exceed {indian(profile.p999)}. "
                                   "The model has seen few examples like this.")
    return AmountCheck("ok", "")
