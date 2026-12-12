"""Parsing of manually entered model inputs (the dataset schema: Amount plus V1–V28)."""
from __future__ import annotations

import math
import re


def parse_components(text: str) -> tuple[list[float] | None, float | None, str | None]:
    """Parse pasted values: 28 numbers (V1–V28) or 29 (V1–V28 then Amount, the dataset's column order without Time).

    Returns (components, amount or None, problem or None). Nothing is guessed or filled in.
    """
    tokens = [t for t in re.split(r"[\s,;]+", text.strip()) if t]
    try:
        numbers = [float(t) for t in tokens]
    except ValueError:
        return None, None, "Only numbers can be pasted, separated by commas, spaces, or new lines."
    if any(not math.isfinite(n) for n in numbers):
        return None, None, "Values must be finite numbers."
    if len(numbers) == 28:
        return numbers, None, None
    if len(numbers) == 29:
        if numbers[28] < 0:
            return None, None, "The 29th value is read as Amount, which cannot be negative."
        return numbers[:28], numbers[28], None
    return None, None, f"Found {len(numbers)} values. Paste 28 (V1–V28) or 29 (V1–V28 followed by Amount)."
