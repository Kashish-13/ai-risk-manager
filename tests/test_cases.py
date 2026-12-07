"""Investigation cases, alert management, and the audit trail."""
import sqlite3

import pytest

from services import audit, auth
from services import cases as cs
from services import repository as repo
from services.db import connect, init_db


def scored(category="CRITICAL", flagged=True, score=97.0):
    return repo.ScoredTransaction(42.0, score / 100, score, category, flagged, 0.9378, "XGBoost", "abc123", [("V14", 2.1)])


@pytest.fixture()
def team(app_db):
    owner = auth.register("owner@example.com", "Case Owner", "Riskdemo2026!")
    peer = auth.register("peer@example.com", "Peer Analyst", "Riskdemo2026!")
    outsider = auth.register("outsider@example.com", "Out Sider", "Riskdemo2026!")
    return owner, peer, outsider


def test_case_lifecycle_links_alerts_and_records_timeline(team):
    owner, peer, _ = team
    a1 = repo.create_analysis(owner.id, scored())
    a2 = repo.create_analysis(owner.id, scored("HIGH", False, 70.0))
    case_id = cs.create_case(owner.id, "Card testing pattern", description="Two related alerts", analysis_ids=[a1, a2])
    assert case_id.startswith("CS-") and len(case_id) == 11
    case = cs.get_case(owner.id, case_id)
    assert case["status"] == "Open" and case["priority"] == "Critical"  # suggested from the highest linked risk
    assert set(case["alerts"]["id"]) == {a1, a2}
    assert all(repo.get_analysis(owner.id, a)["review_status"] == "Escalated" for a in (a1, a2))

    cs.update_case(owner.id, case_id, status="Investigating", priority="High", assignee_id=peer.id)
    cs.add_case_note(owner.id, case_id, "Checked velocity of related analyses.")
    events = cs.timeline(owner.id, case_id)
    kinds = set(events["event_type"])
    assert {"created", "alert_linked", "status_changed", "priority_changed", "assigned", "note_added"} <= kinds
    assert "status_changed" in set(events[events["scope"] == "transaction"]["event_type"])


def test_case_cannot_be_resolved_without_verdicts(team):
    owner, _, _ = team
    a1 = repo.create_analysis(owner.id, scored())
    case_id = cs.create_case(owner.id, "Single alert", analysis_ids=[a1])
    with pytest.raises(cs.CaseError, match="verdict"):
        cs.update_case(owner.id, case_id, status="Resolved")
    repo.set_feedback(owner.id, a1, "Confirmed fraud")
    cs.update_case(owner.id, case_id, status="Resolved")
    case = cs.get_case(owner.id, case_id)
    assert case["status"] == "Resolved" and case["resolved_at"]
    # The verdict is stored separately; the model's original prediction is untouched.
    alert = repo.get_analysis(owner.id, a1)
    assert alert["feedback_verdict"] == "Confirmed fraud" and alert["flagged"] is True and alert["probability"] == 0.97


def test_assignee_can_work_the_case_and_outsiders_cannot(team):
    owner, peer, outsider = team
    a1 = repo.create_analysis(owner.id, scored())
    case_id = cs.create_case(owner.id, "Shared case", assignee_id=peer.id, analysis_ids=[a1])
    assert case_id in set(cs.list_cases(peer.id, assignee="me")["id"])
    repo.set_feedback(peer.id, a1, "Legitimate transaction")
    repo.add_note(peer.id, a1, "Confirmed with issuer records.")
    assert repo.list_notes(owner.id, a1)[0]["author"] == "Peer Analyst"
    for action in (lambda: cs.get_case(outsider.id, case_id), lambda: repo.get_analysis(outsider.id, a1),
                   lambda: cs.add_case_note(outsider.id, case_id, "x"), lambda: cs.update_case(outsider.id, case_id, status="Escalated")):
        with pytest.raises(repo.RecordNotFound):
            action()
    assert cs.list_cases(outsider.id).empty
    # Unassigning removes the peer's access again.
    cs.update_case(owner.id, case_id, assignee_id=None)
    with pytest.raises(repo.RecordNotFound):
        repo.get_analysis(peer.id, a1)


def test_an_alert_belongs_to_one_case_and_only_its_owner_can_link_it(team):
    owner, peer, _ = team
    a1 = repo.create_analysis(owner.id, scored())
    first = cs.create_case(owner.id, "First", analysis_ids=[a1])
    with pytest.raises(cs.CaseError, match="already part of case"):
        cs.create_case(owner.id, "Second", analysis_ids=[a1])
    peer_alert = repo.create_analysis(peer.id, scored())
    with pytest.raises(repo.RecordNotFound):
        cs.add_alerts(owner.id, first, [peer_alert])
    with pytest.raises(cs.CaseError):
        cs.create_case(owner.id, "x")  # title too short


