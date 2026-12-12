"""Bank data providers behind one interface, so a licensed integration can replace the sandbox later.

`SandboxProvider` is the only working provider. It contacts no bank: its institutions are fictional
and its transactions are synthetic, deterministic, and labelled SANDBOX in every description.

`AccountAggregatorProvider` marks where an authorized Indian Account Aggregator (AA) integration
would plug in. In that model the app is a Financial Information User (FIU): it sends a consent
request through a licensed AA, the customer approves it inside their AA app (the app never sees
bank credentials), and the FIU then fetches the consented, encrypted financial-information data
and maps it to `BankTransaction` rows. That requires FIU onboarding and is not implemented here.

No provider ever asks for or accepts passwords, OTPs, PINs, or card numbers.
"""
from __future__ import annotations

import hashlib
import random
import uuid
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from typing import Protocol

import pandas as pd

from services.banking.models import TRANSACTION_COLUMNS, Consent, Institution

DATA_SCOPE = ("Account transactions: date, description, amount, direction", "Running balance")
PURPOSE = "Review account activity for unusual patterns in AI Risk Manager (demo)"


class ConsentError(ValueError):
    """Raised when data is requested without an active, approved consent."""


class BankDataProvider(Protocol):
    mode: str

    def institutions(self) -> list[Institution]: ...

    def request_consent(self, institution_id: str, *, months: int, approved: bool) -> Consent: ...

    def fetch_transactions(self, consent: Consent) -> pd.DataFrame: ...

    def revoke(self, consent: Consent) -> Consent: ...


SANDBOX_INSTITUTIONS = [
    Institution("sbx-savings", "Sandbox Savings Bank", "Savings account"),
    Institution("sbx-current", "Sandbox Business Bank", "Current account"),
    Institution("sbx-credit", "Sandbox Card Services", "Credit card account"),
]

# (description, direction, typical amount range) — generic categories, no real merchants or people
_PATTERNS = [
    ("UPI payment · groceries", "Debit", (120, 2400)), ("UPI payment · food delivery", "Debit", (150, 900)),
    ("Card purchase · electronics", "Debit", (1500, 45000)), ("Card purchase · fuel", "Debit", (500, 4000)),
    ("Utility bill payment", "Debit", (600, 3500)), ("Mobile recharge", "Debit", (199, 999)),
    ("ATM cash withdrawal", "Debit", (500, 10000)), ("Transfer to own account", "Debit", (2000, 25000)),
    ("Refund received", "Credit", (100, 3000)), ("Transfer received", "Credit", (500, 20000)),
]


class SandboxProvider:
    """Fictional institutions and synthetic transactions. Nothing leaves this process."""

    mode = "sandbox"

    def institutions(self) -> list[Institution]:
        return list(SANDBOX_INSTITUTIONS)

    def _institution(self, institution_id: str) -> Institution:
        for institution in SANDBOX_INSTITUTIONS:
            if institution.id == institution_id:
                return institution
        raise ValueError(f"Unknown sandbox institution: {institution_id}")

    def request_consent(self, institution_id: str, *, months: int, approved: bool) -> Consent:
        self._institution(institution_id)
        if not approved:
            raise ConsentError("Consent was not approved, so no data can be fetched.")
        if months not in (1, 3, 6):
            raise ValueError("Choose a period of 1, 3, or 6 months.")
        today = date.today()
        return Consent(id=f"SBX-CONSENT-{uuid.uuid4().hex[:8].upper()}", institution_id=institution_id, purpose=PURPOSE,
                       data_scope=DATA_SCOPE, period_from=today - timedelta(days=30 * months), period_to=today,
                       expires_at=datetime.now(timezone.utc) + timedelta(hours=24), mode=self.mode)

    def fetch_transactions(self, consent: Consent) -> pd.DataFrame:
        if consent.status != "ACTIVE":
            raise ConsentError("This consent has been revoked. Connect again to fetch transactions.")
        if consent.expires_at <= datetime.now(timezone.utc):
            raise ConsentError("This consent has expired. Connect again to fetch transactions.")
        institution = self._institution(consent.institution_id)
        seed = int(hashlib.sha256(consent.id.encode()).hexdigest()[:8], 16)
        rng = random.Random(seed)
        days = (consent.period_to - consent.period_from).days
        balance = round(rng.uniform(40000, 150000), 2)
        rows = []
        # one salary-style credit per month, plus everyday activity
        for month in range(max(1, days // 30)):
            day = consent.period_from + timedelta(days=30 * month + 1)
            rows.append((day, "Salary credit", "Credit", round(rng.uniform(45000, 90000), 2)))
        for _ in range(max(12, days // 2)):
            text, direction, (low, high) = rng.choice(_PATTERNS)
            rows.append((consent.period_from + timedelta(days=rng.randint(0, days)), text, direction, round(rng.uniform(low, high), 2)))
        rows.sort(key=lambda r: r[0])
        records = []
        for index, (day, text, direction, amount) in enumerate(rows, 1):
            balance = round(balance + (amount if direction == "Credit" else -amount), 2)
            records.append({"Date": pd.Timestamp(day), "Description": f"SANDBOX · {text}", "Direction": direction, "Amount": amount,
                            "Balance": balance, "Currency": "INR (sandbox)", "Reference": f"SBX{seed % 10000:04d}{index:04d}",
                            "Source": f"{institution.name} (sandbox)"})
        return pd.DataFrame(records, columns=TRANSACTION_COLUMNS)

    def revoke(self, consent: Consent) -> Consent:
        return replace(consent, status="REVOKED")


class AccountAggregatorProvider:
    """Placeholder for a licensed Account Aggregator integration (requires FIU onboarding)."""

    mode = "account_aggregator"

    def _unavailable(self):
        raise NotImplementedError("Account Aggregator integration is not configured. It requires registration as a Financial "
                                  "Information User with a licensed Account Aggregator; use the sandbox provider for demos.")

    def institutions(self) -> list[Institution]:
        self._unavailable()

    def request_consent(self, institution_id: str, *, months: int, approved: bool) -> Consent:
        self._unavailable()

    def fetch_transactions(self, consent: Consent) -> pd.DataFrame:
        self._unavailable()

    def revoke(self, consent: Consent) -> Consent:
        self._unavailable()


def get_provider(mode: str = "sandbox") -> BankDataProvider:
    if mode == "sandbox":
        return SandboxProvider()
    if mode == "account_aggregator":
        return AccountAggregatorProvider()
    raise ValueError(f"Unknown bank data provider: {mode}")
