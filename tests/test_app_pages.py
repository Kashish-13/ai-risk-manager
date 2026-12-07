"""App-level checks with Streamlit's AppTest: the auth gate, the signed-in shell, and every page rendering."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from services import auth
from services import repository as repo

APP = str(Path(__file__).resolve().parents[1] / "app.py")
PAGES = ["overview", "transactions", "analyze", "batch", "investigation", "analytics", "explainability", "performance",
         "reports", "settings"]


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
    assert not any("Risk Overview" in str(item.value) for item in at.markdown)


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
    assert any("Risk Overview" in str(item.value) for item in at.markdown)
    assert any(button.label == "Sign out" for button in at.sidebar.button)


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_without_errors(signed_in, page):
    _, token = signed_in
    at = AppTest.from_function(_render_page, args=(page,), default_timeout=60)
    at.session_state["session_token"] = token
    at.run()
    assert not at.exception, [e.value for e in at.exception]
