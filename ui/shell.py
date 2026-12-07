"""Application chrome: sidebar navigation, top bar, and sign-out confirmation."""
from __future__ import annotations

import re
from html import escape

import streamlit as st

from services.auth import User, revoke_session
from ui.components import html
from ui.nav import ITEMS, NAV_ITEMS, PAGES, go, open_alerts, open_case


def sign_out(user_id: int | None) -> None:
    revoke_session(st.session_state.get("session_token"), user_id)
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.session_state["flash"] = "You have been signed out."


@st.dialog("Sign out?", width="small")
def logout_dialog(user_id: int) -> None:
    st.write("Your session will end on this device. Saved analyses, alerts, and cases are kept.")
    cancel, confirm = st.columns(2)
    if cancel.button("Cancel", width="stretch"):
        st.rerun()
    if confirm.button("Sign out", type="primary", width="stretch"):
        sign_out(user_id)
        st.rerun()


def render_sidebar(current: str, user: User, pending: int = 0) -> None:
    with st.sidebar:
        html('<div class="airm-brand"><div class="airm-brand-mark"></div><div><div class="airm-brand-name">AI Risk Manager</div>'
             '<div class="airm-brand-sub">Fraud operations</div></div></div>')
        group = None
        for item in NAV_ITEMS:
            if item.group != group:
                group = item.group
                html(f'<div class="airm-nav-label">{escape(group)}</div>')
            if item.key == current:
                html(f'<div class="airm-nav-active"><span class="airm-icon">{item.icon}</span>'
                     f'<span class="airm-nav-text">{escape(item.label)}</span></div>')
            elif item.key == "alerts" and pending:
                # st.page_link cannot hold markup, so the pending count is drawn by CSS on this keyed wrapper.
                with st.container(key="navlink-alerts"):
                    st.page_link(PAGES[item.key], label=item.label, icon=f":material/{item.icon}:", width="stretch")
                html(f'<style>.st-key-navlink-alerts a:after {{ content:"{pending:,}"; position:absolute; right:10px; top:50%; '
                     'transform:translateY(-50%); background:var(--risk-critical-bg); color:var(--risk-critical-ink); border-radius:999px; '
                     'font-size:11px; padding:0 7px; line-height:18px; font-weight:600; }}</style>')
            else:
                st.page_link(PAGES[item.key], label=item.label, icon=f":material/{item.icon}:", width="stretch")
        html(f'<div class="airm-user"><div class="airm-avatar">{escape(user.initials)}</div><div style="min-width:0">'
             f'<div class="airm-user-name">{escape(user.full_name)}</div><div class="airm-user-email">{escape(user.email)}</div></div></div>')
        profile, logout = st.columns(2, gap="small")
        if profile.button("Account", icon=":material/person:", width="stretch", key="sb-profile", type="tertiary"):
            go("settings")
        if logout.button("Sign out", icon=":material/logout:", width="stretch", key="sb-logout", type="tertiary"):
            logout_dialog(user.id)


def render_topbar(current: str, user: User, pending: int) -> None:
    item = ITEMS[current]
    with st.container(key="topbar"):
        crumbs, search, bell, profile = st.columns([5.0, 2.9, 1.25, 0.5], vertical_alignment="center", gap="small")
        crumbs.markdown(f'<div class="airm-crumbs">{escape(item.group.title())}<span class="sep">/</span><b>{escape(item.title)}</b></div>',
                        unsafe_allow_html=True)
        with search:
            with st.form("global-search", clear_on_submit=True, border=False, enter_to_submit=True):
                query_col, button_col = st.columns([6, 1], vertical_alignment="center", gap="xsmall")
                query = query_col.text_input("Search", placeholder="Search AN-, CS-, or BT- IDs", label_visibility="collapsed",
                                             help="Alert (AN-), case (CS-), or batch (BT-) ID")
                submitted = button_col.form_submit_button("", icon=":material/search:", width="stretch", type="tertiary")
            if submitted:
                cleaned = re.sub(r"[^A-Za-z0-9-]", "", query or "")[:20].upper()
                if cleaned.startswith("CS-"):
                    open_case(cleaned)
                elif cleaned:
                    open_alerts(statuses=None, search=cleaned, focus=cleaned if cleaned.startswith("AN-") and len(cleaned) == 11 else None)
                else:
                    st.toast("Enter an ID such as AN-7K2Q9XBD, CS-4M8T2QWE, or BT-9XK3LP2A.")
        label = f"{pending:,} pending" if pending else "Queue clear"
        if bell.button(label, icon=":material/notifications_active:" if pending else ":material/notifications:", type="tertiary",
                       help="Alerts awaiting review in Alert Management", key="tb-bell"):
            open_alerts(statuses=["Pending"])
        open_logout = False
        with profile.popover(user.initials, type="tertiary"):
            html(f'<div style="font-weight:600">{escape(user.full_name)}</div><div style="font-size:12.5px;color:var(--text-3);margin-bottom:6px">'
                 f'{escape(user.email)}</div>')
            st.page_link(PAGES["settings"], label="Account settings", icon=":material/manage_accounts:")
            if st.button("Sign out", icon=":material/logout:", key="tb-logout", type="tertiary"):
                open_logout = True
    if open_logout:
        logout_dialog(user.id)
