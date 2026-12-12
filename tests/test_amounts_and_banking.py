"""Amount range checks, the sandbox bank connection, statement CSV import, and their separation from the fraud model."""
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from services import amounts
from services.amounts import AmountProfile, check_amount, load_profile
from services.banking import (MODEL_SCORING_NOTE, TRANSACTION_COLUMNS, AccountAggregatorProvider, ConsentError, SandboxProvider,
                              get_provider, mask_numbers, parse_statement, summarize)
from services.banking import statements
from services.inference import load_bundle
from services import repository as repo
from tests import test_app_pages

_run = test_app_pages._run
signed_in = test_app_pages.signed_in  # reuse the signed-in analyst fixture

PROFILE = AmountProfile(minimum=0.0, maximum=25691.16, median=21.99, p99=1017.01, p999=3002.04, rows=170883, presets=())


# ---------- amount profile and validation ----------

@pytest.fixture(scope="module")
def model():
    return load_bundle()


def test_profile_matches_the_saved_model_and_training_split(model):
    profile = load_profile(model.fingerprint)
    assert profile is not None
    raw = json.loads(amounts.PROFILE_PATH.read_text(encoding="utf-8"))
    assert raw["model_fingerprint"] == model.fingerprint == "a3937118e023"
    assert profile.rows == raw["rows"] == 170883  # the training split size recorded in model metadata
    assert profile.minimum == 0.0 and profile.maximum == pytest.approx(25691.16)
    # presets are the stored training percentiles, in increasing order and inside the supported range
    assert [p.amount for p in profile.presets] == [p["amount"] for p in raw["presets"]]
    assert [p.amount for p in profile.presets] == sorted(p.amount for p in profile.presets)
    assert all(profile.minimum <= p.amount <= profile.maximum for p in profile.presets)
    assert profile.presets[1].amount == profile.median
    assert "currency" in raw["description"].lower()


def test_profile_for_another_model_is_ignored(model):
    assert load_profile("not-this-model") is None


def test_missing_or_malformed_profile_is_ignored(monkeypatch, tmp_path):
    monkeypatch.setattr(amounts, "PROFILE_PATH", tmp_path / "missing.json")
    assert load_profile() is None
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(amounts, "PROFILE_PATH", bad)
    assert load_profile() is None


@pytest.mark.parametrize("value", [500, 5_000, 10_000, 50_000, 100_000, 500_000, 1_000_000, 2_500_000, 5_000_000])
def test_amounts_up_to_50_lakh_are_accepted(value):
    check = check_amount(value, PROFILE)
    assert check.can_score, check
    assert amounts.INPUT_MAX == 5_000_000


@pytest.mark.parametrize("value", [5_000_000.01, 5_000_001, 1_248_758_499, 1e12])
def test_amounts_above_50_lakh_are_rejected(value):
    for profile in (PROFILE, None):  # the input limit applies even without a training profile
        check = check_amount(value, profile)
        assert check.status == "over_limit" and not check.can_score
        assert "50,00,000" in check.message


@pytest.mark.parametrize("value", [25_691.17, 50_000, 5_000_000])
def test_amounts_above_the_training_maximum_score_with_a_warning(value):
    check = check_amount(value, PROFILE)
    assert check.status == "out_of_training" and check.can_score and check.out_of_training
    assert check.message == amounts.OUT_OF_TRAINING_WARNING
    assert check.message.startswith("Out-of-training-range amount:") and "has not been validated" in check.message


@pytest.mark.parametrize("value", [-0.01, -5, -5_000_000])
def test_negative_amounts_are_invalid(value):
    check = check_amount(value, PROFILE)
    assert check.status == "invalid" and not check.can_score


@pytest.mark.parametrize("value", [None, "abc", float("nan"), float("inf")])
def test_non_numeric_amounts_are_invalid(value):
    assert check_amount(value, PROFILE).status == "invalid"


@pytest.mark.parametrize(("value", "status"), [(0, "ok"), (21.99, "ok"), (3002.04, "ok"), (3002.05, "rare"), (25691.16, "rare")])
def test_amounts_inside_the_range_can_be_scored(value, status):
    check = check_amount(value, PROFILE)
    assert check.status == status and check.can_score


def test_without_a_profile_only_basic_checks_apply():
    assert check_amount(5_000_000, None).status == "ok"
    assert check_amount(-1, None).status == "invalid"


def test_check_never_modifies_the_value():
    value = 1_248_758_499.0
    check_amount(value, PROFILE)
    assert value == 1_248_758_499.0 and "1,24,87,58,499.00" in check_amount(value, PROFILE).message


