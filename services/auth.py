"""Local prototype authentication: Argon2id password hashes and server-side sessions.

Suitable for a local demo only. A public deployment needs a managed identity
provider (OIDC/SSO), HTTPS, persistent secure cookies, and MFA.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from services.db import connect, record_audit, utc_now, utc_offset
from services.settings import (
    LANDING_PAGES,
    LOGIN_LOCK_MINUTES,
    LOGIN_MAX_FAILURES,
    SESSION_IDLE_MINUTES,
    SESSION_MAX_HOURS,
)

_hasher = PasswordHasher()
# Verified against unknown emails so response time does not reveal which accounts exist.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(24))
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128


class AuthError(Exception):
    """A user-facing authentication or account error."""


@dataclass(frozen=True)
class User:
    id: int
    email: str
    full_name: str
    created_at: str
    last_login_at: str | None
    pref_landing_page: str
    pref_queue_batch_high: bool

    @property
    def initials(self) -> str:
        parts = [part for part in self.full_name.split() if part]
        letters = "".join(part[0] for part in parts[:2]) or self.email[:2]
        return letters.upper()


def _user_from_row(row: sqlite3.Row) -> User:
    return User(
        id=row["id"],
        email=row["email"],
        full_name=row["full_name"],
        created_at=row["created_at"],
        last_login_at=row["last_login_at"],
        pref_landing_page=row["pref_landing_page"],
        pref_queue_batch_high=bool(row["pref_queue_batch_high"]),
    )


def normalize_email(email: str) -> str:
    return email.strip().lower()


def email_problem(email: str) -> str | None:
    value = normalize_email(email)
    if not value:
        return "Enter your email address."
    if len(value) > 254 or not _EMAIL_RE.match(value):
        return "Enter a valid email address, such as name@company.com."
    return None


def password_problems(password: str, email: str = "") -> list[str]:
    problems = []
    if len(password) < MIN_PASSWORD_LENGTH:
        problems.append(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    if len(password) > MAX_PASSWORD_LENGTH:
        problems.append(f"Use at most {MAX_PASSWORD_LENGTH} characters.")
    if not re.search(r"[a-z]", password):
        problems.append("Include a lowercase letter.")
    if not re.search(r"[A-Z]", password):
        problems.append("Include an uppercase letter.")
    if not re.search(r"\d", password):
        problems.append("Include a number.")
    local_part = normalize_email(email).split("@")[0]
    if len(local_part) >= 3 and local_part in password.lower():
        problems.append("Do not include your email name in the password.")
    return problems


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def register(email: str, full_name: str, password: str) -> User:
    email_value = normalize_email(email)
    name = " ".join(full_name.split())
    if problem := email_problem(email_value):
        raise AuthError(problem)
    if not 2 <= len(name) <= 80:
        raise AuthError("Enter your full name (2–80 characters).")
    if problems := password_problems(password, email_value):
        raise AuthError(" ".join(problems))
    now = utc_now()
    try:
        with connect() as conn:
            cursor = conn.execute(
                "INSERT INTO users (email, full_name, password_hash, created_at, password_changed_at) VALUES (?, ?, ?, ?, ?)",
                (email_value, name, _hasher.hash(password), now, now),
            )
            record_audit(conn, "account_created", cursor.lastrowid)
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise AuthError("An account with this email already exists. Sign in instead.") from exc
    return _user_from_row(row)


def _recent_failures(conn: sqlite3.Connection, email: str) -> int:
    since = utc_offset(minutes=-LOGIN_LOCK_MINUTES)
    row = conn.execute(
        "SELECT COUNT(*) FROM audit_events WHERE event_type = 'login_failed' AND detail = ? AND created_at >= ?",
        (email, since),
    ).fetchone()
    return int(row[0])


def authenticate(email: str, password: str) -> User:
    email_value = normalize_email(email)
    generic = AuthError("Incorrect email or password.")
    with connect() as conn:
        locked = _recent_failures(conn, email_value) >= LOGIN_MAX_FAILURES
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email_value,)).fetchone()
    if locked:
        raise AuthError(f"Too many failed attempts. Try again in {LOGIN_LOCK_MINUTES} minutes.")
    try:
        _hasher.verify(row["password_hash"] if row else _DUMMY_HASH, password)
        verified = row is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        verified = False
    if not verified:
        # Committed in its own transaction so the failure counts toward the lockout.
        with connect() as conn:
            record_audit(conn, "login_failed", row["id"] if row else None, email_value)
        raise generic
    with connect() as conn:
        if _hasher.check_needs_rehash(row["password_hash"]):
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (_hasher.hash(password), row["id"]))
        conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (utc_now(), row["id"]))
        record_audit(conn, "login_success", row["id"], email_value)
        row = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
    return _user_from_row(row)


def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = utc_now()
    with connect() as conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at) VALUES (?, ?, ?, ?, ?)",
            (_token_hash(token), user_id, now, now, utc_offset(hours=SESSION_MAX_HOURS)),
        )
    return token


def resolve_session(token: str | None) -> User | None:
    """Return the session's user, enforcing revocation, idle timeout, and absolute expiry."""
    if not token:
        return None
    now = utc_now()
    idle_cutoff = utc_offset(minutes=-SESSION_IDLE_MINUTES)
    with connect() as conn:
        row = conn.execute(
            """SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ? AND s.revoked_at IS NULL AND s.expires_at > ? AND s.last_seen_at >= ?""",
            (_token_hash(token), now, idle_cutoff),
        ).fetchone()
        if row is None:
            return None
        conn.execute("UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?", (now, _token_hash(token)))
    return _user_from_row(row)


