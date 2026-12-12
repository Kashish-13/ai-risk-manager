"""App-level checks with Streamlit's AppTest: the auth gate, the signed-in shell, and every page rendering."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from services import auth
from services import repository as repo

APP = str(Path(__file__).resolve().parents[1] / "app.py")
PAGES = ["overview", "analyze", "batch", "alerts", "insights", "settings"]
# Each section's internal views, selected through the same session keys the navigation uses.
VIEWS = [("alerts", "inv_view", view) for view in ("Alert queue", "Cases", "Audit trail")] + [
    ("insights", "mi_view", view) for view in ("Performance", "What drives predictions", "Threshold trade-off", "Model details")]


def _render_page(page_key: str) -> None:
    from importlib import import_module

    import streamlit as st

    from services.auth import resolve_session

    st.session_state["user"] = resolve_session(st.session_state["session_token"])
    import_module(f"ui.views.{page_key}").render()


def _run(token: str, page: str, state: dict | None = None) -> AppTest:
    at = AppTest.from_function(_render_page, args=(page,), default_timeout=60)
    at.session_state["session_token"] = token
    for key, value in (state or {}).items():
        at.session_state[key] = value
    return at.run()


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
    assert not any("Dashboard" in str(item.value) for item in at.markdown)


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
    assert any("Dashboard" in str(item.value) for item in at.markdown)
    assert any(button.label == "Sign out" for button in at.sidebar.button)


def test_sidebar_offers_exactly_the_five_sections(signed_in):
    _, token = signed_in
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["session_token"] = token
    at.run()
    sidebar_text = " ".join(str(item.value) for item in at.sidebar.markdown)
    assert "Dashboard" in sidebar_text  # the active page is drawn as text; the other four are page links
    links = [el.proto.label for el in at.sidebar.get("page_link")]
    assert links == ["Analyze Transaction", "Batch Analysis", "Alerts & Cases", "Model Insights"]


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_without_errors(signed_in, page):
    _, token = signed_in
    at = _run(token, page)
    assert not at.exception, [e.value for e in at.exception]


@pytest.mark.parametrize(("page", "key", "view"), VIEWS)
def test_every_section_view_renders_without_errors(signed_in, page, key, view):
    _, token = signed_in
    at = _run(token, page, {key: view})
    assert not at.exception, [e.value for e in at.exception]


def test_alert_and_case_views_render_with_focus(signed_in):
    from services import cases as cs

    user, token = signed_in
    alert_id = repo.list_analyses(user.id, sort="Highest risk first")["id"].iloc[0]
    case_id = cs.create_case(user.id, "Card testing pattern", analysis_ids=[alert_id])
    for state in ({"inv_view": "Alert queue", "al_focus": alert_id, "al_statuses": []}, {"inv_view": "Cases", "cs_focus": case_id}):
        at = _run(token, "alerts", state)
        assert not at.exception, [e.value for e in at.exception]
        assert any(case_id in str(item.value) for item in at.markdown), state["inv_view"]


@pytest.mark.parametrize(("page", "state"), [("insights", {"mi_view": "Model details"}), ("overview", {})])
def test_pages_render_once_verdicts_exist(signed_in, page, state):
    user, token = signed_in
    for record in repo.list_analyses(user.id).itertuples():
        repo.set_feedback(user.id, record.id, "Confirmed fraud" if record.flagged else "Legitimate transaction")
    at = _run(token, page, state)
    assert not at.exception, [e.value for e in at.exception]


def test_demo_transaction_is_scored_explained_and_labelled(signed_in):
    user, token = signed_in
    at = _run(token, "analyze")
    demo_buttons = [b for b in at.button if str(b.key).startswith("az-demo-")]
    assert len(demo_buttons) >= 2
    fraud = next((b for b in demo_buttons if b.key == "az-demo-fraud_caught"), demo_buttons[-1])
    fraud.click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Why the model scored it this way" in str(item.value) for item in at.markdown)
    saved = repo.list_analyses(user.id, sort="Newest first").iloc[0]
    notes = repo.list_notes(user.id, saved["id"])
    assert notes and "Demo transaction" in notes[0]["body"] and "held-out" in notes[0]["body"]
    # Pressing Analyze again on unchanged inputs keeps the saved result instead of recording a duplicate alert.
    count = len(repo.list_analyses(user.id))
    next(b for b in at.button if b.label == "Analyze transaction").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(repo.list_analyses(user.id)) == count


def test_dashboard_shows_demo_call_to_action_when_empty(app_db):
    user = auth.register("new@example.com", "New Analyst", "Riskdemo2026!")
    at = _run(auth.create_session(user.id), "overview")
    assert not at.exception, [e.value for e in at.exception]
    assert any(b.label == "Try a demo transaction" for b in at.button)
