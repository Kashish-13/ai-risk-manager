import sqlite3

import pytest

from services import auth
from services.db import connect, utc_offset

PASSWORD = "Riskdemo2026!"


def make_user(email="analyst@example.com"):
    return auth.register(email, "Test Analyst", PASSWORD)


def test_register_stores_argon2_hash_not_plaintext(app_db):
    user = make_user("Analyst@Example.com ")
    assert user.email == "analyst@example.com"
    with sqlite3.connect(app_db) as conn:
        stored = conn.execute("SELECT password_hash FROM users").fetchone()[0]
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


def test_duplicate_email_is_rejected(app_db):
    make_user()
    with pytest.raises(auth.AuthError, match="already exists"):
        auth.register("ANALYST@example.com", "Someone Else", PASSWORD)


@pytest.mark.parametrize("password", ["short1A", "alllowercase123", "ALLUPPERCASE123", "NoDigitsHere!!", "analystLongPass1"])
def test_weak_passwords_are_rejected(app_db, password):
    with pytest.raises(auth.AuthError):
        auth.register("analyst@example.com", "Test Analyst", password)


@pytest.mark.parametrize("email", ["", "no-at-sign", "a@b", "two@@example.com"])
def test_invalid_emails_are_rejected(email):
    assert auth.email_problem(email) is not None


def test_login_success_and_generic_failure(app_db):
    make_user()
    assert auth.authenticate("analyst@example.com", PASSWORD).email == "analyst@example.com"
    with pytest.raises(auth.AuthError, match="Incorrect email or password"):
        auth.authenticate("analyst@example.com", "WrongPassword1")
    with pytest.raises(auth.AuthError, match="Incorrect email or password"):
        auth.authenticate("nobody@example.com", PASSWORD)


def test_lockout_after_repeated_failures(app_db):
    make_user()
    for _ in range(auth.LOGIN_MAX_FAILURES):
        with pytest.raises(auth.AuthError):
            auth.authenticate("analyst@example.com", "WrongPassword1")
    with pytest.raises(auth.AuthError, match="Too many failed attempts"):
        auth.authenticate("analyst@example.com", PASSWORD)


def test_session_lifecycle_logout_and_idle_expiry(app_db):
    user = make_user()
    token = auth.create_session(user.id)
    assert auth.resolve_session(token).id == user.id
    assert auth.resolve_session("not-a-real-token") is None
    auth.revoke_session(token, user.id)
    assert auth.resolve_session(token) is None

    idle = auth.create_session(user.id)
    with connect() as conn:
        conn.execute("UPDATE sessions SET last_seen_at = ?", (utc_offset(minutes=-(auth.SESSION_IDLE_MINUTES + 1)),))
    assert auth.resolve_session(idle) is None


def test_session_tokens_are_stored_hashed(app_db):
    user = make_user()
    token = auth.create_session(user.id)
    with sqlite3.connect(app_db) as conn:
        stored = conn.execute("SELECT token_hash FROM sessions").fetchone()[0]
    assert stored != token and len(stored) == 64


def test_change_password_revokes_other_sessions(app_db):
    user = make_user()
    current, other = auth.create_session(user.id), auth.create_session(user.id)
    with pytest.raises(auth.AuthError, match="current password is incorrect"):
        auth.change_password(user.id, "WrongPassword1", "Newpassword2026", current)
    auth.change_password(user.id, PASSWORD, "Newpassword2026", current)
    assert auth.resolve_session(current) is not None
    assert auth.resolve_session(other) is None
    assert auth.authenticate("analyst@example.com", "Newpassword2026").id == user.id


def test_profile_and_preferences_persist(app_db):
    user = make_user()
    auth.update_profile(user.id, "  Priya   Sharma ")
    auth.update_preferences(user.id, "investigation", False)
    refreshed = auth.authenticate("analyst@example.com", PASSWORD)
    assert refreshed.full_name == "Priya Sharma"
    assert refreshed.initials == "PS"
    assert refreshed.pref_landing_page == "investigation"
    assert refreshed.pref_queue_batch_high is False
    with pytest.raises(auth.AuthError):
        auth.update_preferences(user.id, "nowhere", True)
