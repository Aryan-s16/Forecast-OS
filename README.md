# ForecastOS

[![ForecastOS CI](https://github.com/Aryan-s16/Forecast-OS/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Aryan-s16/Forecast-OS/actions/workflows/ci.yml)

**ForecastOS is a local-first, evidence-led decision platform for marketing teams.** It turns uploaded campaign exports into traceable warehouse records, calibrated revenue forecasts, constrained budget recommendations, grounded executive briefs, and reviewable board artifacts.

The project is designed to make the *lineage* of a recommendation as visible as the recommendation itself: every decision surface links back to a source snapshot, model run, uncertainty record, and human review.

> [!IMPORTANT]
> ForecastOS is currently a local development platform. It never changes an advertising-platform budget. Connector contracts, production identity, managed secrets, SMTP delivery, causal attribution, and automated anomaly detection require further production integration.

## Hackathon scoring entry point

The repository includes a standalone, offline prediction path for the AIgnition automated evaluator. It is separate from the full Docker application and is designed for the required clone → install → replace `data/` → run → score sequence.

```bash
python3 -m pip install -r requirements.txt
./run.sh ./data ./pickle/model.pkl ./output/predictions.csv
```

- **Python:** 3.11 or newer. The committed artifact is a standard-library pickle and the runner has no third-party runtime dependencies or network calls.
- **Input:** every `.csv` found in the supplied data directory; filenames are never hardcoded. Common marketing headers such as `Date`, `Campaign Name`, `Cost`, `Conversion Value`, `channel`, and `campaign group` are normalized automatically.
- **Model:** the pre-trained [`pickle/model.pkl`](pickle/model.pkl) loads during inference only; `run.sh` never retrains it.
- **Output:** a fresh CSV at the requested output path with row-level revenue and ROAS p05/p50/p95 forecasts plus channel/campaign identifiers.

Read [SUBMISSION.md](SUBMISSION.md) for the automated-scoring checklist, exact output columns, and clean-clone verification command. The accompanying [technical brief](docs/HACKATHON_TECHNICAL_BRIEF.md) and [demo workflow](docs/HACKATHON_DEMO_WORKFLOW.md) cover the remaining hackathon deliverables.

## Contents

- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [End-to-end walkthrough](#end-to-end-walkthrough)
- [Routes and capabilities](#routes-and-capabilities)
- [Data, forecasting, and optimization](#data-forecasting-and-optimization)
- [Configuration](#configuration)
- [Development and testing](#development-and-testing)
- [Security and operational notes](#security-and-operational-notes)
- [Repository layout](#repository-layout)
- [Project status](#project-status)

## What it does

| Area | Included capability |
| --- | --- |
| Data foundation | CSV ingestion, provider detection, canonicalization, validation findings, quality scoring, exact duplicate detection, checksum-backed provenance, and persisted warehouse records. |
| Forecasting | Versioned daily-revenue models, time-series backtesting, model leaderboard, stored feature/model metadata, driver summaries, and calibrated p05–p95 prediction intervals. |
| Budget optimization | Deterministic, nonlinear response-curve allocation with budget, minimum, maximum, exact-lock, and pacing constraints; marginal return and sensitivity views. |
| Decision intelligence | Evidence-bounded Finance, Growth, Risk, and Marketing briefs; a deterministic offline provider works without an API key. |
| Executive workflow | Frozen decision records, transparent health scoring, scenario replay, human-review capture, and board PDF/PowerPoint generation. |
| Governance | Workspace roles, scoped/revocable hashed API keys, audit events, schedules, notification intent, model registry metadata, and operational monitoring. |
| Product quality | Responsive dark/light UI, larger comfortable type, high-contrast light mode, focus states, skip link, reduced-motion behavior, keyboard-friendly dialogs, and interactive D3 evidence charts. |

## Architecture

```mermaid
flowchart LR
  A[CSV campaign exports] --> B[Frontend\nReact + Vinext]
  B --> C[FastAPI service]
  C --> D[(PostgreSQL\nprovenance, runs, decisions)]
  C --> E[(Redis)]
  E --> F[Celery worker]
  F --> D
  C --> G[Forecasts, optimization, briefs\nand board artifacts]
  G --> B
```

The Docker Compose stack starts five services: `frontend`, `api`, `worker`, `postgres`, and `redis`. The API applies Alembic migrations automatically at startup.

## Quick start

### Recommended: complete local platform

**Prerequisites:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) running. This route includes the database, worker, imports, training, optimization, briefs, and reports.

```bash
git clone https://github.com/Aryan-s16/Forecast-OS.git
cd Forecast-OS
docker compose up --build
```

Open these local URLs:

| Service | URL |
| --- | --- |
| Application | [http://localhost:3001](http://localhost:3001) |
| Data imports | [http://localhost:3001/data-sources](http://localhost:3001/data-sources) |
| API health | [http://localhost:8000/healthz](http://localhost:8000/healthz) |
| Interactive API docs | [http://localhost:8000/docs](http://localhost:8000/docs) |

Stop the stack with `Ctrl+C`. To stop it from another terminal while retaining the local database and raw-upload volumes, run:

```bash
docker compose down
```

### Frontend-only UI development

Use this when you only need the navigation and presentational UI. API-backed workflows require the full Docker stack above.

```bash
nvm use
npm ci
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). The project requires Node.js 22 or newer; `.nvmrc` selects the expected runtime.

## End-to-end walkthrough

Use the supplied sample files to verify the entire decision workflow.

1. Start the [complete local platform](#recommended-complete-local-platform).
2. Visit **Data sources** and import `examples/forecast-training-sample.csv`.
3. Wait for the import job to complete, then inspect column mapping, validation findings, quality score, source checksum, and normalized rows.
4. Open **Forecast Studio**, select the new source, keep the 30-day horizon, and choose **Train forecast model**.
5. Review the retained forecast, backtest leaderboard, selected model, drivers, confidence score, interval coverage, forecast fan, and simulated distribution.
6. For optimization, repeat the import/training flow with `examples/budget-optimization-sample.csv` (it contains three campaign groups).
7. Open **Budget Optimization**, select the calibrated forecast, optionally add channel limits, then choose **Create allocation recommendation**.
8. Inspect response curves, the recommended allocation, uncertainty-adjusted revenue range, and sensitivity cases. Approve locally and export the approved CSV if desired.
9. Open **Insights**, select the completed optimization, and create a grounded brief using the default **Local deterministic policy**. Every recommendation is limited to retained evidence IDs.
10. Open **Reports**, create a decision record, save an exact sensitivity case in the Scenario Time Machine, add a human review note, and generate the board PDF and PowerPoint artifact.

## Routes and capabilities

| Route | Purpose | Status |
| --- | --- | --- |
| `/dashboard` | Executive overview and decision signals. | Product UI; some dashboard signals remain explicitly labelled demo. |
| `/data-sources` | Import, validate, map, and review source data. | API-backed. |
| `/forecast-studio` | Train and inspect versioned calibrated forecasts. | API-backed. |
| `/budget-simulator` | Create, constrain, approve, and export budget recommendations. | API-backed; local-only approval/export. |
| `/insights` | Create evidence-grounded specialist and supervisor briefs. | API-backed; deterministic provider available offline. |
| `/reports` | Freeze decisions, replay scenarios, record review, and create board artifacts. | API-backed. |
| `/settings` | Manage local workspace governance and operational visibility. | API-backed; external identity/delivery intentionally disabled. |
| `/scenario-lab` | Explore the scenario workflow. | Links to persisted replay; local demo controls remain labelled. |
| `/risk-center` | Explain the risk framework. | Roadmap/demo until data-backed anomaly signals are implemented. |

## Data, forecasting, and optimization

### Supported imports

ForecastOS accepts a CSV with a `date` (or equivalent) column and at least one supported metric: spend, impressions, clicks, conversions, or revenue. It recognizes common aliases such as `cost`, `campaign name`, and `conversion value`, and detects Google Ads, Meta Ads, Microsoft Ads, GA4, Shopify, and generic exports.

During ingestion it parses dates, checks timezones, groups campaigns, records missing-value handling, detects exact duplicates, and produces a transparent quality score. Raw uploads remain in a local Docker volume and are not exposed through an API download endpoint. Re-importing identical bytes returns the existing source rather than duplicating records.

### Forecast eligibility and outputs

To prevent fabricated models, a source must have a quality score of at least 70, one canonical currency, positive revenue, and at least 42 sufficiently dense daily observations. A completed run retains:

- source snapshot and content fingerprint;
- lag, trend, weekly-seasonality, spend, click, and conversion features;
- time-series results for Elastic Net, Random Forest, and Histogram Gradient Boosting;
- the selected model using lowest RMSE then MAE, plus model/feature versions and drivers; and
- fixed-seed bootstrap/residual simulation with daily p05/p25/p50/p75/p95 intervals, observed interval coverage, confidence components, risk level, and an aggregate scenario distribution.

### Budget optimizer guardrails

Optimization begins only from a completed calibrated forecast and immutable source snapshot. It needs at least two campaign groups (or platforms when campaign groups are absent), 21 positive-spend observations per channel, and a revenue-curve R² of at least 0.15.

The solver fits deterministic saturating response curves. They describe historical association and diminishing returns—not causal incrementality. It uses a deterministic water-fill solution for this separable concave problem, applies budget/limit/lock/pacing constraints to the cent, records a baseline comparison and marginal returns, and provides four sensitivity cases. “Approval” only stores a local review; there is no endpoint that writes to ad platforms.

## Configuration

The Docker stack works out of the box with the offline deterministic intelligence provider. For an optional remote intelligence provider, copy the template and configure only the provider you intend to use:

```bash
cp backend/.env.example backend/.env
```

Export the same `FORECASTOS_*` values before `docker compose up --build`, or configure them through your deployment secret manager. Do not commit `.env` files.

| Variable | Purpose |
| --- | --- |
| `FORECASTOS_INTELLIGENCE_PROVIDER` | `deterministic` by default; select a configured remote provider only when its key is present. |
| `FORECASTOS_OPENAI_API_KEY` / `FORECASTOS_OPENAI_MODEL` | Optional OpenAI provider configuration. |
| `FORECASTOS_GEMINI_API_KEY` / `FORECASTOS_GEMINI_MODEL` | Optional Gemini provider configuration. |
| `FORECASTOS_REPORTING_CURRENCY` | Local reporting currency; defaults to USD. |
| `FORECASTOS_EXCHANGE_RATES_JSON` | Reproducible exchange-rate map for non-USD local imports. Unknown currencies are warned, never invented. |

The development API key is `forecastos-dev-key`, and the seeded development workspace ID is `00000000-0000-0000-0000-000000000002`. They are local-development conveniences only, not production credentials.

## Development and testing

### Frontend

```bash
npm ci
npm run lint
npm run build
npm run test
```

`npm run test` performs a production build and rendered-route checks.

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q tests
```

GitHub Actions runs frontend lint/build/route checks and backend tests on pull requests and on `main`.

## Security and operational notes

- Workspace API keys are shown once, stored only as SHA-256 hashes, scoped by role, and revocable.
- The production API refuses to start without a unique 32+ character API key and explicit HTTPS CORS origins.
- External identity, SMTP report delivery, and live advertising connectors are disabled until verified provider configuration exists.
- Back up PostgreSQL and raw-upload storage together; test restores before production use.
- Review model registry/evaluation metadata, quality changes, failed jobs, and frozen decision lineage before making material decisions.

Read the [operational runbook](docs/OPERATIONS.md) before any production deployment. It covers security gates, monitoring, retention, backup/recovery, and incident response.

## Repository layout

```text
app/                 Route shells, global styles, and UI theme layers
components/          React workspaces, evidence charts, and interaction components
backend/             FastAPI service, Alembic migrations, training, and task logic
worker/              Worker entry point
examples/            Safe CSVs for the end-to-end walkthrough
docs/                Production and operational guidance
tests/               Rendered-route checks
.github/workflows/   Continuous-integration workflow
compose.yaml         Full local platform definition
```

Useful companion documents:

- [Implementation plan](IMPLEMENTATION_PLAN.md)
- [Feature audit](FEATURE_AUDIT.md)
- [Backend notes](backend/README.md)
- [Operational runbook](docs/OPERATIONS.md)

## Project status

The core import → forecasting → optimization → intelligence → executive-decision flow is implemented locally through the governance layer. The following are intentionally out of scope or incomplete for a public production launch:

- OAuth synchronization with Google Ads, Meta Ads, Microsoft Ads, GA4, and Shopify;
- verified identity provider integration and multi-organization administration;
- managed secret storage, SMTP delivery, and deployment-specific infrastructure controls;
- causal experiments, live incrementality measurement, and data-backed anomaly detection; and
- deployment, observability, and security controls tailored to a specific production environment.

These boundaries are deliberate. ForecastOS exposes them in the UI and documentation rather than presenting roadmap or local-demo functionality as a live operational capability.
