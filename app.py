"""AI Risk Manager — Streamlit entry point.

Run with:  streamlit run app.py
"""
from __future__ import annotations

import sqlite3
import warnings

import streamlit as st

warnings.filterwarnings("ignore", message=".*older version of XGBoost.*")

st.set_page_config(page_title="AI Risk Manager", page_icon=":material/shield:", layout="wide", initial_sidebar_state="expanded")

from services.auth import resolve_session  # noqa: E402
from services.db import init_db  # noqa: E402
from services.repository import pending_alert_count  # noqa: E402
from ui.theme import inject_css  # noqa: E402

inject_css()

try:
    init_db()
except sqlite3.Error as exc:
    st.error(f"The local database could not be opened: {exc}")
    st.stop()

token = st.session_state.get("session_token")
user = resolve_session(token)

if user is None:
    if token:
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.session_state["flash"] = "Your session expired. Please sign in again."
    from ui.views import auth as auth_view

    page = st.navigation([st.Page(auth_view.render, title="Sign in", url_path="signin", default=True)], position="hidden")
    page.run()
else:
    from ui import nav
    from ui.shell import render_sidebar, render_topbar

    st.session_state["user"] = user
    page = st.navigation(list(nav.PAGES.values()), position="hidden")

    if st.session_state.pop("landing_redirect", False) and user.pref_landing_page != "overview":
        nav.go(user.pref_landing_page)  # resolves preferences that name a page folded into another section

    current = nav.current_key(page)
    try:
        pending = pending_alert_count(user.id)
        render_sidebar(current, user, pending)
        render_topbar(current, user, pending)
        page.run()
    except sqlite3.Error as exc:
        st.error(f"A database error occurred: {exc}. Your last action may not have been saved; please retry.")