@pytest.mark.parametrize(("value", "text"), [(0, "0.00"), (999, "999.00"), (1000, "1,000.00"), (100000, "1,00,000.00"),
                                             (5_000_000, "50,00,000.00"), (25691.16, "25,691.16"), (-1500, "-1,500.00")])
def test_indian_digit_grouping(value, text):
    assert amounts.indian(value) == text


def test_demo_presets_are_labelled_illustrative_and_within_the_limit():
    labels = [p.label for p in amounts.DEMO_PRESETS]
    assert labels == ["₹500", "₹1,000", "₹5,000", "₹10,000", "₹50,000", "₹1 lakh", "₹5 lakh", "₹10 lakh", "₹25 lakh", "₹50 lakh"]
    assert [p.amount for p in amounts.DEMO_PRESETS] == [500, 1_000, 5_000, 10_000, 50_000, 100_000, 500_000, 1_000_000,
                                                         2_500_000, 5_000_000]
    assert all(p.basis == "Illustrative INR-style demo input" and check_amount(p.amount, PROFILE).can_score
               for p in amounts.DEMO_PRESETS)
    assert "illustrative" in amounts.PRESET_NOTE and "does not specify a currency" in amounts.PRESET_NOTE


def test_no_currency_is_assumed():
    for value in (1_248_758_499, 5000):
        message = check_amount(value, PROFILE).message
        assert "INR" not in message and "₹" not in message and "$" not in message


# ---------- sandbox provider and consent ----------

def test_sandbox_institutions_are_fictional_and_labelled():
    provider = get_provider("sandbox")
    assert provider.mode == "sandbox"
    institutions = provider.institutions()
    assert institutions and all(i.sandbox and i.name.startswith("Sandbox") for i in institutions)


def test_unapproved_consent_fetches_nothing():
    with pytest.raises(ConsentError):
        SandboxProvider().request_consent("sbx-savings", months=3, approved=False)


@pytest.mark.parametrize("months", [0, 2, 12])
def test_consent_period_is_limited(months):
    with pytest.raises(ValueError):
        SandboxProvider().request_consent("sbx-savings", months=months, approved=True)


def test_unknown_institution_is_rejected():
    with pytest.raises(ValueError):
        SandboxProvider().request_consent("hdfc", months=1, approved=True)


def test_approved_consent_returns_labelled_synthetic_transactions():
    provider = SandboxProvider()
    consent = provider.request_consent("sbx-savings", months=3, approved=True)
    assert consent.id.startswith("SBX-CONSENT-") and consent.mode == "sandbox" and consent.status == "ACTIVE"
    assert consent.expires_at > datetime.now(timezone.utc)
    frame = provider.fetch_transactions(consent)
    assert list(frame.columns) == TRANSACTION_COLUMNS and len(frame) > 12
    assert frame["Description"].str.startswith("SANDBOX · ").all()
    assert frame["Source"].str.endswith("(sandbox)").all() and frame["Currency"].eq("INR (sandbox)").all()
    assert frame["Date"].between(pd.Timestamp(consent.period_from), pd.Timestamp(consent.period_to)).all()
    assert set(frame["Direction"]) <= {"Debit", "Credit"} and (frame["Amount"] > 0).all()
    pd.testing.assert_frame_equal(frame, provider.fetch_transactions(consent))  # deterministic per consent


def test_revoked_or_expired_consent_blocks_fetching():
    provider = SandboxProvider()
    consent = provider.request_consent("sbx-current", months=1, approved=True)
    revoked = provider.revoke(consent)
    assert revoked.status == "REVOKED" and consent.status == "ACTIVE"
    with pytest.raises(ConsentError):
        provider.fetch_transactions(revoked)
    with pytest.raises(ConsentError):
        provider.fetch_transactions(replace(consent, expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))


def test_account_aggregator_is_a_placeholder_until_onboarded():
    provider = get_provider("account_aggregator")
    assert isinstance(provider, AccountAggregatorProvider)
    with pytest.raises(NotImplementedError):
        provider.institutions()
    with pytest.raises(NotImplementedError):
        provider.request_consent("x", months=1, approved=True)
    with pytest.raises(ValueError):
        get_provider("screen-scraper")


def test_no_provider_accepts_credentials():
    import inspect

    for cls in (SandboxProvider, AccountAggregatorProvider):
        for name in ("request_consent", "fetch_transactions"):
            params = set(inspect.signature(getattr(cls, name)).parameters)
            assert not params & {"password", "otp", "pin", "username", "card_number"}


# ---------- statement CSV ----------

def _csv(text: str) -> bytes:
    return text.encode("utf-8")


