"""App-level checks with Streamlit's AppTest: the auth gate, the signed-in shell, and every page rendering."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from services import auth
from services import repository as repo

APP = str(Path(__file__).resolve().parents[1] / "app.py")
PAGES = ["overview", "alerts", "investigation", "transactions", "analyze", "batch", "analytics", "explorer", "simulator",
         "explainability", "performance", "audit", "reports", "settings"]


def _render_page(page_key: str) -> None:
    from importlib import import_module

    import streamlit as st

    from services.auth import resolve_session

    st.session_state["user"] = resolve_session(st.session_state["session_token"])
    import_module(f"ui.views.{page_key}").render()


@pytest.fixture()
def signed_in(app_db):
    user = auth.register("analyst@example.com", "Test Analyst", "Riskdemo2026!")
    repo.create_analysis(user.id, repo.ScoredTransaction(42.0, 0.97, 97.0, "CRITICAL", True, 0.9378, "XGBoost", "f",
                                                         [("V14", 2.0), ("Amount", -0.4)]))
    repo.create_analysis(user.id, repo.ScoredTransaction(12.0, 0.01, 1.0, "LOW", False, 0.9378, "XGBoost", "f"))
    return user, auth.create_session(user.id)


def test_signed_out_users_only_see_sign_in(app_db):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert any(button.label == "Sign in" for button in at.button)
    assert not any("Command Center" in str(item.value) for item in at.markdown)


def test_forged_session_token_is_rejected(app_db):
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["session_token"] = "forged-token"
    at.run()
    assert not at.exception
    assert any(button.label == "Sign in" for button in at.button)


def test_valid_session_opens_the_workspace(signed_in):
    _, token = signed_in
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["session_token"] = token
    at.run()
    assert not at.exception
    assert any("Risk Intelligence Command Center" in str(item.value) for item in at.markdown)
    assert any(button.label == "Sign out" for button in at.sidebar.button)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_without_errors(signed_in, page):
    _, token = signed_in
    at = AppTest.from_function(_render_page, args=(page,), default_timeout=60)
    at.session_state["session_token"] = token
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def test_alert_and_case_views_render_with_focus(signed_in):
    from services import cases as cs

    user, token = signed_in
    alert_id = repo.list_analyses(user.id, sort="Highest risk first")["id"].iloc[0]
    case_id = cs.create_case(user.id, "Card testing pattern", analysis_ids=[alert_id])
    for page, state in (("alerts", {"al_focus": alert_id, "al_statuses": []}), ("investigation", {"cs_focus": case_id})):
        at = AppTest.from_function(_render_page, args=(page,), default_timeout=60)
        at.session_state["session_token"] = token
        for key, value in state.items():
            at.session_state[key] = value
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        assert any(case_id in str(item.value) for item in at.markdown), page


@pytest.mark.parametrize("page", ["analytics", "performance", "reports", "overview"])
def test_pages_render_once_verdicts_exist(signed_in, page):
    user, token = signed_in
    for record in repo.list_analyses(user.id).itertuples():
        repo.set_feedback(user.id, record.id, "Confirmed fraud" if record.flagged else "Legitimate transaction")
    at = AppTest.from_function(_render_page, args=(page,), default_timeout=60)
    at.session_state["session_token"] = token
    at.run()
    assert not at.exception, [e.value for e in at.exception]
