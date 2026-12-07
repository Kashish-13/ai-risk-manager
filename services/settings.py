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
BATCH_EXPLAIN_LIMIT = 2_000  # queued batch rows explained with TreeSHAP per upload

RISK_CATEGORIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
# Alert status of a scored transaction (stored on analyses.review_status).
REVIEW_STATUSES = ("Pending", "Escalated", "Reviewed", "Closed")
FEEDBACK_VERDICTS = ("Confirmed fraud", "Legitimate transaction", "Inconclusive")
LANDING_PAGES = ("overview", "alerts", "investigation", "analyze")

CASE_STATUSES = ("Open", "Investigating", "Escalated", "Resolved")
CASE_PRIORITIES = ("Low", "Medium", "High", "Critical")
PRIORITY_FOR_RISK = {"LOW": "Low", "MEDIUM": "Medium", "HIGH": "High", "CRITICAL": "Critical"}

ATTACHMENT_MAX_BYTES = 5 * 1024 * 1024
ATTACHMENT_TYPES = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                    "csv": "text/csv", "txt": "text/plain"}

# Held-out test-set probabilities produced by scripts/build_heldout_scores.py from the saved model.
HELDOUT_SCORES_PATH = METRICS_DIR / "heldout_scores.csv.gz"
HELDOUT_MANIFEST_PATH = METRICS_DIR / "heldout_scores_manifest.json"


def database_path() -> Path:
    override = os.environ.get("AIRM_DB_PATH")
    return Path(override) if override else ROOT / "data" / "app" / "airm.sqlite3"
