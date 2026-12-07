"""Page registry and cross-page navigation. Pages exist only for signed-in users (see app.py)."""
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
    short: str = ""  # sidebar label when the title is too long for the navigation column

    @property
    def label(self) -> str:
        return self.short or self.title


# Keys are stable identifiers (stored as landing-page preferences); titles are what users see.
NAV_ITEMS = [
    NavItem("overview", "Command Center", "space_dashboard", "Workspace"),
    NavItem("alerts", "Alert Management", "notifications_active", "Workspace"),
    NavItem("transactions", "Transaction Explorer", "receipt_long", "Workspace"),
    NavItem("investigation", "Investigation Workspace", "folder_managed", "Workspace", "Investigations"),
    NavItem("analyze", "Analyze Transaction", "query_stats", "Workspace"),
    NavItem("batch", "Batch Analysis", "upload_file", "Workspace"),
    NavItem("analytics", "Risk Analytics", "monitoring", "Intelligence"),
    NavItem("explorer", "Pattern Explorer", "scatter_plot", "Intelligence"),
    NavItem("simulator", "Threshold Simulator", "tune", "Intelligence"),
    NavItem("explainability", "Explainability", "account_tree", "Intelligence"),
    NavItem("performance", "Model Health", "monitor_heart", "Intelligence"),
    NavItem("audit", "Audit Trail", "history", "Administration"),
    NavItem("reports", "Reports", "description", "Administration"),
    NavItem("settings", "Settings", "settings", "Administration"),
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


def open_alerts(*, statuses: list[str] | None = None, priorities: list[str] | None = None, search: str = "",
                focus: str | None = None, flagged_only: bool = False) -> None:
    """Open Alert Management with the given filters (None statuses means all statuses)."""
    go("alerts", al_statuses=list(statuses) if statuses is not None else [], al_priorities=list(priorities or []),
       al_search=search, al_focus=focus, al_flagged=flagged_only, al_score=(0.0, 100.0))


def open_case(case_id: str) -> None:
    go("investigation", cs_focus=case_id, cs_search="", cs_statuses=[], cs_priorities=[], cs_assignee="All cases")