def test_debit_credit_statement_is_parsed():
    result = parse_statement(_csv("Txn Date,Narration,Withdrawal Amt,Deposit Amt,Closing Balance\n"
                                  "05/11/2026,Grocery store,1250.50,,48749.50\n"
                                  "03/11/2026,Salary,,\"50,000.00\",50000\n"), "bank.csv")
    assert result.ok and result.rejected.empty
    frame = result.transactions
    assert list(frame.columns) == TRANSACTION_COLUMNS
    assert frame["Date"].tolist() == [pd.Timestamp("2026-11-03"), pd.Timestamp("2026-11-05")]  # day-first, sorted
    assert frame["Direction"].tolist() == ["Credit", "Debit"] and frame["Amount"].tolist() == [50000.0, 1250.5]
    assert frame["Currency"].eq("Not specified").all()  # no currency column, so none is assumed
    assert frame["Source"].eq("Statement CSV · bank.csv").all()


def test_signed_amount_statement_is_parsed():
    result = parse_statement(_csv("Date,Description,Amount,Currency\n2026-11-01,Refund,250,INR\n2026-11-02,Rent,(15000),INR\n"))
    assert result.ok
    assert result.transactions["Direction"].tolist() == ["Credit", "Debit"]
    assert result.transactions["Currency"].eq("INR").all()


def test_bad_rows_are_rejected_not_repaired():
    result = parse_statement(_csv("Date,Description,Debit,Credit\n"
                                  "not a date,Coffee,120,\n2026-11-01,,50,\n2026-11-02,Both,10,20\n"
                                  "2026-11-03,Text amount,abc,\n2026-11-04,No amount,,\n2026-11-05,Valid,99,\n"))
    assert result.ok and len(result.transactions) == 1 and result.transactions["Description"].iloc[0] == "Valid"
    assert result.rejected["Line"].tolist() == [2, 3, 4, 5, 6]
    reasons = " ".join(result.rejected["Reason"])
    for expected in ("Unrecognised date", "Empty description", "Both debit and credit", "Not a number", "Missing or zero amount"):
        assert expected in reasons


def test_missing_columns_and_empty_files_fail_clearly():
    assert "Missing required column" in parse_statement(_csv("Date,Balance\n2026-11-01,10\n")).problems[0]
    assert parse_statement(_csv("Date,Description,Amount\n")).problems
    assert parse_statement(b"").problems


def test_size_and_row_limits(monkeypatch):
    assert "5 MB" in parse_statement(b"x" * (statements.MAX_BYTES + 1)).problems[0]
    monkeypatch.setattr(statements, "MAX_ROWS", 2)
    assert "limit" in parse_statement(_csv("Date,Description,Amount\n" + "2026-11-01,a,1\n" * 3)).problems[0]


def test_card_numbers_are_masked_and_credential_columns_dropped():
    result = parse_statement(_csv("Date,Description,Amount,PIN,Password\n2026-11-01,Card 4111111111111111 purchase,10,1234,secret\n"))
    assert result.ok
    assert result.transactions["Description"].iloc[0] == "Card XXXX1111 purchase"
    assert "1234" not in result.transactions.to_csv() and "secret" not in result.transactions.to_csv()
    assert any("credentials" in w for w in result.warnings)
    assert mask_numbers("ref 123456") == "ref 123456"  # short references stay readable


def test_summary_is_descriptive_only():
    frame = parse_statement(_csv("Date,Description,Amount\n2026-11-01,a,-10\n2026-11-02,b,25\n")).transactions
    stats = summarize(frame)
    assert stats["debits"] == 1 and stats["credits"] == 1 and stats["debit_total"] == 10 and stats["credit_total"] == 25
    assert not any("risk" in key or "score" in key for key in stats)
    mixed = pd.concat([frame, frame.assign(Currency="INR (sandbox)")], ignore_index=True)
    assert summarize(mixed)["debit_total"] is None  # never adds amounts across different or unknown currencies


# ---------- separation from the fraud model ----------

def test_bank_transactions_cannot_be_fed_to_the_model(model):
    from services.inference import score_frame

    consent = SandboxProvider().request_consent("sbx-savings", months=1, approved=True)
    frame = SandboxProvider().fetch_transactions(consent)
    assert not any(column.startswith("V") and column[1:].isdigit() for column in frame.columns)
    with pytest.raises((KeyError, ValueError)):
        score_frame(model, frame)
    assert "V1–V28" in MODEL_SCORING_NOTE and "No features are generated" in MODEL_SCORING_NOTE


def test_banking_code_never_imports_the_model():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    for path in [*(root / "services" / "banking").glob("*.py"), root / "ui" / "bank_panel.py"]:
        imports = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith(("import ", "from "))]
        assert not any("inference" in line or "repository" in line or "demo" in line for line in imports), path


# ---------- Analyze page ----------

