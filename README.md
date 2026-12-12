# AI Risk Manager

**AI-assisted credit-card fraud detection and investigation.**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Open%20the%20app-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)](https://ai-risk-manager-kashish.streamlit.app/)
[![GitHub Repository](https://img.shields.io/badge/GitHub-Kashish--13%2Fai--risk--manager-181717?style=for-the-badge&logo=github&logoColor=white)](https://github.com/Kashish-13/ai-risk-manager)

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-%E2%89%A51.63-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![XGBoost 2.1.4](https://img.shields.io/badge/XGBoost-2.1.4-1f5eff)](https://xgboost.readthedocs.io/)
[![scikit-learn 1.8.0](https://img.shields.io/badge/scikit--learn-1.8.0-F7931E?logo=scikitlearn&logoColor=white)](https://scikit-learn.org/)
[![Explainability: TreeSHAP](https://img.shields.io/badge/Explainability-TreeSHAP-0b9e98)](#the-five-sections)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)

**Live demo:** <https://ai-risk-manager-kashish.streamlit.app/> · **Source:** <https://github.com/Kashish-13/ai-risk-manager>

A trained XGBoost pipeline scores transactions and TreeSHAP explains each score. Suspicious transactions become prioritized alerts, and analysts investigate them in cases with notes, verdicts, and a full audit trail. Every model metric shown comes from the saved held-out evaluation, never from hard-coded numbers.

 
 AI-powered credit card fraud detection and investigation platform built with Python, XGBoost, TreeSHAP, and Streamlit, featuring real-time risk scoring, explainable AI, batch analysis, fraud alerts, and case management.

Live Demo: https://ai-risk-manager-kashish.streamlit.app/


```text
Transaction → AI risk score → Explanation → Fraud alert → Investigation → Resolution
```


**Problem:** credit-card transaction fraud detection and risk scoring (Razorpay Buildathon, AI Risk Manager track: build a working detector for a class of financial loss and measure precision and recall on a held-out test set).

**Contents:** [Try it](#try-it) · [Held-out results](#held-out-results) · [Product interface](#product-interface) · [Application Preview](#application-preview) · [The five sections](#the-five-sections) · [Demo mode](#demo-mode) · [Architecture](#architecture) · [ML pipeline](#machine-learning-pipeline) · [Run locally](#run-locally) · [Limitations](#limitations)

## Try it

1. Open the **[live demo](https://ai-risk-manager-kashish.streamlit.app/)**, hosted on Streamlit Community Cloud.
2. Choose **Create an account** — accounts are local to the demo; no real details are needed.
3. Go to **Analyze Transaction → Demo mode** and pick a prepared transaction, or **Batch Analysis → Score demo batch**.

> The live demo's storage is ephemeral: accounts and saved work reset whenever the app restarts.

## Held-out results

Measured once on 56,962 test transactions the model never saw (99 fraud, 0.17%) at the validation-selected threshold **0.9378**, using model fingerprint **`a3937118e023`** (SHA-256 prefix of `models/final_model.joblib`):

| Precision | Recall (fraud caught) | F1 | PR-AUC | ROC-AUC | Confusion matrix |
|---:|---:|---:|---:|---:|---|
| 95.3% | 81.8% (81 of 99) | 88.0% | 89.1% | 99.1% | 4 false alarms · 18 missed |

Accuracy is deliberately not reported as a headline: calling every transaction legitimate would be 99.83% accurate and catch no fraud. The app explains this on the Model Insights page.

## Product interface

A five-section fintech interface built in Streamlit with a custom design system (`ui/theme.py`).

| Element | Design |
|---|---|
| **Hero** | The Dashboard opens with **"See Fraud Before It Happens."**, an **Analyze Transaction** call to action, and a product preview drawn only from real workspace and model figures. |
| **Visual identity** | Deep-navy sidebar, navy-to-electric-blue page header bands, teal for model signals, and white elevated surfaces on a light blue-grey canvas. |
| **Typography** | Plus Jakarta Sans headings and Inter body text at a 16 px base, with large display numbers for key metrics. |
| **Analytics** | Key-metric tiles, a fraud-trend chart, a risk-distribution donut, model-performance meters, and a how-it-works workflow with live counts. |
| **Fraud-risk visualization** | Risk gauge, risk bands always shown with text labels, TreeSHAP contribution charts with plain-language drivers, and a confusion matrix. |
| **Navigation** | Five sidebar sections with in-page view switchers, a global search for alert, case, and batch IDs, and redirects from retired page links. Layouts reflow on narrower screens. |

## Application Preview

> **Screenshots to add.** The repository does not contain application screenshots yet. Capture them from the [live demo](https://ai-risk-manager-kashish.streamlit.app/), save them under `docs/screenshots/`, and replace each placeholder below with an image link.

| Screen | Preview |
|---|---|
| **Dashboard** | _Placeholder — add `docs/screenshots/dashboard.png`_ |
| **Transaction Analysis** | _Placeholder — add `docs/screenshots/analyze-transaction.png`_ |
| **Fraud Alerts & Investigation** | _Placeholder — add `docs/screenshots/fraud-alerts-investigation.png`_ |
| **Model Insights** | _Placeholder — add `docs/screenshots/model-insights.png`_ |

**Evaluation figures already in the repository** (generated by the training pipeline, not app screenshots):

| Confusion matrix (held-out test) | Precision–recall curve |
|---|---|
| ![Confusion matrix on the held-out test set](reports/figures/confusion_matrix.png) | ![Precision–recall curve](reports/figures/precision_recall_curve.png) |

## The five sections

| Section | What it does |
|---|---|
| **Dashboard** | The hero section; four key metrics (transactions analyzed, fraud detected, detection rate, pending alerts) linking to the matching records; fraud trend and risk distribution for 7D / 30D / 90D / All; recent fraud alerts; a held-out model-performance card kept visibly separate from live workspace activity; the how-it-works workflow; a one-click **summary report (PDF)** and CSV exports. New workspaces get a "try the demo" starting point. |
| **Analyze Transaction** | Score one transaction from the real schema (Amount + V1–V28). Demo mode loads prepared rows in one click; values can also be pasted or edited individually instead of filling in 28 boxes. The result shows the fraud probability, risk band, model decision, a recommended next step, and a plain-language TreeSHAP explanation ("V14 raised the fraud risk strongly…") with the contribution chart. Flagged results become alerts automatically; any result can start an investigation. |
| **Batch Analysis** | CSV upload with column and value validation (invalid rows are rejected with reasons, never imputed), a results table with suspicious rows highlighted, probability and risk band per row, CSV download, and previous batch runs. Flagged and high-risk rows join the alert queue with their explanations. A demo batch is available. |
| **Fraud Alerts & Investigation** | **Alert queue:** alerts ranked by risk with priority, status, score and search filters, bulk actions, and a detail panel (score, recommendation, explanation, analyst verdict, notes, history). **Cases:** group alerts, set status (Open / Investigating / Escalated / Resolved), priority and assignee, add notes and evidence, record a verdict per transaction; a case cannot be resolved until every transaction has a verdict; a merged investigation timeline. **Audit trail:** every sign-in, analysis, review, case action, verdict, export and setting change, filterable and exportable. |
| **Model Insights** | **Performance:** precision, recall, F1, ROC-AUC and PR-AUC each with a beginner-friendly explanation, the confusion matrix in plain language, class imbalance, and score distributions by actual class. **What drives predictions:** global feature importance and a feature reference. **Threshold trade-off:** what-if analysis on the real held-out scores, with saved scenarios — the production threshold is never changed. **Model details:** load status, fingerprint, runtime-library check, held-out re-verification, ROC curve, evaluation history, workspace monitoring (and what is *not* monitored), and an artifact inventory with SHA-256 hashes. |

Account settings (profile, password, landing page, batch preferences, data export, clear history) are under the avatar menu. The top bar searches alert (`AN-`), case (`CS-`) and batch (`BT-`) IDs; the bell opens pending alerts.

## Demo mode

The demo uses **real rows from the public dataset's held-out test set**, chosen to show every outcome, so a reviewer can try the full workflow without preparing data:

| Demo | Actual label | Model outcome |
|---|---|---|
| Routine legitimate transaction | Legitimate | Low risk, not flagged |
| Unusual but legitimate | Legitimate | Moderate score, not flagged |
| Legitimate, but flagged | Legitimate | False alarm |
| Fraud the model caught | Fraud | Flagged (true positive) |
| Fraud scored high, not flagged | Fraud | High risk but below the threshold |
| Fraud the model missed | Fraud | Low risk (false negative) |

Each demo shows its source row and actual label next to the live result, and a provenance note is stored on the saved alert so demo activity is never mistaken for real customer activity. The demo batch holds 250 held-out rows with labels removed; fraud is deliberately over-represented (25 of 250) so the queue has examples, and the page says so.

The files (`models/demo_transactions.json`, `models/demo_batch.csv.gz`) are produced by `python scripts/build_demo_transactions.py`, which selects rows deterministically from `reports/metrics/heldout_scores.csv.gz`, re-scores them with the unchanged model, and refuses to write if any score differs. The app checks the stored model fingerprint and falls back to the original two samples if the demo file does not match the loaded model.

## Risk scoring

`Risk score = model fraud probability × 100`

| Score | Band | Guidance |
|---:|---|---|
| 0–29.99 | Low | Low model-estimated fraud risk. |
| 30–59.99 | Medium | Review may be appropriate. |
| 60–79.99 | High | Additional verification recommended. |
| 80–100 | Critical | Strong model-estimated signal; escalate for investigation. |

Whether a transaction is **flagged** is decided separately by the validation-selected threshold; the band is a human-readable severity layer used for alert priority. Critical is kept as a fourth band (rather than folding it into High) because stored alerts, case priorities, configuration and tests all rely on it. Every band is shown with a text label, never colour alone.

## Architecture

```text
OpenML 1597
  → schema and data-quality validation
  → stratified, duplicate-group-aware train / validation / test split (seed 42)
  → deterministic feature engineering inside each model pipeline
  → training-fitted imputation and scaling
  → weighted Logistic Regression and weighted XGBoost
  → validation PR-AUC model selection, validation-only F1 threshold selection
  → one final held-out test evaluation
  → saved pipeline, metrics, figures, importance, demo rows
  → Streamlit application (services/ + ui/)
```

```text
app.py               entry point: auth gate, navigation, shell
services/            no Streamlit imports
  auth.py            Argon2id hashing, sessions, lockout, profile and preferences
  db.py              SQLite connection, schema, versioned migrations (PRAGMA user_version)
  repository.py      alerts (analyses), notes, feedback, review events, batches, scenarios, exports
  cases.py           cases, case-alert links, notes, evidence, timeline
  audit.py           audit-trail queries and action labels
  inference.py       loads saved artifacts; scores via the unchanged pipeline; TreeSHAP
  evaluation.py      threshold sweeps on the saved held-out scores
  demo.py            demo transactions and demo batch (fingerprint-checked)
  inputs.py          parsing pasted V1–V28 values
  batch.py           CSV parsing and validation
  analytics.py       evaluation view of test_metrics.json
  reports.py         CSV and PDF builders
  dataset.py         historical-dataset statistics (library and tests only; no page)
ui/
  theme.py           design tokens, CSS, Plotly style
  components.py      page header, workflow strip, metrics, plain-language explanations
  charts.py          Plotly figures
  routes.py          the five sections and redirects from retired pages (pure data)
  nav.py, shell.py   page registry, sidebar, top bar, global ID search
  alert_panel.py     shared alert detail and create-case dialog
  views/             one module per section (alerts.py and insights.py host sub-views)
```

Prediction always flows through `model.predict_proba(raw_dataframe)` and `src/risk_engine.probability_to_risk`; the UI never alters features, preprocessing, the threshold, or the model.

## Dataset

[OpenML dataset 1597](https://www.openml.org/d/1597), the anonymized ULB/Worldline credit-card fraud benchmark: V1–V28 (PCA components without disclosed meaning), Amount, and Class; Time is optional.

- No merchant, customer, location, device, browser, or history fields are invented anywhere.
- The data is severely imbalanced, so precision, recall, F1 and PR-AUC are the primary metrics.
- Raw data is downloaded reproducibly and excluded from Git.

## Machine-learning pipeline

1. Validate schema, target, numeric values, missing values, duplicates, and label distribution.
2. Create deterministic Amount transforms: `log1p`, square root, zero flag, squared Amount (elapsed-time transforms only if Time is present).
3. Split 60/20/20, stratified and duplicate-group-aware, seed 42.
4. Fit preprocessing on training rows only.
5. Train class-weighted Logistic Regression and XGBoost.
6. Select the model by validation PR-AUC and its threshold by validation F1 (ties broken by higher recall).
7. Freeze the pipeline and threshold, then evaluate once on the held-out test set.

Metrics live in `reports/metrics/`. `reports/metrics/heldout_scores.csv.gz` (56,962 rows: source row, probability, label) is produced by `python scripts/build_heldout_scores.py`, which reproduces the split, scores the test rows with the unchanged model, and writes only if the confusion matrix matches `test_metrics.json` exactly (`[[56859, 4], [18, 81]]`).

## Run locally

Python 3.11 or newer.

> **Pinned model libraries.** `models/final_model.joblib` is a pickled scikit-learn/XGBoost pipeline and must be loaded with the versions in `requirements.txt` (`xgboost==2.1.4`, `scikit-learn==1.8.0`). XGBoost 3.x fails with `input stream corrupted` even though the file is intact; reinstall the requirements if you see it.

```powershell
git clone https://github.com/Kashish-13/ai-risk-manager.git
cd ai-risk-manager
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest
streamlit run app.py
```

Open http://localhost:8501, create an account, and sign in; then try **Analyze Transaction → Demo mode**. On macOS/Linux activate with `source .venv/bin/activate`. The runtime model and evaluation artifacts are committed, so nothing is retrained at startup. To reproduce the model: `python scripts/download_data.py` then `python scripts/train_model.py`.

## Authentication, data, and privacy

- **Prototype authentication.** Local accounts in SQLite (`data/app/airm.sqlite3`, git-ignored). Argon2id password hashing; random session tokens stored only as SHA-256 hashes, revoked on sign-out, expiring after 30 idle minutes or 12 hours; five failed sign-ins lock an email for 15 minutes. Reloading the tab ends the session. A public deployment needs SSO/OIDC, HTTPS, MFA, and secure cookies.
- **Stored:** generated IDs, timestamps, Amount, model outputs, review status, notes, verdicts, cases, explicitly attached evidence (with SHA-256), threshold scenarios, and audit events. **V1–V28 inputs and uploaded CSVs are never stored.**
- **Access:** analysts see their own alerts and cases plus cases assigned to them.
- **Analyst verdicts** are stored separately from model predictions, are not treated as ground truth, and never retrain the model.
- Set `AIRM_DB_PATH` to use a different database file.

## Testing

```powershell
pytest
```

The suite covers the ML contracts (feature order, preprocessing, threshold behaviour, score consistency with the original prediction path, TreeSHAP additivity, exact metric display, held-out re-verification), demo rows (live scores equal the verified held-out probabilities; labels match; fingerprint fallback), authentication, persistence and user isolation, batch validation, alerts, cases (lifecycle, permissions, resolve-needs-verdicts, attachments, migrations), the audit trail, threshold sweeps, reports, navigation and redirects from retired pages, and an app-level render of every section and sub-view.

If `pytest` cannot create its temporary folder on Windows (`PermissionError` under `%TEMP%\pytest-of-<user>`), run `pytest -p no:cacheprovider --basetemp=.\.pytest_tmp`.

## Deployment (Streamlit Community Cloud)

The [live demo](https://ai-risk-manager-kashish.streamlit.app/) runs on **Streamlit Community Cloud**. To deploy your own copy, create an app from this repository with main file `app.py`; no secrets are required. Storage there is ephemeral, so the SQLite database resets on restart — use it for demos only.

## Repository structure

```text
├── app.py                    # entry point (auth gate + navigation)
├── .streamlit/config.toml    # theme (navy sidebar, light canvas), upload limit
├── config/config.yaml        # data, model, split, and risk settings
├── data/                     # reproducible dataset area; data/app/ holds the local database
├── legacy/                   # earlier single-file dashboards, kept for reference only
├── models/                   # fitted pipeline, metadata, threshold, demo rows
├── reports/                  # metrics JSON, held-out scores, evaluation figures
├── scripts/                  # data download, training, held-out scores, demo rows
├── services/                 # business logic (no Streamlit)
├── src/                      # validation, features, training, evaluation, inference
├── tests/                    # ML contract and application tests
├── ui/                       # design system, shell, section views
└── requirements.txt
```

## Limitations

- Historical public benchmark, not live payment data; anonymized PCA features limit business interpretation, and there is no merchant, customer, device, or location context.
- False positives and false negatives remain (4 and 18 on the held-out set).
- Demo rows are real held-out rows shown with their labels; they were part of the final evaluation, not new data.
- Input drift and live accuracy are not monitored: V1–V28 are never stored and workspace transactions have no labels. The app says so.
- Threshold-trade-off figures use the held-out test set already used for evaluation; choosing a new production threshold should be redone on validation data.
- The model artifacts carry no version number or training date; the SHA-256 fingerprint is the identifier.
- Local prototype authentication; sessions do not survive a browser reload. Evidence files live in SQLite (5 MB each) without virus scanning.
- The app is designed for its own light-canvas theme with a navy sidebar; Streamlit's menu can still switch to dark, which uses a fallback palette.

## Future improvements

- Out-of-time validation and probability calibration.
- Drift, data-quality, and live performance monitoring.
- Cost-sensitive threshold governance.
- Authorized merchant and customer context, and governed feedback loops.
- Secure API serving, managed identity, and production observability.

## License

See [LICENSE](LICENSE).
