import pandas as pd

from services import auth
from services import repository as repo
from services.analytics import evaluation_from_metrics
from services.inference import load_bundle
from services.reports import model_summary_frame, risk_summary_pdf, to_csv_bytes


def test_csv_and_pdf_exports(app_db):
    bundle = load_bundle()
    evaluation = evaluation_from_metrics(bundle.test_metrics)
    user = auth.register("analyst@example.com", "Test Analyst", "Riskdemo2026!")
    analysis_id = repo.create_analysis(user.id, repo.ScoredTransaction(50.0, 0.99, 99.0, "CRITICAL", True, bundle.threshold,
                                                                       bundle.model_name, bundle.fingerprint))
    repo.add_note(user.id, analysis_id, "Line one\nline two")
    repo.set_feedback(user.id, analysis_id, "Confirmed fraud")

    cases = repo.investigation_export(user.id)
    assert cases.loc[0, "analyst_verdict"] == "Confirmed fraud"
    assert "Line one line two" in cases.loc[0, "notes"]

    summary = model_summary_frame(bundle, evaluation)
    values = dict(zip(summary["item"], summary["value"]))
    assert values["True positives"] == evaluation.tp
    assert values["Precision"] == f"{evaluation.precision:.4f}"
    assert to_csv_bytes(summary).startswith(b"item,value")

    pdf = risk_summary_pdf(user_name=user.full_name, bundle=bundle, evaluation=evaluation, activity=repo.activity_frame(user.id),
                           cases=cases, feedback=repo.feedback_crosstab(user.id))
    assert pdf.startswith(b"%PDF") and len(pdf) > 10_000


def test_pdf_handles_an_empty_workspace(app_db):
    bundle = load_bundle()
    empty = pd.DataFrame(columns=["created_at", "risk_score", "risk_category", "flagged", "source"])
    pdf = risk_summary_pdf(user_name="Nobody", bundle=bundle, evaluation=evaluation_from_metrics(bundle.test_metrics),
                           activity=empty, cases=pd.DataFrame(), feedback=pd.DataFrame(columns=["verdict", "flagged"]))
    assert pdf.startswith(b"%PDF")
