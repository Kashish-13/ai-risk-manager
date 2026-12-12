"""Streamlit page registry and cross-page navigation. Pages exist only for signed-in users (see app.py).

Section definitions and retired-page routing live in `ui.routes` (pure data, importable anywhere).
"""
from __future__ import annotations

from importlib import import_module

import streamlit as st

from ui.routes import NAV_ITEMS, resolve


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
    target, view_state = resolve(key)
    st.session_state.update({**view_state, **state})
    st.switch_page(PAGES[target])


def open_alerts(*, statuses: list[str] | None = None, priorities: list[str] | None = None, search: str = "",
                focus: str | None = None, flagged_only: bool = False) -> None:
    """Open the alert queue with the given filters (None statuses means all statuses)."""
    go("alerts", inv_view="Alert queue", al_statuses=list(statuses) if statuses is not None else [], al_priorities=list(priorities or []),
       al_search=search, al_focus=focus, al_flagged=flagged_only, al_score=(0.0, 100.0))


def open_case(case_id: str) -> None:
    go("alerts", inv_view="Cases", cs_focus=case_id, cs_search="", cs_statuses=[], cs_priorities=[], cs_assignee="All cases")


def open_cases(**filters) -> None:
    go("alerts", inv_view="Cases", cs_focus=None, **filters)
