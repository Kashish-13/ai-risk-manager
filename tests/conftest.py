import pytest

from services.db import init_db


@pytest.fixture()
def app_db(tmp_path, monkeypatch):
    """Point the application at an isolated SQLite file for one test."""
    path = tmp_path / "test.sqlite3"
    monkeypatch.setenv("AIRM_DB_PATH", str(path))
    init_db()
    return path
