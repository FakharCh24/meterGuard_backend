# MeterGuard Backend

FastAPI service for accounts, monthly electricity bills, next-month forecasting
(Random Forest) and usage anomaly detection (Isolation Forest).

Mobile app repo: [AbdullahUsman-3824/MeterGuard](https://github.com/AbdullahUsman-3824/MeterGuard)
(Expo React Native app; point its `EXPO_PUBLIC_API_URL` at this backend).

## Run locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt   # app + test tools (the Docker image uses requirements.txt only)

python -m ml.train                      # writes artifacts/ (models, metadata, report)
uvicorn app.main:app --reload --port 8000
```

- Swagger UI: http://localhost:8000/docs
- Health: http://localhost:8000/health
- Default database: SQLite file `meterguard.db` in this repo root. Set `DATABASE_URL`
  (PostgreSQL) to use a cloud database. Copy `.env.example` to `.env`, which is
  loaded automatically (real environment variables win), for the full list of
  variables (`JWT_SECRET`, `JWT_EXPIRE_MINUTES`, `MODEL_ARTIFACT_DIR`,
  `TARIFF_PATH`, `MIN_HISTORY_MONTHS`, `MIN_ANOMALY_MONTHS`, `CORS_ORIGINS`).

## Tests

```bash
python -m pytest -q
```

Tests use a temporary SQLite database and a separate test JWT secret; the
committed `artifacts/` models are used (run `python -m ml.train` first if the
folder is missing).

## Training CLI

```bash
python -m ml.train                     # synthetic data (seed 42) + promotion gate
python -m ml.train --force             # bypass comparison with the deployed model
python -m ml.train --db-url postgresql://...   # also export real user bills
python -m ml.train --data path/to.csv  # train from a CSV instead of synthetic data
python -m ml.train --seed 7            # different synthetic sample
```

Output files in `artifacts/`:

- `consumption_model.joblib` — RandomForestRegressor
- `anomaly_model.joblib` — Isolation Forest bundle (model, seasonal factors, feature names, version)
- `metadata.json` — versions, metrics, history, SHA-256 checksums
- `last_report.json` and `reports/<timestamp>.json` — training reports

The pipeline prints a markdown summary and appends it to `GITHUB_STEP_SUMMARY`
when running in GitHub Actions.

### Promotion gate

A candidate is promoted only if:

1. It beats the persistence baseline (predicting last month's units).
2. Validation MAE improves by more than 1% over the deployed model.
3. Validation RMSE does not get worse.
4. Anomaly F1 is at least as good as the deployed model.

Rejected candidates leave the deployed artifacts untouched.

## Architecture

A **modular monolith with a layered architecture**: one FastAPI app and one
database, split into modules that each have the same layers.

```text
app/
  main.py            creates the app and connects the routers
  core/              config, database, security, errors (shared, knows no module)
  modules/
    auth/            accounts, login, tokens
    bills/           monthly bills and the tariff calculator
    meters/          meters and manual readings
    predictions/     saved forecasts and how they compared with the real bill
    ml/              next-month forecast, usage alerts, model status
```

| Layer | File | Job |
|---|---|---|
| Presentation | `router.py`, `schemas.py` | HTTP requests, validation and responses |
| Business | `service.py` | rules and transactions; knows nothing about HTTP routes |
| Data access | `repository.py` | database queries |
| Data | `models.py` | tables |

A request goes router -> service -> repository -> database. A module uses
another module's service, never its repository. Modules depend on each other in
one direction: `ml` -> `bills` -> `predictions`, and the routes use `auth` for
the logged-in user. `predictions` has no router; the `ml` module serves its data.
`tests/test_architecture.py` checks these rules.

## Feature engineering

`app/modules/ml/features.py` is shared by training and inference:

- Consumption: `lag_1`, `lag_2`, `lag_3`, `ma_3`, `ma_6`, `ma_12`,
  `month_sin`, `month_cos`, `trend_months`, `household_size`.
- Anomaly: `units`, `deviation_from_rolling3`, `deviation_ratio`,
  `seasonal_residual_ratio`, `zscore`, `month_sin`, `month_cos`.

`fill_month_series` linearly interpolates gaps so users can skip months.

## API summary (prefix `/api/v1`)

| Method | Path | Notes |
|---|---|---|
| POST | `/auth/register` | 201; 409 `email_taken` |
| POST | `/auth/login` | 401 `invalid_credentials`; 429 `too_many_attempts` after 5 wrong passwords in 15 minutes |
| GET / PATCH | `/auth/me` | read the profile / edit `name` and `household_size` |
| POST | `/auth/change-password` | `current_password`, `new_password`; returns a new token, old ones stop working; 403 `wrong_password` |
| DELETE | `/auth/me` | body `{"password": "..."}`; 204, permanently removes the account and its data; 403 `wrong_password` |
| POST | `/bills` | 201; 409 `duplicate_month`; 422 `future_month`, `month_too_old` (before 2000-01); validated `YYYY-MM` |
| GET | `/bills` | newest first, user-scoped |
| GET | `/bills/calculate?units=250` | bill estimate with slab breakdown for any units; nothing is saved |
| PATCH / DELETE | `/bills/{id}` | edit month, units or amount / remove (204); 404 `bill_not_found`; keeps forecast feedback in step |
| POST | `/bills/{id}/actual` | updates bill + links to prediction feedback |
| GET | `/meters` | user's meters, oldest first |
| POST | `/meters` | 201; 409 `duplicate_meter_number` |
| GET / PATCH / DELETE | `/meters/{id}` | 404 `meter_not_found` for other users' meters; DELETE removes its readings (204) |
| GET | `/meters/{id}/readings` | oldest first |
| POST | `/meters/{id}/readings` | 201; 422 `reading_decreased`, `reading_exceeds_later`, `reading_in_future` |
| PATCH / DELETE | `/meters/{id}/readings/{reading_id}` | edit value or date (same 422 codes as POST) / remove (204); 404 `reading_not_found` |
| GET | `/predictions/next-month` | 422 `insufficient_history` when < 6 bills; 503 `model_unavailable` |
| GET | `/predictions/history` | actual and predicted units per month, oldest first; optional `?months=12`; past months without a saved forecast are calculated and marked `is_backfilled` |
| GET | `/anomalies` | active alerts; recomputed per request; preserves `explained` status; shared model from the 4th month, personal model from 8 months |
| GET | `/anomalies/history` | active and past alerts; `resolved_at` is null while active |
| PATCH | `/anomalies/{id}` | `{"status": "explained" \| "unexplained"}` |
| GET | `/model-info` | deployed versions and metrics |
| GET | `/health` | root path (outside `/api/v1`); status `ok` or `degraded` |

## Docker

```bash
docker build -t meterguard-backend .
docker run --rm -p 7860:7860 -e JWT_SECRET=change-me meterguard-backend
```

The image listens on `$PORT` (default `7860`, the port Hugging Face Spaces
expects) and includes `app/`, `ml/`, `artifacts/` and `tariff.json`.

## CI/CD in this repository

- `backend-ci.yml` — runs `pytest` on pushes/PRs touching this repo.
- `cml.yml` — Continuous ML: weekly (Monday 03:00 UTC) and manual dispatch;
  retrains, applies the promotion gate and commits promoted artifacts. It does
  not deploy them; pull the branch and restart the backend to use a new model.
- `deploy.yml` — **cloud deployment is switched off for now.** Nothing starts it
  automatically; it runs only by hand from the Actions tab. When run, it builds `Dockerfile`, pushes
  `ghcr.io/<owner>/<repo>:latest` and `:<sha>` to GHCR, uploads this repo to the
  Hugging Face Docker Space and smoke-tests `https://<space>.hf.space/health`.

GitHub Actions secrets, none needed while working locally: `HF_TOKEN`,
`HF_SPACE_ID`, `DATABASE_URL` and `JWT_SECRET` for `deploy.yml`. `cml.yml` also
uses `DATABASE_URL` to add real bills to the training data; without it, it trains
on synthetic data only.

The CML workflow pushes to the default branch, so allow GitHub Actions to push
if branch protection is enabled.
