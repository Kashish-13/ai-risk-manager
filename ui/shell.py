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
        html('<div class="airm-brand"><div class="airm-brand-mark">RM</div><div><div class="airm-brand-name">AI Risk Manager</div>'
             '<div class="airm-brand-sub">Fraud risk operations</div></div></div>')
        group = None
        for item in NAV_ITEMS:
            if item.group != group:
                group = item.group
                html(f'<div class="airm-nav-label">{escape(group)}</div>')
            badge = f'<span class="airm-nav-count">{pending:,}</span>' if item.key == "alerts" and pending else ""
            if item.key == current:
                html(f'<div class="airm-nav-active"><span class="material-symbols-rounded">{item.icon}</span><span class="airm-nav-text">{escape(item.title)}</span>{badge}</div>')
            else:
                label = f"{item.title}  ·  {pending:,}" if item.key == "alerts" and pending else item.title
                st.page_link(PAGES[item.key], label=label, icon=f":material/{item.icon}:", width="stretch")
        html(f'<div class="airm-user"><div class="airm-avatar">{escape(user.initials)}</div><div style="min-width:0">'
             f'<div class="airm-user-name">{escape(user.full_name)}</div><div class="airm-user-email">{escape(user.email)}</div></div></div>')
        profile, logout = st.columns(2, gap="small")
        if profile.button("Profile", icon=":material/person:", width="stretch", key="sb-profile"):
            go("settings")
        if logout.button("Sign out", icon=":material/logout:", width="stretch", key="sb-logout"):
            logout_dialog(user.id)


def render_topbar(current: str, user: User, pending: int) -> None:
    item = ITEMS[current]
    crumbs, search, bell, profile = st.columns([5.2, 2.6, 1.15, 0.55], vertical_alignment="center", gap="small")
    crumbs.markdown(f'<div class="airm-crumbs">{escape(item.group)} &nbsp;/&nbsp; <b>{escape(item.title)}</b></div>', unsafe_allow_html=True)
    with search:
        with st.form("global-search", clear_on_submit=True, border=False, enter_to_submit=True):
            query_col, button_col = st.columns([5, 1], vertical_alignment="bottom", gap="small")
            query = query_col.text_input("Search", placeholder="Search alert, case, or batch ID", label_visibility="collapsed")
            submitted = button_col.form_submit_button("", icon=":material/search:", width="stretch")
        if submitted:
            cleaned = re.sub(r"[^A-Za-z0-9-]", "", query or "")[:20].upper()
            if cleaned.startswith("CS-"):
                open_case(cleaned)
            elif cleaned:
                open_alerts(statuses=None, search=cleaned, focus=cleaned if cleaned.startswith("AN-") and len(cleaned) == 11 else None)
            else:
                st.toast("Enter an ID such as AN-7K2Q9XBD, CS-4M8T2QWE, or BT-9XK3LP2A.")
    if pending:
        if bell.button(f"{pending} pending", icon=":material/notifications_active:", type="tertiary",
                       help="Alerts awaiting review in Alert Management"):
            open_alerts(statuses=["Pending"])
    else:
        if bell.button("Queue clear", icon=":material/notifications:", type="tertiary", help="No alerts are awaiting review"):
            open_alerts(statuses=["Pending"])
    open_logout = False
    with profile.popover(user.initials, type="tertiary"):
        html(f'<div style="font-weight:600">{escape(user.full_name)}</div><div style="font-size:12.5px;color:var(--text-3);margin-bottom:6px">{escape(user.email)}</div>')
        st.page_link(PAGES["settings"], label="Account settings", icon=":material/manage_accounts:")
        if st.button("Sign out", icon=":material/logout:", key="tb-logout", type="tertiary"):
            open_logout = True
    if open_logout:
        logout_dialog(user.id)
    html('<div class="airm-divider"></div>')
