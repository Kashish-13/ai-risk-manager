"""The product's sections and where retired page keys now live. Pure data: no Streamlit objects.

The product has five sections that follow the fraud workflow — Dashboard, Analyze Transaction,
Batch Analysis, Fraud Alerts & Investigation, Model Insights — plus Settings, reached from the
account menu rather than the main navigation.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NavItem:
    key: str
    title: str
    icon: str  # Material Symbols name
    short: str = ""  # sidebar label when the title is too long for the navigation column
    in_sidebar: bool = True

    @property
    def label(self) -> str:
        return self.short or self.title


# Keys are stable identifiers (stored as landing-page preferences); titles are what users see.
NAV_ITEMS = [
    NavItem("overview", "Dashboard", "space_dashboard"),
    NavItem("analyze", "Analyze Transaction", "query_stats"),
    NavItem("batch", "Batch Analysis", "upload_file"),
    NavItem("alerts", "Fraud Alerts & Investigation", "notifications_active", "Alerts & Cases"),
    NavItem("insights", "Model Insights", "insights"),
    NavItem("settings", "Settings", "settings", in_sidebar=False),
]
ITEMS = {item.key: item for item in NAV_ITEMS}

ALERT_VIEWS = ("Alert queue", "Cases", "Audit trail")
INSIGHT_VIEWS = ("Performance", "What drives predictions", "Threshold trade-off", "Model details")

# Pages folded into the five sections. Older landing-page preferences and links resolve here.
RETIRED = {
    "investigation": ("alerts", {"inv_view": "Cases"}),
    "audit": ("alerts", {"inv_view": "Audit trail"}),
    "transactions": ("alerts", {"inv_view": "Alert queue"}),
    "reports": ("overview", {}),
    "analytics": ("insights", {"mi_view": "Performance"}),
    "performance": ("insights", {"mi_view": "Model details"}),
    "explainability": ("insights", {"mi_view": "What drives predictions"}),
    "simulator": ("insights", {"mi_view": "Threshold trade-off"}),
    "explorer": ("insights", {"mi_view": "Performance"}),
}


def resolve(key: str) -> tuple[str, dict]:
    """Current page key and view state for any key, including retired ones."""
    if key in ITEMS:
        return key, {}
    return RETIRED.get(key, ("overview", {}))
