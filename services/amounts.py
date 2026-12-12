"""Amount range checks and quick-select presets for single-transaction analysis.

The profile (`models/amount_profile.json`) summarises Amount on the model's training split; it is
produced by `scripts/build_amount_profile.py`. Values are never clipped or rewritten here — the
caller gets a verdict and a message, and decides whether to score.

The benchmark does not specify a currency, so amounts are shown without one.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass

from services.settings import MODELS_DIR

PROFILE_PATH = MODELS_DIR / "amount_profile.json"


@dataclass(frozen=True)
class AmountPreset:
    label: str
    basis: str
    amount: float


@dataclass(frozen=True)
class AmountProfile:
    minimum: float
    maximum: float
    median: float
    p99: float
    p999: float
    rows: int
    presets: tuple[AmountPreset, ...]


@dataclass(frozen=True)
class AmountCheck:
    status: str  # "ok", "rare", "invalid", "out_of_range"
    message: str

    @property
    def can_score(self) -> bool:
        return self.status in ("ok", "rare")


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
    """Classify an entered Amount against the training range. Never modifies the value."""
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return AmountCheck("invalid", "Enter a numeric amount.")
    if not math.isfinite(amount):
        return AmountCheck("invalid", "Enter a finite numeric amount.")
    if amount < 0:
        return AmountCheck("invalid", "Amount cannot be negative — the dataset records transaction amounts of 0 or more.")
    if profile is None:
        return AmountCheck("ok", "")
    if amount > profile.maximum:
        return AmountCheck(
            "out_of_range",
            f"{amount:,.2f} is above the largest amount the model was trained on ({profile.maximum:,.2f}). Scores outside the "
            f"training range are unreliable, so this transaction is not scored. Pick a preset or enter an amount between "
            f"{profile.minimum:,.2f} and {profile.maximum:,.2f}.")
    if amount > profile.p999:
        return AmountCheck("rare", f"Unusually large: fewer than 0.1% of training transactions exceed {profile.p999:,.2f}. "
                                   "The model has seen few examples like this.")
    return AmountCheck("ok", "")