def revoke_session(token: str | None, user_id: int | None = None) -> None:
    if not token:
        return
    with connect() as conn:
        conn.execute("UPDATE sessions SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL", (utc_now(), _token_hash(token)))
        record_audit(conn, "logout", user_id)


def revoke_other_sessions(user_id: int, keep_token: str | None) -> int:
    with connect() as conn:
        cursor = conn.execute(
            "UPDATE sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL AND token_hash != ?",
            (utc_now(), user_id, _token_hash(keep_token or "")),
        )
        record_audit(conn, "other_sessions_revoked", user_id, str(cursor.rowcount))
        return cursor.rowcount


def change_password(user_id: int, current_password: str, new_password: str, keep_token: str | None) -> None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise AuthError("Account not found.")
        try:
            _hasher.verify(row["password_hash"], current_password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            raise AuthError("Your current password is incorrect.") from None
        if current_password == new_password:
            raise AuthError("Choose a password different from your current one.")
        if problems := password_problems(new_password, row["email"]):
            raise AuthError(" ".join(problems))
        now = utc_now()
        conn.execute("UPDATE users SET password_hash = ?, password_changed_at = ? WHERE id = ?", (_hasher.hash(new_password), now, user_id))
        conn.execute(
            "UPDATE sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL AND token_hash != ?",
            (now, user_id, _token_hash(keep_token or "")),
        )
        record_audit(conn, "password_changed", user_id)


def update_profile(user_id: int, full_name: str) -> None:
    name = " ".join(full_name.split())
    if not 2 <= len(name) <= 80:
        raise AuthError("Enter your full name (2–80 characters).")
    with connect() as conn:
        conn.execute("UPDATE users SET full_name = ? WHERE id = ?", (name, user_id))
        record_audit(conn, "profile_updated", user_id)


def update_preferences(user_id: int, landing_page: str, queue_batch_high: bool) -> None:
    if landing_page not in LANDING_PAGES:
        raise AuthError("Unknown landing page.")
    with connect() as conn:
        conn.execute(
            "UPDATE users SET pref_landing_page = ?, pref_queue_batch_high = ? WHERE id = ?",
            (landing_page, int(queue_batch_high), user_id),
        )
        record_audit(conn, "preferences_updated", user_id, f"landing page {landing_page}, queue batch rows {'on' if queue_batch_high else 'off'}")


def security_events(user_id: int, limit: int = 15) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """SELECT created_at, event_type FROM audit_events
               WHERE user_id = ? AND event_type IN ('login_success','login_failed','logout','password_changed','account_created','other_sessions_revoked')
               ORDER BY id DESC LIMIT ?""",
            (user_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]
