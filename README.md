# AI Risk Manager

A fraud-risk operations workspace created for the Razorpay Buildathon. Analysts sign in, score single transactions or CSV batches with a trained XGBoost pipeline, work a review queue with notes, statuses, and verdicts, and export reports. Every model metric shown comes from the saved held-out evaluation artifacts.

> This is a portfolio and decision-support prototype—not a production banking authorization engine and not proof that any transaction is fraudulent.

## Buildathon challenge

**Track:** AI Risk Manager<br>
**Objective:** Build a working detector for a class of financial loss and measure precision and recall on a held-out test set.<br>
**Selected problem:** Credit-card transaction fraud detection and risk scoring.

## Product tour

| Page | What it does |
|---|---|
| **Sign in / Create account** | Local accounts with Argon2id password hashing, validation, lockout after repeated failures, and server-side sessions. |
| **Overview** | Workspace activity (your analyses, by period) kept separate from held-out model evaluation; activity, risk-distribution, score-histogram, performance, and outcome charts; recent analyses. |
| **Transactions** | Filterable analysis history (ID, risk, status, source, date) and batch runs, with CSV export. |
| **Analyze Transaction** | Amount + V1–V28 input, held-out demo samples, risk gauge, fraud probability vs. risk score, model decision, recommended next step, and exact per-transaction TreeSHAP factors. |
| **Batch Analysis** | CSV upload with column/value validation (invalid rows rejected with reasons, never imputed), chunked scoring with progress, summaries, risk filter, enriched CSV download. |
| **Investigation Center** | Review queue, case file, status (Pending / Escalated / Reviewed / Closed), notes, analyst verdict, and full case history. |
| **Risk Analytics** | Precision, recall, F1, PR-AUC, ROC-AUC, confusion matrix and TP/FP/TN/FN with plain-language reading; workspace review status and analyst-feedback analytics. |
| **Explainability** | Global feature importance from the fitted model and individual TreeSHAP explanations; importance is described as predictive influence, not causation. |
| **Model Performance** | Held-out metrics, PR and ROC curves, confusion matrix, threshold, model/dataset/split information, and validation-stage model comparison. |
| **Reports** | PDF risk summary and CSV exports: analysis history, investigation report, model performance summary, batch results. |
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
  db.py              SQLite connection + schema
  repository.py      analyses, notes, feedback, review events, batches, audit
  inference.py       loads saved artifacts; scores via the unchanged pipeline; TreeSHAP
  batch.py           CSV parsing and validation
  analytics.py       evaluation view of test_metrics.json
  reports.py         CSV + PDF builders (matplotlib)
ui/
  theme.py           design tokens, CSS, Plotly style (light + dark)
  components.py      page header, metric strip, badges, cards, formatters
  charts.py          Plotly figures
  shell.py, nav.py   sidebar, top bar, sign-out dialog, page registry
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

## Authentication, data, and privacy

- **Prototype authentication.** Accounts live in a local SQLite database (`data/app/airm.sqlite3`, git-ignored). Passwords are hashed with Argon2id; session tokens are random, stored only as SHA-256 hashes, revoked on sign-out, and expire after 30 idle minutes or 12 hours. Five failed sign-ins lock an email for 15 minutes. Reloading the browser tab ends the session (Streamlit has no secure server-set cookie). A public deployment needs a managed identity provider (SSO/OIDC), HTTPS, MFA, and persistent secure cookies.
- **What is stored:** application-generated IDs, timestamps, Amount, model outputs, review status, notes, verdicts, review history, and audit events (sign-ins, exports, history clears). **V1–V28 inputs and uploaded files are never stored.**
- **Analyst feedback** is stored separately from model predictions, is not treated as ground truth, and is never used to retrain the model.
- Set `AIRM_DB_PATH` to use a different database file.

## Testing

```powershell
pytest
```

The suite covers the original ML contracts plus authentication (hashing, validation, lockout, sessions, password change), persistence and user isolation, the investigation workflow, batch CSV validation, score consistency with the original prediction path, exact metric display, TreeSHAP additivity, report generation, and an app-level check that every page renders and that signed-out users only see sign-in.

### Latest verification (feature/premium-dashboard-redesign)

| Check | Result |
| --- | --- |
| `pytest` (full suite) | **76 passed**: 17 original ML tests, 34 auth/repository/batch-validation tests, 12 inference-service/report tests (including model fingerprint and library-version checks), 13 app-level tests |
| Import check (`python -c "import app"`) | Passes; the module now exits cleanly outside the Streamlit runtime |
| Live server (`streamlit run app.py`) | `/_stcore/health` returns `ok` |
| Browser walkthrough (Playwright, light and dark themes) | Sign-up on a fresh database, sign-in, all 10 pages, single and batch scoring, the investigation workflow (status, verdict, notes, history), PDF and CSV exports, profile update, password change (old password rejected afterwards), landing-page preference, clear-history confirmation, and sign-out |
| Model artifacts | `models/`, `reports/`, `src/`, and `config/` are byte-identical to the original snapshot; model fingerprint `a3937118e023` (SHA-256 prefix of `final_model.joblib`) |
| Clean virtual environment | Fresh `.venv` from `requirements.txt` (Streamlit 1.68, xgboost 2.1.4, scikit-learn 1.8.0): model loads, single and batch scoring match the global environment, all pages load |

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

## Future improvements

- Temporal/out-of-time validation and probability calibration.
- Drift, data-quality, and live performance monitoring.
- Governed cost-sensitive threshold selection by business segment.
- Authorized merchant/customer context and human-review feedback loops.
- Secure API serving, authentication, audit logs, and production observability.

## License

See [LICENSE](LICENSE).
