# AI Risk Manager

A fraud-risk operations workspace created for the Razorpay Buildathon. Analysts sign in, score single transactions or CSV batches with a trained XGBoost pipeline, work a review queue with notes, statuses, and verdicts, and export reports. Every model metric shown comes from the saved held-out evaluation artifacts.

> This is a portfolio and decision-support prototype—not a production banking authorization engine and not proof that any transaction is fraudulent.

## Buildathon challenge

**Track:** AI Risk Manager<br>
**Objective:** Build a working detector for a class of financial loss and measure precision and recall on a held-out test set.<br>
**Selected problem:** Credit-card transaction fraud detection and risk scoring.

## Product tour

Navigation is grouped into **Workspace**, **Intelligence**, and **Administration**. The top bar searches alert (`AN-`), case (`CS-`), and batch (`BT-`) IDs, and the bell opens the pending queue.

| Page | What it does |
|---|---|
| **Sign in / Create account** | Local accounts with Argon2id password hashing, validation, lockout after repeated failures, and server-side sessions. |
| **Command Center** | Period filter (7D/30D/90D/All), refresh, and activity CSV export; a metrics strip (analyzed, flagged, critical pending, active investigations, held-out recall) whose links open the matching filtered records; scoring activity and risk mix; an alert table and an investigations table whose rows open the record; recent analyst activity. Workspace activity, saved model evaluation, and the historical dataset are shown in separate, labelled sections. |
| **Alert Management** | The alert queue (every analysis the model raised): search by alert/batch/case ID, priority (risk band), status, risk-score range, model-flagged toggle, four sort orders; multi-select bulk *Mark reviewed*, *Create case*, and *Export CSV*; a detail panel with score, recommendation, TreeSHAP factors, verdict, notes, and history. |
| **Investigation Workspace** | Cases (`CS-…`) that group alerts: status (Open / Investigating / Escalated / Resolved), priority (Low–Critical), owner and assignee, notes, evidence attachments (PDF, PNG, JPG, CSV, TXT up to 5 MB, content-checked), a merged timeline, and per-transaction analyst verdicts kept separate from the model's prediction. A case cannot be resolved until every linked transaction has a verdict. |
| **Transaction Explorer** | Every transaction scored in the workspace: search by ID, risk, status, source, and date filters, sort, pagination, CSV export of the filtered set, and a side drawer with the full detail, verdict, and review actions for the selected row; plus batch runs with result downloads. |
| **Analyze Transaction** | Amount + V1–V28 input, held-out demo samples, risk gauge, model decision, recommended next step, and exact per-transaction TreeSHAP factors. |
| **Batch Analysis** | CSV upload with column/value validation (invalid rows rejected with reasons, never imputed), chunked scoring, summaries, enriched CSV download; queued rows become alerts with their TreeSHAP factors. |
| **Risk Analytics** | Saved held-out metrics with plain-language reading; workspace review status and analyst-feedback analytics. |
| **Pattern Explorer** | The historical labelled dataset: amount distribution by class, fraud rate by amount band, any feature by class, standardized mean differences, correlation heatmap, row table (`DS-` source-row IDs) with "analyze this row", CSV export. Uses only real columns (V1–V28, Amount, Class). |
| **Threshold Simulator** | What-if analysis on the real held-out scores: slider/exact value/presets, production vs proposed precision, recall, F1, TP/FP/TN/FN, flagged volume, confusion matrix, threshold curves, alert volume, and the PR trade-off. Scenarios can be saved, loaded, and deleted; **the production threshold is never changed**. |
| **Explainability** | Global feature importance from the fitted model and individual TreeSHAP explanations (predictive influence, not causation). |
| **Model Health** | Loading status, fingerprint, runtime-library check, held-out re-verification, saved metrics, confusion matrix, ROC and prediction distribution, evaluation history, workspace prediction volume/flag rate, an explicit list of what is not monitored, and an artifact inventory with SHA-256 hashes. |
| **Audit Trail** | Sign-ins, analyses, alert and case actions, verdicts, notes, evidence, exports, scenario and settings changes — with time, user, action, record type and ID; filters by category, date, record, and scope; CSV export. No passwords or tokens are recorded. |
| **Reports** | PDF risk summary and CSV exports: analysis history, alert review report, cases, audit trail, model performance summary, batch results. |
| **Settings** | Profile, password change, session sign-out, landing-page and batch-queue preferences, theme guidance, data export, and clear-history with confirmation. |

