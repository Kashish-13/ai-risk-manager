"""Settings: profile, security, preferences, appearance, and data controls."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from services import auth
from services import repository as repo
from services.reports import to_csv_bytes
from services.settings import ROOT, SESSION_IDLE_MINUTES, SESSION_MAX_HOURS, database_path
from ui.components import card, card_title, local_time, note, page_header
from ui.state import user
from ui.theme import mode

LANDING_LABELS = {"overview": "Command Center", "alerts": "Alert Management", "investigation": "Investigation Workspace",
                  "analyze": "Analyze Transaction"}
EVENT_LABELS = {"login_success": "Signed in", "login_failed": "Failed sign-in attempt", "logout": "Signed out",
                "password_changed": "Password changed", "account_created": "Account created",
                "other_sessions_revoked": "Other sessions signed out"}


@st.dialog("Clear analysis history?", width="small")
def _clear_dialog(user_id: int) -> None:
    count = len(repo.list_analyses(user_id))
    batches = len(repo.list_batches(user_id))
    st.write(f"This permanently deletes {count:,} analyses, {batches:,} batch runs, and the cases you own, including their notes, "
             "verdicts, evidence, and review history. Audit events and your account are kept. This cannot be undone.")
    typed = st.text_input("Type CLEAR to confirm")
    cancel, confirm = st.columns(2)
    if cancel.button("Cancel", width="stretch"):
        st.rerun()
    if confirm.button("Delete history", type="primary", width="stretch", disabled=typed.strip() != "CLEAR"):
        deleted = repo.clear_history(user_id)
        for key in [k for k in st.session_state if str(k).startswith(("inv_", "al_", "cs_", "cc_", "tx_result", "bt_", "rp_"))]:
            del st.session_state[key]
        st.session_state["settings_flash"] = f"Deleted {deleted:,} analyses and all batch runs."
        st.rerun()


def _profile(me) -> None:
    with card("st-profile"):
        card_title("Profile", "How you appear in this workspace")
        with st.form("profile-form", border=False):
            name = st.text_input("Full name", value=me.full_name, max_chars=80)
            st.text_input("Email", value=me.email, disabled=True, help="Email is your sign-in identifier and cannot be changed here.")
            saved = st.form_submit_button("Save profile", type="primary")
        if saved:
            try:
                auth.update_profile(me.id, name)
            except auth.AuthError as exc:
                st.error(str(exc))
            else:
                st.session_state["settings_flash"] = "Profile updated."
                st.rerun()
        a, b = st.columns(2)
        a.caption(f"Member since {local_time(me.created_at, '%d %b %Y')}")
        b.caption(f"Last sign-in {local_time(me.last_login_at)}")


def _security(me) -> None:
    with card("st-password"):
        card_title("Change password", "Other active sessions are signed out when you change your password")
        with st.form("password-form", clear_on_submit=True, border=False):
            current = st.text_input("Current password", type="password", autocomplete="current-password")
            new = st.text_input("New password", type="password", autocomplete="new-password")
            confirm = st.text_input("Confirm new password", type="password", autocomplete="new-password")
            st.caption("10+ characters with an uppercase letter, a lowercase letter, and a number.")
            submitted = st.form_submit_button("Update password", type="primary")
        if submitted:
            if new != confirm:
                st.error("New passwords do not match.")
            else:
                try:
                    auth.change_password(me.id, current, new, st.session_state.get("session_token"))
                except auth.AuthError as exc:
                    st.error(str(exc))
                else:
                    st.success("Password updated. Other sessions were signed out.", icon=":material/check_circle:")
    with card("st-sessions"):
        card_title("Sessions", f"Sessions end after {SESSION_IDLE_MINUTES} minutes of inactivity or {SESSION_MAX_HOURS} hours in total")
        if st.button("Sign out all other sessions", icon=":material/devices:"):
            count = auth.revoke_other_sessions(me.id, st.session_state.get("session_token"))
            st.success(f"Signed out {count} other session(s).", icon=":material/check_circle:")
        events = auth.security_events(me.id)
        if events:
            st.dataframe(pd.DataFrame({"Event": [EVENT_LABELS.get(e["event_type"], e["event_type"]) for e in events],
                                       "When": [local_time(e["created_at"]) for e in events]}), hide_index=True, width="stretch")
    note("Accounts are stored in a local SQLite database with Argon2id password hashes and server-side sessions. This is prototype "
         "authentication: a public deployment needs a managed identity provider (SSO/OIDC), HTTPS, MFA, and persistent secure cookies.",
         "Prototype security.")


def _preferences(me) -> None:
    with card("st-prefs"):
        card_title("Workspace preferences")
        with st.form("prefs-form", border=False):
            landing = st.selectbox("Page to open after sign-in", list(LANDING_LABELS), format_func=LANDING_LABELS.get,
                                   index=list(LANDING_LABELS).index(me.pref_landing_page))
            queue = st.toggle("Add flagged and HIGH/CRITICAL batch rows to the review queue", value=me.pref_queue_batch_high,
                              help="When on, each batch run raises Pending alerts in Alert Management for rows that need review.")
            saved = st.form_submit_button("Save preferences", type="primary")
        if saved:
            auth.update_preferences(me.id, landing, queue)
            st.session_state["settings_flash"] = "Preferences saved."
            st.rerun()
    with card("st-theme"):
        card_title("Appearance", f"Current theme: {mode().title()}")
        st.markdown("AI Risk Manager ships complete **light** and **dark** themes; charts and risk colours adapt to each. "
                    "Switch from the **⋮ menu (top right) → Settings → Choose app theme**, where you can pick Light, Dark, or "
                    "follow your system. Streamlit stores this choice in your browser.")


def _db_location() -> str:
    path = database_path().resolve()
    try:
        return f"`{path.relative_to(ROOT.resolve()).as_posix()}`"
    except ValueError:
        return "the database file set by `AIRM_DB_PATH`"


def _data(me) -> None:
    with card("st-data"):
        card_title("Data retention", "What this workspace stores")
        st.markdown(
            "- **Stored:** analysis ID, timestamp, Amount, fraud probability, risk score and category, model decision, model fingerprint, "
            "review status, notes, verdicts, review history, and audit events.\n"
            "- **Not stored:** V1–V28 inputs (single or batch), uploaded files, or any customer, merchant, or device data.\n"
            f"- Data stays in {_db_location()} on this machine until you clear it.")
    with card("st-export"):
        card_title("Export your data")
        history = repo.list_analyses(me.id)
        a, b = st.columns(2)
        a.download_button("Analysis history (CSV)", data=to_csv_bytes(history.drop(columns=["top_factors", "user_id"], errors="ignore")),
                          file_name="my_analysis_history.csv", mime="text/csv", icon=":material/download:", width="stretch",
                          disabled=history.empty, on_click=repo.log_export, args=(me.id, "settings_history"))
        cases = repo.investigation_export(me.id)
        b.download_button("Investigation report (CSV)", data=to_csv_bytes(cases), file_name="my_investigations.csv", mime="text/csv",
                          icon=":material/download:", width="stretch", disabled=cases.empty,
                          on_click=repo.log_export, args=(me.id, "settings_investigations"))
    with card("st-danger"):
        card_title("Clear analysis history", "Permanently delete all analyses, batch runs, cases, notes, and verdicts in your workspace")
        if st.button("Clear history…", icon=":material/delete:"):
            _clear_dialog(me.id)


def render() -> None:
    me = user()
    page_header("Settings", "Manage your profile, security, preferences, and workspace data.")
    if flash := st.session_state.pop("settings_flash", None):
        st.success(flash, icon=":material/check_circle:")
    profile, security, preferences, data = st.tabs(["Profile", "Security", "Preferences", "Data & privacy"])
    with profile:
        _profile(me)
    with security:
        _security(me)
    with preferences:
        _preferences(me)
    with data:
        _data(me)
