"""CSV validation for batch scoring. Invalid rows are rejected with a reason, never imputed."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass

import numpy as np
import pandas as pd


class BatchFileError(ValueError):
    """The uploaded file cannot be used at all."""


@dataclass(frozen=True)
class BatchValidation:
    valid: pd.DataFrame  # required columns only, float, indexed by 1-based data row number
    rejected: pd.DataFrame  # columns: row, reason
    ignored_columns: list[str]
    rows_received: int


def read_csv_bytes(data: bytes, max_rows: int) -> pd.DataFrame:
    if not data.strip():
        raise BatchFileError("The file is empty.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BatchFileError("The file is not UTF-8 text. Export it as a UTF-8 CSV and try again.") from exc
    try:
        header = next(csv.reader(io.StringIO(text)))
    except (StopIteration, csv.Error) as exc:
        raise BatchFileError("The file does not contain a readable CSV header.") from exc
    names = [name.strip() for name in header]
    duplicates = sorted({name for name in names if names.count(name) > 1 and name})
    if duplicates:
        raise BatchFileError(f"Duplicate column names: {', '.join(duplicates)}.")
    try:
        frame = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, nrows=max_rows + 1)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError) as exc:
        raise BatchFileError(f"The CSV could not be parsed: {exc}") from exc
    frame.columns = [str(column).strip() for column in frame.columns]
    if frame.empty:
        raise BatchFileError("The file has a header but no transaction rows.")
    if len(frame) > max_rows:
        raise BatchFileError(f"The file has more than {max_rows:,} rows. Split it into smaller files.")
    return frame


def validate_batch(frame: pd.DataFrame, required: list[str]) -> BatchValidation:
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise BatchFileError(f"Missing required columns: {', '.join(missing)}. Required: {', '.join(required)}.")
    ignored = [column for column in frame.columns if column not in required]
    raw = frame.loc[:, required].copy()
    raw.index = pd.RangeIndex(1, len(raw) + 1, name="row")
    stripped = raw.apply(lambda column: column.astype(str).str.strip())
    numeric = stripped.apply(pd.to_numeric, errors="coerce")

    reasons = pd.Series("", index=numeric.index, dtype=object)
    blank = stripped.eq("")
    non_numeric = numeric.isna() & ~blank
    for mask, label in ((blank, "missing value"), (non_numeric, "non-numeric value")):
        has = mask.any(axis=1)
        if has.any():
            detail = mask[has].apply(lambda r: ", ".join(r.index[r].tolist()[:4]) + (" …" if r.sum() > 4 else ""), axis=1)
            reasons[has] = reasons[has] + f"{label} in " + detail + "; "
    infinite = numeric.apply(lambda column: np.isinf(column)).any(axis=1)
    reasons[infinite] = reasons[infinite] + "infinite value; "
    negative = numeric["Amount"] < 0 if "Amount" in numeric else pd.Series(False, index=numeric.index)
    reasons[negative] = reasons[negative] + "negative Amount; "

    bad = reasons.ne("")
    messages = reasons[bad].str.rstrip("; ").map(lambda text: text[:1].upper() + text[1:])
    rejected = pd.DataFrame({"row": messages.index, "reason": messages.values})
    return BatchValidation(
        valid=numeric.loc[~bad].astype(float),
        rejected=rejected,
        ignored_columns=ignored,
        rows_received=len(frame),
    )