## Architecture

```text
OpenML 1597
  → schema and data-quality validation
  → stratified, duplicate-group-aware train / validation / test split
  → deterministic feature engineering inside each model pipeline
  → training-fitted imputation/scaling
  → weighted Logistic Regression + weighted XGBoost
  → validation PR-AUC model selection
  → validation-only F1 threshold selection
  → one final held-out test evaluation
  → saved pipeline, metrics, figures, importance, and demo samples
  → Streamlit application (services/ + ui/)
```

### Application layers

```text
app.py               entry point: auth gate, navigation, shell
services/            no Streamlit imports
  auth.py            Argon2id hashing, sessions, lockout, profile/preferences
  db.py              SQLite connection, schema, and versioned migrations (PRAGMA user_version)
  repository.py      alerts (analyses), notes, feedback, review events, batches, scenarios, exports
  cases.py           cases, case-alert links, notes, evidence attachments, timeline
  audit.py           audit-trail queries and action labels
  evaluation.py      threshold sweeps and confusion matrices on the saved held-out scores
  dataset.py         historical dataset loading and pattern statistics
  inference.py       loads saved artifacts; scores via the unchanged pipeline; TreeSHAP
  batch.py           CSV parsing and validation
  analytics.py       evaluation view of test_metrics.json
  reports.py         CSV + PDF builders (matplotlib)
ui/
  theme.py           design tokens, CSS, Plotly style (light + dark)
  components.py      page header, metric strip, badges, cards, formatters
  charts.py          Plotly figures
  shell.py, nav.py   sidebar, top bar, global ID search, sign-out dialog, page registry
  alert_panel.py     shared alert detail and create-case dialog
  views/             one module per page
```

Prediction still flows through `model.predict_proba(raw_dataframe)` and `src/risk_engine.probability_to_risk`; the UI does not alter features, preprocessing, threshold, or the model.

The test labels are not used for model or threshold selection. Identical feature rows are grouped so they cannot cross split boundaries. The saved model owns feature engineering and preprocessing, so `model.predict_proba(raw_dataframe)` is the deployment contract.

## Dataset

