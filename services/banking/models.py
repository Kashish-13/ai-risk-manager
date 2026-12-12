"""Data shapes for bank connections and imported bank transactions.

Bank transactions are a different data source from the fraud model's benchmark schema: they
carry dates, descriptions, and signed amounts, never the anonymized V1–V28 PCA components the
XGBoost model needs. They are therefore never scored by that model (see `MODEL_SCORING_NOTE`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

MODEL_SCORING_NOTE = ("Not scored by the fraud model: it needs the benchmark's 28 anonymized PCA components (V1–V28), "
                      "which bank data does not contain. No features are generated to fill the gap.")
NOT_SCORED = "Not scored"
TRANSACTION_COLUMNS = ["Date", "Description", "Direction", "Amount", "Balance", "Currency", "Reference", "Source"]


@dataclass(frozen=True)
class Institution:
    id: str
    name: str
    kind: str
    sandbox: bool = True


@dataclass(frozen=True)
class Consent:
    """A user's permission for one institution: what is shared, for which period, until when."""
    id: str
    institution_id: str
    purpose: str
    data_scope: tuple[str, ...]
    period_from: date
    period_to: date
    expires_at: datetime
    mode: str  # "sandbox" now; "account_aggregator" when a licensed integration exists
    status: str = "ACTIVE"  # ACTIVE or REVOKED


@dataclass
class ImportRecord:
    """One import into this session: from a connected (sandbox) bank or an uploaded statement."""
    id: str
    source: str  # "Sandbox bank connection" or "Statement CSV"
    label: str
    created_at: datetime
    rows: int
    rejected: int
    status: str  # "Imported", "Imported with rejected rows", "Failed"
    sandbox: bool
    consent_id: str | None = None
    messages: list[str] = field(default_factory=list)
