"""Bank statement CSV parsing and validation.

Accepts common statement layouts (a signed Amount column, or separate Debit/Credit columns) and
returns rows in the shared `TRANSACTION_COLUMNS` shape. Invalid rows are rejected with a reason and
never repaired. Card or account numbers inside descriptions are masked, and columns that look like
credentials (password, PIN, OTP, CVV) are dropped without being read into the result.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import pandas as pd

from services.banking.models import TRANSACTION_COLUMNS

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10_000
ALIASES = {
    "date": ["date", "txn date", "transaction date", "value date", "posting date", "tran date"],
    "description": ["description", "narration", "particulars", "details", "remarks", "transaction details"],
    "amount": ["amount", "transaction amount", "amt"],
    "debit": ["debit", "withdrawal", "withdrawals", "withdrawal amt", "withdrawal amount", "dr", "debit amount"],
    "credit": ["credit", "deposit", "deposits", "deposit amt", "deposit amount", "cr", "credit amount"],
    "balance": ["balance", "closing balance", "running balance", "available balance"],
    "currency": ["currency", "ccy"],
    "reference": ["reference", "ref", "ref no", "reference no", "cheque no", "chq no", "utr", "transaction id"],
}
SENSITIVE = re.compile(r"pass(word)?|\bpin\b|otp|cvv|cvc|secret|token", re.I)
LONG_NUMBER = re.compile(r"\d{12,19}")
TEMPLATE = "Date,Description,Debit,Credit,Balance,Currency,Reference\n2026-11-02,Card purchase,1250.00,,48750.00,INR,REF001\n"


@dataclass
class StatementResult:
    transactions: pd.DataFrame
    rejected: pd.DataFrame
    problems: list[str] = field(default_factory=list)  # file-level errors: nothing was imported
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=TRANSACTION_COLUMNS)


def _number(value) -> float | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text or text in {"-", "—"}:
        return None
    negative = text.startswith("(") and text.endswith(")")
    cleaned = re.sub(r"[^0-9.\-]", "", text.replace(",", ""))
    if cleaned in {"", "-", ".", "-."}:
        raise ValueError(text)
    number = float(cleaned)
    return -abs(number) if negative else number


def mask_numbers(text: str) -> str:
    """Mask long digit runs (card or account numbers), keeping the last four digits."""
    return LONG_NUMBER.sub(lambda m: "XXXX" + m.group(0)[-4:], text)


def parse_statement(data: bytes, filename: str = "statement.csv") -> StatementResult:
    if len(data) > MAX_BYTES:
        return StatementResult(_empty(), pd.DataFrame(), [f"{filename} is larger than 5 MB."])
    try:
        raw = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, encoding_errors="replace")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as exc:
        return StatementResult(_empty(), pd.DataFrame(), [f"{filename} could not be read as CSV ({exc.__class__.__name__})."])
    warnings = []
    sensitive = [c for c in raw.columns if SENSITIVE.search(str(c))]
    if sensitive:
        raw = raw.drop(columns=sensitive)
        warnings.append(f"Ignored {len(sensitive)} column(s) that look like credentials; they were not read or stored.")
    lookup = {str(c).strip().lower(): c for c in raw.columns}
    columns = {key: next((lookup[a] for a in names if a in lookup), None) for key, names in ALIASES.items()}
    missing = [name for name in ("date", "description") if columns[name] is None]
    if columns["amount"] is None and columns["debit"] is None and columns["credit"] is None:
        missing.append("amount (or debit/credit)")
    if missing:
        return StatementResult(_empty(), pd.DataFrame(), [f"Missing required column(s): {', '.join(missing)}. "
                                                          "Download the template to see the expected layout."], warnings)
    if raw.empty:
        return StatementResult(_empty(), pd.DataFrame(), ["The file has a header but no transactions."], warnings)
    if len(raw) > MAX_ROWS:
        return StatementResult(_empty(), pd.DataFrame(), [f"The file has {len(raw):,} rows; the limit is {MAX_ROWS:,}."], warnings)

    rows, rejected = [], []
    for index, record in raw.iterrows():
        line = int(index) + 2  # header is line 1
        day = pd.to_datetime(record[columns["date"]], errors="coerce", dayfirst=True)
        if pd.isna(day):
            rejected.append({"Line": line, "Reason": f"Unrecognised date: {str(record[columns['date']])[:30]!r}"})
            continue
        description = mask_numbers(str(record[columns["description"]]).strip())[:200]
        if not description:
            rejected.append({"Line": line, "Reason": "Empty description"})
            continue
        try:
            if columns["amount"] is not None:
                signed = _number(record[columns["amount"]])
            else:
                debit = _number(record[columns["debit"]]) if columns["debit"] is not None else None
                credit = _number(record[columns["credit"]]) if columns["credit"] is not None else None
                if debit and credit:
                    rejected.append({"Line": line, "Reason": "Both debit and credit are filled"})
                    continue
                signed = -abs(debit) if debit else (abs(credit) if credit else None)
            balance = _number(record[columns["balance"]]) if columns["balance"] is not None else None
        except ValueError as exc:
            rejected.append({"Line": line, "Reason": f"Not a number: {str(exc)[:30]!r}"})
            continue
        if signed is None or signed == 0:
            rejected.append({"Line": line, "Reason": "Missing or zero amount"})
            continue
        rows.append({"Date": day.normalize(), "Description": description, "Direction": "Credit" if signed > 0 else "Debit",
                     "Amount": round(abs(signed), 2), "Balance": balance,
                     "Currency": (str(record[columns["currency"]]).strip() or "Not specified") if columns["currency"] is not None else "Not specified",
                     "Reference": str(record[columns["reference"]]).strip()[:40] if columns["reference"] is not None else "",
                     "Source": f"Statement CSV · {filename}"})
    transactions = pd.DataFrame(rows, columns=TRANSACTION_COLUMNS).sort_values("Date", kind="stable").reset_index(drop=True)
    return StatementResult(transactions, pd.DataFrame(rejected, columns=["Line", "Reason"]), [], warnings)


def summarize(transactions: pd.DataFrame) -> dict:
    """Counts and totals for an imported set. Descriptive only — no risk judgement."""
    if transactions.empty:
        return {"count": 0, "debits": 0, "credits": 0, "debit_total": 0.0, "credit_total": 0.0, "first": None, "last": None}
    debit = transactions["Direction"] == "Debit"
    currencies = sorted(transactions["Currency"].astype(str).unique())
    single = len(currencies) == 1  # totals across different (or unknown) currencies would be meaningless
    return {"count": int(len(transactions)), "debits": int(debit.sum()), "credits": int((~debit).sum()),
            "debit_total": float(transactions.loc[debit, "Amount"].sum()) if single else None,
            "credit_total": float(transactions.loc[~debit, "Amount"].sum()) if single else None,
            "currencies": currencies, "first": transactions["Date"].min(), "last": transactions["Date"].max()}