def test_attachment_validation_and_round_trip(team):
    owner, _, _ = team
    case_id = cs.create_case(owner.id, "Evidence case")
    pdf = b"%PDF-1.4 minimal"
    attachment_id = cs.add_attachment(owner.id, case_id, "../../statement.pdf", pdf)
    listed = cs.list_attachments(owner.id, case_id)
    assert listed[0]["filename"] == "statement.pdf" and listed[0]["size_bytes"] == len(pdf)
    assert cs.get_attachment(owner.id, case_id, attachment_id)["content"] == pdf
    for name, data, message in (("note.exe", b"MZ", "Attach a PDF"), ("fake.pdf", b"not a pdf", "does not match"),
                                ("empty.txt", b"", "empty"), ("big.txt", b"a" * (5 * 1024 * 1024 + 1), "limited")):
        with pytest.raises(cs.CaseError, match=message):
            cs.add_attachment(owner.id, case_id, name, data)


def test_alert_filters_sorting_and_bulk_review(team):
    owner, _, _ = team
    ids = [repo.create_analysis(owner.id, scored(c, f, s)) for c, f, s in
           (("CRITICAL", True, 99.0), ("HIGH", False, 65.0), ("LOW", False, 3.0))]
    pending = repo.list_analyses(owner.id, statuses=["Pending"], sort="Highest risk first")
    assert list(pending["id"]) == ids[:2]
    assert list(repo.list_analyses(owner.id, score_min=60, score_max=80)["id"]) == [ids[1]]
    assert repo.bulk_update_status(owner.id, ids[:2] + [ids[0]], "Reviewed") == 2
    assert repo.alert_counts(owner.id)["Reviewed"] == 2
    exported = repo.alerts_export(repo.list_analyses(owner.id))
    assert {"analysis_id", "alert_status", "analyst_verdict", "model_flagged"} <= set(exported.columns)


def test_audit_trail_records_actions_without_secrets(team):
    owner, peer, outsider = team
    auth.authenticate("owner@example.com", "Riskdemo2026!")
    a1 = repo.create_analysis(owner.id, scored())
    case_id = cs.create_case(owner.id, "Audited case", analysis_ids=[a1], assignee_id=peer.id)
    repo.set_feedback(owner.id, a1, "Inconclusive")
    cs.update_case(owner.id, case_id, status="Escalated")
    auth.update_preferences(owner.id, "alerts", True)
    repo.log_export(owner.id, "alerts_csv")
    events = audit.list_events(owner.id)
    types = set(events["event_type"])
    assert {"login_success", "analysis_created", "case_created", "verdict_recorded", "case_status_changed",
            "preferences_updated", "report_exported"} <= types
    assert events.loc[events["event_type"] == "case_created", "record_id"].iloc[0] == case_id
    assert "Riskdemo2026!" not in events.to_csv()
    assert case_id in set(audit.list_events(peer.id)["record_id"])  # assignee sees case activity
    assert audit.list_events(outsider.id, search=case_id).empty
    assert set(audit.list_events(owner.id, categories=["Cases"])["category"]) == {"Cases"}


def test_migration_upgrades_a_version_one_database(app_db):
    with connect() as conn:
        conn.execute("DROP TABLE audit_events")
        conn.execute("""CREATE TABLE audit_events (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, created_at TEXT NOT NULL,
                        event_type TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '')""")
        conn.execute("INSERT INTO audit_events (created_at, event_type) VALUES ('2026-01-01T00:00:00+00:00', 'login_success')")
        conn.execute("PRAGMA user_version = 0")
    init_db()
    init_db()  # idempotent
    with connect() as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(audit_events)")}
        assert {"record_type", "record_id"} <= columns
        assert conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0] == 1
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2


def test_foreign_keys_cascade_case_children(team):
    owner, _, _ = team
    a1 = repo.create_analysis(owner.id, scored())
    case_id = cs.create_case(owner.id, "Cascade", analysis_ids=[a1])
    cs.add_case_note(owner.id, case_id, "note")
    repo.clear_history(owner.id)
    with connect() as conn:
        for table in ("cases", "case_alerts", "case_notes", "case_events"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO case_alerts (case_id, analysis_id, added_at) VALUES ('CS-NOPE', 'AN-NOPE', 'x')")