def _analyze_button(at):
    return next(b for b in at.button if b.label == "Analyze transaction")


@pytest.mark.parametrize("value", [-10.0, 5_000_000.01, 1_248_758_499.0])
def test_rejected_amounts_disable_analysis_without_changing_them(signed_in, value):
    _, token = signed_in
    at = _run(token, "analyze")
    at.number_input(key="az_amount").set_value(value).run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.number_input(key="az_amount").value == value  # kept exactly as typed, never clipped
    assert at.error and _analyze_button(at).disabled


def test_in_range_amount_scores_without_a_warning(signed_in):
    user, token = signed_in
    at = _run(token, "analyze")
    pills = at.get("button_group")[0]
    pills.set_value("₹10,000").run()  # inside the training range but rare (above its 99.9th percentile)
    assert at.number_input(key="az_amount").value == 10_000
    assert [w.value.split(":")[0] for w in at.warning] == ["Unusually large"] and not _analyze_button(at).disabled
    at.get("button_group")[0].set_value("₹1,000").run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.number_input(key="az_amount").value == 1_000
    assert not at.error and not at.warning and not _analyze_button(at).disabled
    count = len(repo.list_analyses(user.id))
    _analyze_button(at).click().run()
    assert not at.exception and len(repo.list_analyses(user.id)) == count + 1
    assert not at.warning


def test_50_lakh_is_scored_with_the_out_of_training_warning(signed_in, model):
    from services.inference import score_frame

    user, token = signed_in
    at = _run(token, "analyze")
    at.get("button_group")[0].set_value("₹50 lakh").run()
    assert at.number_input(key="az_amount").value == 5_000_000
    assert not at.error and not _analyze_button(at).disabled  # outside training range is a warning, not a block
    assert [w.value for w in at.warning] == [amounts.OUT_OF_TRAINING_WARNING]
    _analyze_button(at).click().run()
    assert not at.exception, [e.value for e in at.exception]
    # the warning is shown with the risk assessment as well as under the input
    assert [w.value for w in at.warning] == [amounts.OUT_OF_TRAINING_WARNING] * 2
    saved = repo.list_analyses(user.id, sort="Newest first").iloc[0]
    assert saved["amount"] == 5_000_000
    assert any(n["body"] == amounts.OUT_OF_TRAINING_WARNING for n in repo.list_notes(user.id, saved["id"]))
    # the score is the unmodified model's output for exactly these inputs: no clipping, no generated features
    row = pd.DataFrame([{"Amount": 5_000_000.0, **{f"V{i}": 0.0 for i in range(1, 29)}}])[model.raw_columns]
    assert saved["probability"] == pytest.approx(float(score_frame(model, row)["probability"].iloc[0]))
    assert model.fingerprint == "a3937118e023"


def test_demo_transactions_score_exactly_as_before(signed_in, model):
    from services.demo import demo_transactions
    from services.inference import score_frame

    user, token = signed_in
    at = _run(token, "analyze")
    for demo in demo_transactions(model):
        assert check_amount(demo.features["Amount"], load_profile(model.fingerprint)).status in ("ok", "rare")
        next(b for b in at.button if b.key == f"az-demo-{demo.key}").click().run()
        assert not at.exception, [e.value for e in at.exception]
        assert not at.warning  # demo rows are inside the training range
        saved = repo.list_analyses(user.id, sort="Newest first").iloc[0]
        expected = score_frame(model, pd.DataFrame([demo.features])[model.raw_columns]).iloc[0]
        assert saved["probability"] == pytest.approx(float(expected["probability"]))
        assert bool(saved["flagged"]) == bool(expected["flagged"])


def test_bank_imports_on_the_page_never_create_analyses(signed_in):
    user, token = signed_in
    consent = SandboxProvider().request_consent("sbx-savings", months=1, approved=True)
    institution = SandboxProvider().institutions()[0]
    frame = SandboxProvider().fetch_transactions(consent)
    count = len(repo.list_analyses(user.id))
    at = _run(token, "analyze", {"bk_connection": {"consent": consent, "institution": institution, "rows": len(frame)},
                                 "bk_transactions": frame})
    assert not at.exception, [e.value for e in at.exception]
    text = " ".join(str(m.value) for m in at.markdown)
    assert "Connected · Sandbox" in text and "Not scored by the fraud model" in text
    table = next(df.value for df in at.dataframe if "Model score" in df.value.columns)
    assert table["Model score"].eq("Not scored").all() and len(table) == len(frame)
    assert len(repo.list_analyses(user.id)) == count
    next(b for b in at.button if b.key == "bk-revoke").click().run()
    assert not at.exception and "bk_connection" not in at.session_state
    assert at.session_state["bk_transactions"].empty
