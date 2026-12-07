"""Application-level settings and project paths (ML settings stay in config/config.yaml)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / "models"
METRICS_DIR = ROOT / "reports" / "metrics"
FIGURES_DIR = ROOT / "reports" / "figures"

SESSION_IDLE_MINUTES = 30
SESSION_MAX_HOURS = 12
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_MINUTES = 15

BATCH_MAX_ROWS = 200_000
BATCH_CHUNK_ROWS = 5_000

RISK_CATEGORIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
REVIEW_STATUSES = ("Pending", "Escalated", "Reviewed", "Closed")
FEEDBACK_VERDICTS = ("Confirmed fraud", "Legitimate transaction", "Inconclusive")
LANDING_PAGES = ("overview", "analyze", "investigation")


def database_path() -> Path:
    override = os.environ.get("AIRM_DB_PATH")
    return Path(override) if override else ROOT / "data" / "app" / "airm.sqlite3"
