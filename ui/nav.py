"""Page registry. Pages exist only for signed-in users (see app.py)."""
from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module

import streamlit as st


@dataclass(frozen=True)
class NavItem:
    key: str
    title: str
    icon: str  # Material Symbols name
    group: str


NAV_ITEMS = [
    NavItem("overview", "Overview", "space_dashboard", "Monitor"),
    NavItem("transactions", "Transactions", "receipt_long", "Monitor"),
    NavItem("analyze", "Analyze Transaction", "query_stats", "Analyze"),
    NavItem("batch", "Batch Analysis", "upload_file", "Analyze"),
    NavItem("investigation", "Investigation Center", "policy", "Investigate"),
    NavItem("analytics", "Risk Analytics", "monitoring", "Insights"),
    NavItem("explainability", "Explainability", "account_tree", "Insights"),
    NavItem("performance", "Model Performance", "speed", "Insights"),
    NavItem("reports", "Reports", "description", "Workspace"),
    NavItem("settings", "Settings", "settings", "Workspace"),
]
ITEMS = {item.key: item for item in NAV_ITEMS}


def _runner(key: str):
    def run() -> None:
        import_module(f"ui.views.{key}").render()

    run.__name__ = f"view_{key}"
    return run


PAGES = {
    item.key: st.Page(_runner(item.key), title=item.title, icon=f":material/{item.icon}:", url_path=item.key, default=item.key == "overview")
    for item in NAV_ITEMS
}


def current_key(page) -> str:
    for key, registered in PAGES.items():
        if registered.url_path == page.url_path:
            return key
    return "overview"


def go(key: str, **state) -> None:
    st.session_state.update(state)
    st.switch_page(PAGES[key])
