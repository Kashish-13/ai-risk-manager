"""Historical labeled dataset (OpenML 1597) for pattern exploration.

Only the columns that exist in the source are used: Amount, V1–V28 (anonymized PCA
components), and Class. Rows are identified by their position in the source file
("DS-" + row number); the dataset has no transaction, customer, merchant, time, or
location identifiers, and none are invented here. Model probabilities are attached only
for held-out test rows, from the verified held-out score file.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from services.evaluation import HeldoutScores

V_COLUMNS = [f"V{i}" for i in range(1, 29)]
FEATURES = ["Amount", *V_COLUMNS]
AMOUNT_BANDS = [0, 1, 10, 50, 100, 250, 500, 1000, 5000, np.inf]
BAND_LABELS = ["< 1", "1–10", "10–50", "50–100", "100–250", "250–500", "500–1k", "1k–5k", "≥ 5k"]


class DatasetUnavailable(RuntimeError):
    pass


def row_id(row: int) -> str:
    return f"DS-{int(row):06d}"


def load_dataset(path: Path) -> pd.DataFrame:
    """Read the labeled CSV with compact dtypes; index = 0-based source row."""
    if not path.exists():
        raise DatasetUnavailable(f"The labeled dataset is not present at {path.as_posix()}. Run: python scripts/download_data.py")
    try:
        frame = pd.read_csv(path, dtype={**{c: "float32" for c in V_COLUMNS}, "Amount": "float64", "Class": "int8"})
    except (OSError, ValueError) as exc:
        raise DatasetUnavailable(f"The labeled dataset could not be read: {exc}") from exc
    missing = [c for c in [*FEATURES, "Class"] if c not in frame.columns]
    if missing:
        raise DatasetUnavailable(f"The dataset is missing expected columns: {', '.join(missing)}")
    return frame[[*FEATURES, "Class"]]


def attach_scores(frame: pd.DataFrame, scores: HeldoutScores | None) -> pd.DataFrame:
    out = frame.copy()
    out["probability"] = np.nan
    out["in_test"] = False
    if scores is not None:
        rows = scores.frame["row"].to_numpy()
        if rows.max() < len(out):
            out.loc[rows, "probability"] = scores.frame["probability"].to_numpy()
            out.loc[rows, "in_test"] = True
    return out


def filter_frame(frame: pd.DataFrame, *, scope: str = "all", label: str = "all",
                 amount_min: float | None = None, amount_max: float | None = None) -> pd.DataFrame:
    mask = pd.Series(True, index=frame.index)
    if scope == "test":
        mask &= frame["in_test"]
    if label == "fraud":
        mask &= frame["Class"] == 1
    elif label == "legitimate":
        mask &= frame["Class"] == 0
    if amount_min is not None:
        mask &= frame["Amount"] >= amount_min
    if amount_max is not None:
        mask &= frame["Amount"] <= amount_max
    return frame[mask]


def class_summary(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for value, name in ((0, "Legitimate"), (1, "Fraud")):
        part = frame.loc[frame["Class"] == value, "Amount"]
        rows.append({"class": name, "count": int(len(part)),
                     "median_amount": float(part.median()) if len(part) else np.nan,
                     "mean_amount": float(part.mean()) if len(part) else np.nan,
                     "p95_amount": float(part.quantile(0.95)) if len(part) else np.nan,
                     "zero_amount_share": float((part == 0).mean()) if len(part) else np.nan})
    return pd.DataFrame(rows)


def amount_band_rates(frame: pd.DataFrame) -> pd.DataFrame:
    """Transactions and fraud rate per amount band."""
    bands = pd.cut(frame["Amount"], bins=AMOUNT_BANDS, labels=BAND_LABELS, right=False)
    grouped = frame.groupby(bands, observed=False)["Class"].agg(["count", "sum"])
    grouped = grouped.rename(columns={"count": "transactions", "sum": "fraud"}).reset_index(names="band")
    grouped["fraud_rate"] = np.where(grouped["transactions"] > 0, grouped["fraud"] / grouped["transactions"].clip(lower=1), np.nan)
    grouped["fraud"] = grouped["fraud"].astype(int)
    return grouped


def feature_separation(frame: pd.DataFrame, features: list[str] | None = None) -> pd.DataFrame:
    """How differently each feature is distributed for fraud vs legitimate rows.

    effect_size: standardized mean difference (Cohen's d, pooled SD). correlation: point-biserial
    correlation with the fraud label. Both describe association in this data, not causation.
    """
    columns = features or FEATURES
    fraud, legit = frame[frame["Class"] == 1], frame[frame["Class"] == 0]
    if len(fraud) < 2 or len(legit) < 2:
        return pd.DataFrame(columns=["feature", "mean_fraud", "mean_legitimate", "effect_size", "correlation"])
    label = frame["Class"].astype(float)
    rows = []
    for column in columns:
        a, b = fraud[column].astype(float), legit[column].astype(float)
        pooled = np.sqrt(((len(a) - 1) * a.var() + (len(b) - 1) * b.var()) / (len(a) + len(b) - 2))
        values = frame[column].astype(float)
        corr = float(np.corrcoef(values, label)[0, 1]) if values.std() > 0 else np.nan
        rows.append({"feature": column, "mean_fraud": float(a.mean()), "mean_legitimate": float(b.mean()),
                     "effect_size": float((a.mean() - b.mean()) / pooled) if pooled > 0 else np.nan, "correlation": corr})
    out = pd.DataFrame(rows)
    return out.reindex(out["effect_size"].abs().sort_values(ascending=False).index).reset_index(drop=True)


def correlation_matrix(frame: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    return frame[features].astype(float).corr()