The project downloads [OpenML dataset 1597](https://www.openml.org/d/1597), the anonymized ULB/Worldline credit-card fraud benchmark. It contains V1–V28, Amount, and Class. Some representations include Time; the pipeline treats it as optional.

- No merchant, customer, location, device, browser, or transaction-history features are invented.
- Missing values, numeric validity, duplicates, and class distribution are reported before training.
- The benchmark is severely imbalanced, so accuracy is not the primary metric.

Raw data is reproducibly downloaded and excluded from Git.

## Machine-learning pipeline

1. Validate schema, target, numeric values, missing values, duplicates, and label distribution.
2. Create deterministic Amount transforms: `log1p`, square root, zero flag, and squared Amount.
3. Create safe elapsed-time transforms only if Time is present.
4. Create 60/20/20 group-aware stratified train/validation/test splits with seed 42.
5. Fit preprocessing on training rows only.
6. Train class-weighted Logistic Regression and XGBoost using a training-derived imbalance weight.
7. Select the model by validation PR-AUC.
8. Select its threshold on validation data by maximum F1, breaking ties with higher recall.
9. Freeze the pipeline and threshold, then evaluate once on the held-out test set.

Generated metrics are stored in `reports/metrics/`; they are never fabricated or hardcoded in the app. Run training to refresh the metrics below and dashboard artifacts.

## Risk scoring

`Risk Score = model fraud probability × 100`

| Score | Category | Guidance |
|---:|---|---|
| 0–29.99 | LOW | Low model-estimated fraud risk. |
| 30–59.99 | MEDIUM | Review may be appropriate. |
| 60–79.99 | HIGH | Additional verification recommended. |
| 80–100 | CRITICAL | Strong model-estimated signal; consider blocking or enhanced review. |

The independently selected fraud-decision threshold determines whether a transaction is flagged for review; the risk band provides a human-readable severity layer.

## Explainability

The dashboard reads actual importance values from the selected fitted model. XGBoost uses its learned feature importance; Logistic Regression uses absolute fitted coefficients. Feature importance represents model influence and should not be interpreted as causation. The anonymized PCA features do not support assumed business meanings.

## Local installation

Python 3.11 or newer is recommended.

> **Pinned model libraries.** `models/final_model.joblib` is a pickled scikit-learn/XGBoost pipeline, so it must be loaded with the library versions pinned in `requirements.txt` (`xgboost==2.1.4`, `scikit-learn==1.8.0`). XGBoost 3.x cannot unpickle it and fails with `input stream corrupted` even though the file is intact. If you see that message, run `pip install -r requirements.txt` in the active environment and restart the app.

```powershell
git clone https://github.com/Kashish-13/ai-risk-manager.git
cd ai-risk-manager
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest
streamlit run app.py
```

Open http://localhost:8501, choose **Create an account**, and sign in. On macOS/Linux, activate with `source .venv/bin/activate`.

The repository includes the compact runtime model and report artifacts, so the app does not retrain at startup. To reproduce the model, run `python scripts/download_data.py` then `python scripts/train_model.py`.

**Held-out scores and the Pattern Explorer.** The Threshold Simulator and Model Health curves read `reports/metrics/heldout_scores.csv.gz` (committed, 56,962 rows: source row, fraud probability, actual label). It was produced by `python scripts/build_heldout_scores.py`, which reproduces the original seed-42 split, scores the test rows with the unchanged `final_model.joblib`, and writes the file only if the confusion matrix matches `test_metrics.json` exactly (`[[56859, 4], [18, 81]]`). The Pattern Explorer additionally needs the raw dataset: run `python scripts/download_data.py` (≈150 MB, git-ignored); without it the page explains how to get it.

## Authentication, data, and privacy

- **Prototype authentication.** Accounts live in a local SQLite database (`data/app/airm.sqlite3`, git-ignored). Passwords are hashed with Argon2id; session tokens are random, stored only as SHA-256 hashes, revoked on sign-out, and expire after 30 idle minutes or 12 hours. Five failed sign-ins lock an email for 15 minutes. Reloading the browser tab ends the session (Streamlit has no secure server-set cookie). A public deployment needs a managed identity provider (SSO/OIDC), HTTPS, MFA, and persistent secure cookies.
- **What is stored:** application-generated IDs, timestamps, Amount, model outputs, review status, notes, verdicts, cases, case evidence files that an analyst explicitly attaches (stored in SQLite with their SHA-256), threshold scenarios, and audit events. **V1–V28 inputs and uploaded batch CSVs are never stored.**
- **Access:** an analyst sees their own alerts and cases plus cases assigned to them (and those cases' linked alerts). Only an alert's owner can link it to a case; an alert belongs to at most one case.
- **Schema migrations:** the database carries a schema version (`PRAGMA user_version`, now 2). Opening an older database adds the new tables and columns in place; nothing is dropped.
- **Analyst feedback** is stored separately from model predictions, is not treated as ground truth, and is never used to retrain the model.
- Set `AIRM_DB_PATH` to use a different database file.

## Testing

```powershell
pytest
```

The suite covers the original ML contracts plus cases (lifecycle, permissions, resolve-needs-verdicts, attachments, cascade deletes, migration from schema v1), the audit trail, the threshold sweep against scikit-learn, re-verification of the held-out scores, batch TreeSHAP equality with single-row explanations, authentication (hashing, validation, lockout, sessions, password change), persistence and user isolation, the investigation workflow, batch CSV validation, score consistency with the original prediction path, exact metric display, TreeSHAP additivity, report generation, and an app-level check that every page renders and that signed-out users only see sign-in.

### Latest verification (feature/premium-dashboard-redesign)

| Check | Result |
| --- | --- |
| `pytest` (full suite) | **107 passed** in both the global environment and the project `.venv` (also with `-W error::DeprecationWarning`): the 76 earlier tests plus cases/audit/migration, evaluation and simulator, batch explanations, every one of the 14 pages, focused alert/case views, and pages after verdicts exist |
| Import and lint | `python -c "import app"` passes; `pyflakes` reports nothing |
| Browser walkthrough (Playwright, light and dark) | Fresh database sign-up; single and batch scoring; all 14 pages without errors in both themes; alert found via global search → case created → priority and status changed → note and evidence attached → resolving refused until a verdict exists → verdict recorded → case resolved; threshold scenario saved; audit events present for every step |
| Model artifacts | `models/` and the saved metrics are unchanged; fingerprint `a3937118e023`; the held-out scores reproduce the saved confusion matrix exactly |

If `pytest` cannot create its temporary directory on Windows (a `PermissionError` under `%TEMP%\pytest-of-<user>`), point it at a writable folder: `pytest -p no:cacheprovider --basetemp=.\.pytest_tmp`.

## Streamlit Community Cloud deployment

1. Push this repository to GitHub.
2. In Streamlit Community Cloud, create an app with:
   - Repository: `Kashish-13/ai-risk-manager`
   - Branch: `main`
   - Main file path: `app.py`
3. Deploy. No API key or secret is required.

Streamlit Community Cloud storage is ephemeral: the SQLite database (accounts and analyses) resets when the app restarts. Use it for demos only.

The app uses repository-relative `pathlib` paths and contains no Windows-only runtime paths.

## Repository structure

```text
├── app.py                    # Streamlit entry point (auth gate + navigation)
├── .streamlit/config.toml    # light and dark themes, upload limit
├── config/config.yaml        # data, model, split, and risk settings
├── data/                     # reproducible dataset area; data/app/ holds the local database
├── legacy/                   # previous single-file dashboard, kept for reference
├── models/                   # deployable fitted pipeline and metadata
├── reports/                  # genuine metrics JSON and evaluation figures
├── scripts/                  # data download and training
├── services/                 # auth, database, inference, batch, reports
├── src/                      # validation, features, training, evaluation, inference
├── tests/                    # ML contract tests + application tests
├── ui/                       # design system, shell, and page views
└── requirements.txt
```

## Limitations

- Historical public benchmark rather than live payment-network data.
- Anonymized PCA signals limit business-level interpretation.
- No merchant, account, customer, device, or geographic context.
- False positives and false negatives remain possible.
- Model drift, security, privacy, fairness, latency, monitoring, and threshold governance need production validation.
- Local prototype authentication (see above); sessions do not survive a browser reload.
- Light/dark theme is switched from Streamlit's menu (⋮ → Settings), not from the app's own Settings page.
- The model artifacts record no version number or training date; the SHA-256 fingerprint is the identifier.
- Input drift and live accuracy are not monitored: V1–V28 are never stored and scored transactions have no ground-truth labels. Model Health says so explicitly.
- Threshold Simulator figures come from the held-out test set already used for the final evaluation; picking a new production threshold should be re-done on validation data.
- The Pattern Explorer requires the raw dataset download; the first load takes a few seconds.
- Evidence files live inside the SQLite database (5 MB limit per file); there is no virus scanning.

## Future improvements

- Temporal/out-of-time validation and probability calibration.
- Drift, data-quality, and live performance monitoring.
- Governed cost-sensitive threshold selection by business segment.
- Authorized merchant/customer context and human-review feedback loops.
- Secure API serving, managed identity (SSO/MFA), and production observability.

## License

See [LICENSE](LICENSE).
