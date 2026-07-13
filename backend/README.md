# ForecastOS API — Phases 2–8

The ForecastOS backend establishes the durable service boundary, Phase 3 canonical marketing warehouse, Phase 4 reproducible daily-revenue forecast engine, Phase 5 calibrated uncertainty layer, Phase 6 traceable budget optimization, Phase 7 evidence-grounded intelligence workflow, and Phase 8 reviewed executive decision records. It uses a seeded development organization/workspace, PostgreSQL, Redis/Celery, Alembic migrations, typed OpenAPI schemas, audit logs, request IDs, workspace-scoped access, rate limits, and idempotent requests.

## Development workspace

For local development only:

- API key: `forecastos-dev-key`
- Workspace: `00000000-0000-0000-0000-000000000002`

Every `/api/v1/*` request needs both headers:

```text
X-API-Key: forecastos-dev-key
X-Workspace-ID: 00000000-0000-0000-0000-000000000002
```

## API surface

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/healthz` | Liveness check |
| `GET` | `/readyz` | Database readiness check |
| `POST` | `/api/v1/upload` | Create an idempotent CSV upload job |
| `GET` | `/api/v1/jobs/{job_id}` | Read a workspace-scoped job |
| `GET` | `/api/v1/connectors` | List CSV and credential-gated provider connector contracts |
| `GET` | `/api/v1/data-sources` | List source provenance and import-quality summaries |
| `GET` | `/api/v1/data-sources/{source_id}` | Read a source profile, mapping, and validation summary |
| `GET` | `/api/v1/data-sources/{source_id}/validation` | Read paginated row-level validation findings |
| `GET` | `/api/v1/warehouse/metrics` | Read paginated canonical marketing records, with source/date/platform filters |
| `POST` | `/api/v1/forecast/runs` | Create an idempotent, versioned forecast-training job |
| `GET` | `/api/v1/forecast/runs` | List workspace-scoped forecast runs and scorecards |
| `GET` | `/api/v1/forecast/runs/{run_id}` | Read a single forecast run |
| `GET` | `/api/v1/forecast` | Read a completed persisted Phase 5 calibrated forecast (`run_id` optional) |
| `POST` | `/api/v1/simulate` | Run the explicitly labelled Phase 2 baseline scenario simulation |
| `GET` | `/api/v1/optimization/preflight` | Validate a completed calibrated forecast and list eligible channels/curve evidence |
| `POST` | `/api/v1/optimization/runs` | Create an idempotent, versioned constrained-optimization job |
| `GET` | `/api/v1/optimization/runs` | List workspace-scoped optimization runs |
| `GET` | `/api/v1/optimization/runs/{optimization_run_id}` | Read a persisted recommendation, evidence, and solver record |
| `POST` | `/api/v1/optimization/runs/{optimization_run_id}/approve` | Record local review approval; requires `Idempotency-Key` |
| `GET` | `/api/v1/optimization/runs/{optimization_run_id}/export` | Export approved allocation as CSV; no external platform action |
| `GET` | `/api/v1/intelligence/preflight` | Validate linked Phase 5/6 evidence and return the frozen evidence preview |
| `POST` | `/api/v1/intelligence/runs` | Create an idempotent evidence-grounded intelligence job |
| `GET` | `/api/v1/intelligence/runs` | List persisted intelligence briefs |
| `GET` | `/api/v1/intelligence/runs/{intelligence_run_id}` | Read a brief, exact evidence bundle, specialist/supervisor outputs, and feedback |
| `POST` | `/api/v1/intelligence/runs/{intelligence_run_id}/feedback` | Store human review feedback; requires `Idempotency-Key` |
| `POST` | `/api/v1/executive/records` | Freeze a completed intelligence brief into a transparent executive decision record; requires `Idempotency-Key` |
| `GET` | `/api/v1/executive/records` | List workspace-scoped executive decision records |
| `GET` | `/api/v1/executive/records/{decision_record_id}` | Read health score, opportunity radar, explainability, assumptions, scenarios, review, and reports |
| `GET` | `/api/v1/executive/records/{decision_record_id}/replay` | Read the retained decision package without substituting current data |
| `POST` | `/api/v1/executive/records/{decision_record_id}/scenarios` | Save an exact recorded Phase 6 sensitivity case; requires `Idempotency-Key` |
| `POST` | `/api/v1/executive/records/{decision_record_id}/ask` | Ask a deterministic, evidence-bound question; requires `Idempotency-Key` |
| `POST` | `/api/v1/executive/records/{decision_record_id}/review` | Record human review before board artifacts; requires `Idempotency-Key` |
| `POST` | `/api/v1/executive/records/{decision_record_id}/reports` | Generate a reviewed board-report manifest; requires `Idempotency-Key` |
| `GET` | `/api/v1/executive/reports/{board_report_id}/download?format=pdf|pptx` | Download a reviewed board artifact derived from its frozen manifest |
| `GET` | `/api/v1/risks` | Read baseline risk signals |
| `GET` | `/api/v1/insights` | Read baseline insight records |
| `GET` | `/api/v1/reports` | List report records |

## CSV ingestion contract

`POST /api/v1/upload` accepts CSV only and requires `Idempotency-Key`. A file is checksumed before it is stored; the same bytes in the same workspace return the original source/job rather than creating a duplicate import.

The worker performs source detection, column mapping, validation, date/timezone handling, optional configured currency conversion, campaign grouping, missing-value decisions, exact canonical duplicate detection, and canonical daily-row creation. It stores:

- raw-file provenance: name, MIME type, byte size, SHA-256, private storage key, source profile, and transformation/schema version;
- validation findings: row, field, severity, code, message, and data-quality decision; and
- canonical facts: spend, impressions, clicks, conversions, revenue, campaign, platform, currency, timezone, attribution date, source row, raw-row hash, and transformation version.

`FORECASTOS_REPORTING_CURRENCY` and `FORECASTOS_EXCHANGE_RATES_JSON` provide reproducible local reference rates. Without a configured rate, the source currency is preserved and the import records a warning.

## Forecast and uncertainty contract

`POST /api/v1/forecast/runs` requires an `Idempotency-Key`, one or more selected source IDs, and a 7–90 day horizon. A source must be completed, quality-scored at least 70, contain a single canonical currency and positive revenue, and provide at least 42 sufficiently dense daily observations. The job creates a content-fingerprinted `DataSnapshot`, engineers deterministic lag/trend/seasonality/marketing features, validates Elastic Net, Random Forest, and Histogram Gradient Boosting with expanding time-series folds, and persists:

- candidate MAE, RMSE, MAPE, and bias scorecards;
- the selected model using lowest RMSE then MAE, its serialized fitted artifact, version, and driver ranking; and
- daily p05, p25, p50, p75, and p95 forecast points and run assumptions for later replay;
- 5,000 deterministic simulation paths that combine a 32-model case-bootstrap parameter ensemble with moving blocks of out-of-sample residuals; and
- observed 50%/90% residual interval coverage, confidence-score components, risk level, and aggregate cumulative-revenue distribution.

`GET /api/v1/forecast?run_id=...` only returns a completed calibrated run and identifies its source as `phase_5_calibrated`. A point-only Phase 4 run returns an actionable retraining message rather than fabricated bands. `POST /api/v1/simulate` remains separate and identifies itself as `phase_2_baseline`. The intervals communicate model uncertainty; causal attribution and intervention scenarios are not implied by this output.

## Budget-optimization contract

`GET /api/v1/optimization/preflight?forecast_run_id=...` accepts only a completed Phase 5 run with an immutable snapshot and at least two eligible channels. An eligible channel has at least 21 positive-spend daily observations and revenue-curve R² >= 0.15 after canonical grouping by `campaign_group` (or by `platform` when uncategorized). The response exposes the exact channel names, historical horizon spend/share/ROAS, response-curve fit quality, suggested horizon budget, currency, and assumptions so callers do not guess constraint keys.

`POST /api/v1/optimization/runs` requires `Idempotency-Key`, a calibrated `forecast_run_id`, `total_budget`, objective (`revenue`, `roas`, or `profit`), optional proportional `pacing_limit_pct`, and per-channel optional `min_budget`, `max_budget`, or `locked_budget`. The async job learns deterministic saturating response curves, uses an exact separable-concave water-fill solve, and persists the input forecast/snapshot links, constraints, baseline allocation, curves and fit quality, allocation, marginal returns, projected revenue/ROAS/media contribution/CAC/conversions, Phase 5-scaled p05/p50/p95 range, sensitivity cases, solver rationale, and assumptions.

The response intentionally distinguishes historical response association from causal lift. With a fixed total budget, revenue, ROAS, and media-contribution objectives share the same allocation optimum; the requested objective remains on the audit record. Linear programming is not used because the response curves are nonlinear, and Bayesian/Optuna searches are not used because the constrained objective is analytically solvable without stochastic search variance.

Approval and export are local workflow states only. `POST .../approve` never invokes a provider API; CSV export requires completed local approval and also never changes an external platform budget. The retired `/api/v1/optimize` endpoint returns `410 Gone` so Phase 2 demo output cannot be confused with the persisted optimizer.

## Intelligence contract

`GET /api/v1/intelligence/preflight` and `POST /api/v1/intelligence/runs` require a completed calibrated forecast and a completed optimization that share the same immutable snapshot. The job freezes forecast/model/uncertainty/risk, allocation and response-curve results, snapshot provenance, and source-quality records into one evidence bundle. Four specialists (Finance, Growth, Risk, Marketing) and a supervisor output structured recommendations that must cite IDs from that bundle; unknown citations fail validation.

`FORECASTOS_INTELLIGENCE_PROVIDER=deterministic` is the default and performs the full local policy without contacting an external service. `openai` requires `FORECASTOS_OPENAI_API_KEY` (optionally `FORECASTOS_OPENAI_MODEL`), and `gemini` requires `FORECASTOS_GEMINI_API_KEY` (optionally `FORECASTOS_GEMINI_MODEL`). For a direct backend run, place values in `backend/.env`; for Docker, export the same variables before starting Compose. Remote providers are contacted only when explicitly selected. The stored run retains provider, model, prompt version, exact evidence bundle, specialist outputs, supervisor output, feedback, job link, and error state for replayable review.

## Executive decision contract

`POST /api/v1/executive/records` accepts only a completed Phase 7 intelligence run whose completed Phase 5 forecast, Phase 6 optimization, and immutable snapshot all still match. It freezes the full decision package, creates a transparent Marketing Health Score (source quality 30%, forecast confidence 30%, observed 90% interval coverage 20%, optimization review 10%, brief feedback 10%), renders opportunities with guardrails, preserves model/explainability/performance details, and exposes the complete assumptions panel.

Saved scenarios accept only exact stored Phase 6 −20%, −10%, +10%, or +20% sensitivity cases, never a fabricated custom outcome. Replay and question answers are deterministic reads from the frozen package only. A local human review note is required before board artifacts can be generated. The PDF and PowerPoint downloads identify their data date, model version, confidence/risk context, assumptions, recommendation plan, review state, and evidence IDs. They do not trigger a provider action.

## Run

Use `docker compose up --build` from the project root for the complete local platform, or follow the root README to use the Python virtual environment and run tests directly.
