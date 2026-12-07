import pandas as pd
import pytest

from services import auth
from services import repository as repo


def scored(category="CRITICAL", flagged=True, score=97.0, factors=None):
    return repo.ScoredTransaction(amount=120.5, probability=score / 100, risk_score=score, risk_category=category,
                                  flagged=flagged, decision_threshold=0.9378, model_name="XGBoost",
                                  model_fingerprint="abc123def456", top_factors=factors)


@pytest.fixture()
def user(app_db):
    return auth.register("analyst@example.com", "Test Analyst", "Riskdemo2026!")


def test_initial_status_triage():
    assert repo.initial_status("CRITICAL", True) == "Pending"
    assert repo.initial_status("HIGH", False) == "Pending"
    assert repo.initial_status("MEDIUM", True) == "Pending"
    assert repo.initial_status("LOW", False) == "Closed"


def test_analysis_persists_across_connections(user):
    analysis_id = repo.create_analysis(user.id, scored(factors=[("V14", 3.3)]))
    record = repo.get_analysis(user.id, analysis_id)
    assert analysis_id.startswith("AN-") and len(analysis_id) == 11
    assert record["review_status"] == "Pending"
    assert record["top_factors"] == [["V14", 3.3]]
    assert record["flagged"] is True


def test_investigation_workflow_records_history(user):
    analysis_id = repo.create_analysis(user.id, scored())
    repo.update_status(user.id, analysis_id, "Escalated")
    repo.add_note(user.id, analysis_id, "Checked velocity; escalating.")
    repo.set_feedback(user.id, analysis_id, "Confirmed fraud")
    repo.set_feedback(user.id, analysis_id, "Inconclusive")
    record = repo.get_analysis(user.id, analysis_id)
    assert record["review_status"] == "Escalated"
    assert record["feedback_verdict"] == "Inconclusive"
    assert record["note_count"] == 1
    events = [e["event_type"] for e in repo.list_events(user.id, analysis_id)]
    assert events == ["feedback_recorded", "feedback_recorded", "note_added", "status_changed", "created"]
    with pytest.raises(ValueError):
        repo.update_status(user.id, analysis_id, "Approved")
    with pytest.raises(ValueError):
        repo.add_note(user.id, analysis_id, "   ")


def test_feedback_is_separate_from_model_prediction(user):
    analysis_id = repo.create_analysis(user.id, scored(flagged=True))
    repo.set_feedback(user.id, analysis_id, "Legitimate transaction")
    record = repo.get_analysis(user.id, analysis_id)
    assert record["flagged"] is True and record["risk_category"] == "CRITICAL"
    crosstab = repo.feedback_crosstab(user.id)
    assert crosstab.to_dict("records") == [{"verdict": "Legitimate transaction", "flagged": 1, "risk_category": "CRITICAL"}]


def test_users_cannot_access_each_others_analyses(user):
    other = auth.register("other@example.com", "Other Analyst", "Riskdemo2026!")
    analysis_id = repo.create_analysis(user.id, scored())
    with pytest.raises(repo.RecordNotFound):
        repo.get_analysis(other.id, analysis_id)
    with pytest.raises(repo.RecordNotFound):
        repo.update_status(other.id, analysis_id, "Closed")
    assert repo.list_analyses(other.id).empty


def test_filters_and_search(user):
    keep = repo.create_analysis(user.id, scored())
    repo.create_analysis(user.id, scored("LOW", False, 3.0))
    assert repo.list_analyses(user.id, categories=["LOW"])["review_status"].tolist() == ["Closed"]
    assert repo.list_analyses(user.id, statuses=["Pending"])["id"].tolist() == [keep]
    assert repo.list_analyses(user.id, search=keep[-4:].lower())["id"].tolist() == [keep]
    assert repo.pending_alert_count(user.id) == 1


def test_batch_save_queues_high_risk_rows_and_feeds_activity(user):
    results = pd.DataFrame({"amount": [10.0, 20.0, 30.0], "probability": [0.01, 0.65, 0.99],
                            "risk_score": [1.0, 65.0, 99.0], "risk_category": ["LOW", "HIGH", "CRITICAL"],
                            "flagged": [False, False, True]}, index=[1, 2, 4])
    batch_id, queued = repo.save_batch(user.id, "file.csv", results, 5, 2, True, threshold=0.9378, model_name="XGBoost", fingerprint="f")
    assert queued == 2
    assert repo.batch_results(user.id, batch_id)["row_number"].tolist() == [1, 2, 4]
    queued_rows = repo.list_analyses(user.id, sources=["batch"])
    assert sorted(queued_rows["batch_row"].tolist()) == [2, 4]
    assert len(repo.list_analyses(user.id, search=batch_id)) == 2
    _, none_queued = repo.save_batch(user.id, "file2.csv", results, 3, 0, False, threshold=0.9378, model_name="XGBoost", fingerprint="f")
    assert none_queued == 0
    activity = repo.activity_frame(user.id)
    assert len(activity) == 6 and int(activity["flagged"].sum()) == 2


def test_investigation_export_scope(user):
    auto_closed = repo.create_analysis(user.id, scored("LOW", False, 2.0))
    analyst_closed = repo.create_analysis(user.id, scored())
    repo.update_status(user.id, analyst_closed, "Closed")
    pending = repo.create_analysis(user.id, scored())
    ids = set(repo.investigation_export(user.id)["analysis_id"])
    assert ids == {analyst_closed, pending}
    assert auto_closed not in ids


def test_clear_history_cascades(user, app_db):
    analysis_id = repo.create_analysis(user.id, scored())
    repo.add_note(user.id, analysis_id, "note")
    repo.set_feedback(user.id, analysis_id, "Confirmed fraud")
    assert repo.clear_history(user.id) == 1
    assert repo.list_analyses(user.id).empty
    import sqlite3
    with sqlite3.connect(app_db) as conn:
        for table in ("investigation_notes", "analyst_feedback", "review_events", "batch_runs"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
