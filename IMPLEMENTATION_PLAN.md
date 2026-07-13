# ForecastOS Implementation Plan

## Delivery principles

- Build vertical, testable slices: UI contracts first, then APIs, data, models, optimization, and AI features.
- Keep forecasts and recommendations traceable to stored inputs, model versions, and assumptions.
- Do not connect a user’s marketing data until authentication, validation, encryption, and audit controls are in place.
- Treat Phase 1’s data as explicitly local demo state. Real data begins in Phases 2–4.

## Phase 1 — Application foundation (current sprint)

### Objective

Convert the prototype into a maintainable Next App Router application with separate routes, a shared application shell, reusable UI primitives, and a single client-side forecast workspace state.

### Work breakdown

1. Create route-group architecture for the authenticated product surface.
2. Add public `/` entry page and product routes for `/dashboard`, `/forecast-studio`, `/budget-simulator`, `/scenario-lab`, `/risk-center`, `/insights`, `/reports`, `/settings`, and `/data-sources`.
3. Extract the sidebar, top bar, page headers, cards, KPI tiles, modal, chart treatment, and empty/notice states into reusable components.
4. Add a theme provider and persist the user’s local theme choice.
5. Add a forecast-workspace provider that owns scenario, editable channel allocations, derived revenue/ROAS/profit/confidence values, and local notices.
6. Make each route a real screen with a focused first-version workflow rather than a nav highlight over identical content.
7. Replace obsolete starter tests with tests that assert the ForecastOS page metadata and route shell.

### Acceptance criteria

- Every required Phase 1 URL resolves and has distinct content.
- The sidebar remains shared across product routes and indicates the current route.
- Scenario and allocation adjustments update shared derived values across relevant screens.
- Theme choice is usable across routes and persists on the same device.
- The app builds, lints, and has tests that describe the actual product instead of the starter skeleton.

## Phase 2 — Backend platform

### Objective

Introduce a service boundary and durable data foundation.

### Work breakdown

1. Create a separate `backend/` FastAPI service with configuration, structured logging, health checks, and test setup.
2. Create SQLAlchemy models, Alembic migrations, PostgreSQL configuration, Redis, Celery workers, and Docker Compose for local development.
3. Define versioned Pydantic request/response schemas and an OpenAPI contract consumed by the frontend.
4. Implement authenticated organization/workspace scoping before creating data-bearing endpoints.
5. Implement initial REST endpoints: upload job creation, forecast read, simulation, optimization, risks, reports, and insights.
6. Add job status, errors, idempotency, pagination, rate limits, and structured audit records.

### Acceptance criteria

- One-command local stack starts API, Postgres, Redis, worker, and frontend.
- Endpoints are documented, scoped to an organization, and integration-tested.
- Long-running work runs in a job queue rather than a request thread.

## Phase 3 — Data engine and connectors (complete)

### Objective

Transform raw platform exports and connector data into a canonical marketing warehouse.

### Work breakdown

1. Define a canonical schema for spend, impressions, clicks, conversions, revenue, campaign, platform, currency, timezone, and attribution date.
2. Implement connector interfaces for Google Ads, Meta Ads, Microsoft Ads, GA4, Shopify, and CSV import.
3. Build an ingestion pipeline: source detection → validator → cleaner → normalizer → feature generator → warehouse.
4. Add date parsing, timezone/currency conversion, campaign mapping/grouping, duplicate detection, missing-value policy, and data quality score.
5. Store raw-file provenance, validation findings, data-quality decisions, and normalized output versions.

### Acceptance criteria

- A supported CSV produces a reviewable source profile, validation report, normalized rows, and data-quality score.
- Re-running an identical import is idempotent.
- All downstream records can be traced to a source and transformation version.

### Delivered implementation

- Versioned `marketing_daily.v1` warehouse tables, source-file provenance, row-level validation findings, and Alembic migration `0002_data_engine`.
- A background CSV pipeline with source detection, common export-column mappings, date/timezone handling, configurable/reproducible currency conversion, campaign grouping, missing-value decisions, exact duplicate prevention, and data-quality scoring.
- Workspace-scoped source, validation, warehouse, and connector APIs plus a live Data Sources UI with import history and source review.
- CSV as the active connector. Google Ads, Meta Ads, Microsoft Ads, GA4, and Shopify have explicit credential-gated connector contracts; live OAuth sync must wait for authorized workspace credentials.

## Phase 4 — Forecast engine (complete)

### Objective

Provide reproducible revenue forecasts based on validated historical data.

### Work breakdown

1. Build feature engineering for lags, rolling windows, trend, weekly seasonality, spend, clicks, and conversions.
2. Implement deterministic candidate models appropriate to the local runtime: ElasticNet, Random Forest, and Histogram Gradient Boosting; retain a truthful extension boundary for additional provider-specific libraries.
3. Use time-series cross-validation and record MAE, RMSE, MAPE, and bias metrics.
4. Add a model leaderboard, feature importance/explainability, model artifact storage, and a selected-model policy.
5. Version every training run, data snapshot, featureset, model, and forecast.

### Acceptance criteria

- A forecast request returns a model version, forecast horizon, forecast series, evaluation metrics, and top drivers.
- The same data snapshot and settings reproduce the same forecast.

### Delivered implementation

- `0003_forecast_engine` adds versioned snapshots, forecast runs, binary fitted artifacts, and persisted daily forecast points.
- Training accepts only qualified canonical data (quality score >=70, one currency, positive revenue, at least 42 sufficiently dense daily records) and fails with an actionable error rather than producing a synthetic forecast.
- `revenue_daily.v1` features include trend, day-of-week seasonality, revenue lags/rolling windows, and lagged/rolling spend, clicks, and conversions.
- Elastic Net, Random Forest, and Histogram Gradient Boosting are trained and scored with expanding time-series splits. The lowest-RMSE model (MAE tie-break) is stored with candidate metrics, top drivers, assumptions, snapshot fingerprint, and serialized artifact.
- Workspace-scoped forecast-run APIs and a live Forecast Studio provide source selection, training, persisted forecast totals/points, leaderboard, drivers, and run replay. The sample CSV supports an end-to-end local verification path.
- Holiday features, cohort modeling, causal attribution, and provider-specific model libraries are deliberately not misrepresented; calibrated intervals are delivered in Phase 5.

## Phase 5 — Uncertainty engine (complete)

### Objective

Make forecast uncertainty explicit and usable for decisions.

### Work breakdown

1. Generate 5,000+ simulation paths with calibrated residual/parameter uncertainty.
2. Add bootstrap and quantile prediction intervals where model families support them.
3. Persist the 5th, 25th, 50th, 75th, and 95th percentile output.
4. Derive confidence/risk measures, interval coverage diagnostics, and scenario distributions.
5. Render confidence bands, distribution views, and clear assumption copy in the frontend.

### Acceptance criteria

- Every forecast response includes the required percentile bands and an explainable confidence score.
- Backtests demonstrate measured interval coverage.

### Delivered implementation

- `0004_uncertainty_engine` persists an uncertainty version, simulation count, confidence/risk fields, calibration diagnostics, aggregate scenario distribution, and daily p05/p25/p50/p75/p95 revenue bands.
- Each forecast-training run creates exactly 5,000 fixed-seed paths. A 32-model case-bootstrap ensemble captures fitted-model parameter uncertainty; moving seven-day blocks of out-of-sample residuals capture forecast-error uncertainty without retaining raw simulation paths.
- The engine stores observed central 50% and 90% residual coverage, residual sample size, interval width, seed, confidence-score components, downside exposure, and simulated cumulative-revenue histogram.
- Forecast responses return only calibrated Phase 5 runs. Point-only Phase 4 runs remain traceable in history and return a clear retraining message rather than fabricated intervals.
- Forecast Studio renders the confidence score, risk, coverage diagnostics, daily p05–p95 bands, cumulative percentile outcomes, and the aggregate path distribution with explicit uncertainty assumptions.

## Phase 6 — Budget optimization (complete)

### Objective

Recommend constrained, explainable channel allocation choices.

### Work breakdown

1. Estimate channel response curves and marginal return curves from historical data.
2. Model practical constraints: total budget, min/max per channel, locked campaigns, pacing, and business goal.
3. Compare linear programming, Bayesian optimization, and Optuna-backed search for each problem shape.
4. Return an allocation, projected revenue/ROAS/profit/CAC, marginal gains, and sensitivity analysis.
5. Add approval/apply/export workflows; never write to ad platforms without explicit confirmation.

### Acceptance criteria

- Optimizations are repeatable, constrained, explainable, and compared against the baseline allocation.

### Delivered implementation

- `0005_budget_optimization` adds versioned, workspace-scoped optimization runs with forecast/snapshot provenance, job linkage, complete constraint configuration, response curves, recommendation/sensitivity outputs, solver metadata, local approval state, and error timestamps.
- Optimization requires a completed Phase 5 calibrated forecast. It learns empirical saturating spend-to-revenue and spend-to-conversion curves from canonical daily campaign-group facts (falling back to platform for uncategorized records), requiring at least two channels with 21 positive-spend days and revenue-curve R² >= 0.15 each.
- The deterministic separable-concave water-fill solver applies total budget, per-channel minimum/maximum, exact lock, and proportional pacing limits to cents. Fixed-total revenue, ROAS, and media-contribution goals are correctly recorded as equivalent under this response shape rather than presented as three different optimizers.
- Each completed run records baseline and recommended budgets, projected revenue/ROAS/media contribution/CAC/conversions, channel marginal returns, response-curve fit quality, Phase 5 p05/p50/p95-transferred revenue range, and −20%/−10%/+10%/+20% sensitivity cases. The decision record explains why nonlinear curves exclude linear programming and why deterministic water-fill makes stochastic Bayesian/Optuna search unnecessary here.
- The Budget Optimization UI is API-backed: it selects eligible calibrated forecasts, exposes preflight channels, accepts constraints, renders persisted evidence/results, records local approval, and exports an approved CSV. No provider budget can be changed by these APIs.

## Phase 7 — Multi-agent intelligence

### Objective

Generate grounded executive recommendations from the forecast and optimization evidence.

### Work breakdown

1. Define structured inputs and output schemas for Finance, Growth, Risk, and Marketing Strategist agents.
2. Ground each agent in retrieved forecast, data-quality, risk, and optimization evidence.
3. Add a Supervisor agent that reconciles conflicts and returns one prioritized plan with citations.
4. Store agent inputs, outputs, prompt versions, evidence references, and human feedback.
5. Add guardrails: no causal claims without evidence, deterministic fallbacks, and provider abstraction for OpenAI/Gemini.

### Acceptance criteria

- Every recommendation links to real source metrics, forecast results, or optimization outputs.
- A recommendation is reproducible from its stored evidence bundle.

### Delivered implementation

- `0006_agent_intelligence` adds workspace-scoped intelligence runs linked to a completed Phase 5 forecast, completed Phase 6 optimization, immutable snapshot, job, provider/model, prompt version, frozen evidence bundle, specialist outputs, supervisor synthesis, feedback, and failure state.
- Preflight rejects mismatched or incomplete forecast/optimization provenance. The evidence bundle captures forecast calibration/model/risk records, optimization results/response curves, snapshot provenance, and source-quality facts.
- Finance, Growth, Risk, and Marketing specialists plus the supervisor return structured recommendations. Citation validation accepts only stored evidence IDs, so unknown grounding fails rather than being presented as a recommendation.
- The deterministic local policy is the default. Optional OpenAI Responses and Gemini structured-output adapters are selected only with explicit configuration; malformed or unavailable remote output fails loudly without an uncited fallback.
- The Insights workspace creates jobs, previews frozen evidence, renders the reconciled plan and specialist views, preserves conflicts, and stores 1–5 rating/review feedback with the exact run.

## Phase 8 — Executive decision layer

### Objective

Turn analysis into board-ready planning artifacts and repeatable decisions.

### Work breakdown

1. Build a Marketing Health Score with transparent component scoring.
2. Implement Opportunity Radar, Forecast Explainability, Assumptions Panel, and Model Performance Dashboard.
3. Add saved experiments, scenario comparison, forecast versioning, Forecast Replay, and Scenario Time Machine.
4. Generate reviewed PDF and PowerPoint board reports from versioned evidence.
5. Add natural-language queries constrained to the user’s workspace evidence.

### Acceptance criteria

- A board report identifies its data date, forecast/model version, assumptions, confidence range, and recommendations.

### Delivered implementation

- `0007_executive_decision_layer` adds workspace-scoped executive decision records, exact-sensitivity saved scenarios, and reviewed board-report manifests. Every record preserves its Phase 7 brief, Phase 5 forecast, Phase 6 optimization, immutable snapshot, data fingerprint, and source-quality lineage.
- The Marketing Health Score exposes five components and weights rather than a black-box value: source quality (30%), forecast confidence (30%), observed 90% interval coverage (20%), optimization review (10%), and recorded brief feedback (10%). It states that the score is decision readiness, not causal proof.
- Opportunity Radar, supervisor prioritization, Forecast Explainability, Assumptions Panel, and Model Performance are read from persisted evidence. Forecast Replay never replaces the retained package with current dashboard or provider data.
- Scenario Time Machine stores only exact −20%, −10%, +10%, or +20% Phase 6 sensitivity cases. Evidence-bound questions use deterministic responses and citations from the selected frozen record only.
- Local human review is required before board artifacts. Generated PDF and PowerPoint downloads retain data date, model version, confidence/risk context, recommendations, assumptions, review, and evidence IDs; neither performs an advertising-platform action.

## Phase 9 — UI and interaction polish

### Objective

Make the data-driven system fast, accessible, and premium without hiding uncertainty.

### Work breakdown

1. Add page transitions, reduced-motion support, loading/error/empty states, and keyboard-friendly flows.
2. Implement D3 visualizations where they add value: Sankey, heatmap, treemap, network graph, and bubble chart.
3. Add responsive detail views, chart tooltips, drill-downs, and shareable state URLs.
4. Performance-test high-cardinality data screens and virtualize large tables.

### Acceptance criteria

- Core flows meet accessibility checks and maintain usable interaction on desktop, tablet, and mobile.

### Delivered implementation

- The workspace now has a skip link, visible focus treatment, semantic main-content target, Escape-to-close board dialog, keyboard route shortcuts, focusable chart points/flows, live status announcements, and a reduced-motion mode that removes non-essential transitions.
- Forecast Studio adds an interactive D3 forecast fan: its stored p05, p50, and p95 values remain inspectable by mouse, focus, and left/right arrow keys. Budget Optimization adds a D3 Sankey allocation flow for stored baseline-to-recommended movement; neither visual makes a causal claim or triggers a platform action.
- Forecast and optimization run links encode the selected persisted run in a shareable URL. Responsive chart tooltips provide exact stored values, and narrow layouts retain horizontal table access rather than collapsing evidence fields.
- Data Sources requests a larger history page and uses a fixed-height virtualized viewport, keeping large import histories responsive while preserving row semantics and review controls.
- A dedicated ForecastOS Open Graph card and host-aware social metadata are included in `public/og.png`; the card reflects the product’s evidence-led decision workflow.

## Phase 10 — Enterprise readiness

### Objective

Support secure multi-organization production use.

### Work breakdown

1. Add authentication, organizations, teams, RBAC, API-key controls, and audit logs.
2. Add notifications, scheduled reports, email delivery, saved forecasts, and version history.
3. Add model registry, monitoring, data/forecast drift detection, and operational dashboards.
4. Add CI/CD, secret management, backups, observability, incident playbooks, and privacy retention policies.

### Acceptance criteria

- The platform is deployable with documented security, observability, recovery, and tenant-isolation controls.

### Delivered implementation

- Workspace members, role-scoped (`viewer`, `editor`, `reviewer`, `admin`) API keys, and audit records are persisted per workspace. API secrets are generated once, stored only as hashes, may expire or be revoked, and enforce read/write/review permissions. The development key is accepted only outside production.
- Settings exposes workspace controls, key lifecycle, audit history, retained notification subscriptions, scheduled-report intent, model registry metadata, and observed operational monitoring. Email delivery is clearly provider-disabled until verified SMTP configuration exists; no notification is falsely represented as sent.
- Completed forecast jobs register the selected model, model/feature versions, evaluation metrics, and calibration metadata. Monitoring identifies latest evidence, source-quality/confidence change, failed jobs, and insufficient history without fabricating outcome drift.
- Production startup rejects an insecure default API key, too-short secret, or non-HTTPS/empty CORS origins. The repository includes CI and a security, backup/recovery, retention, and incident-response runbook in `docs/OPERATIONS.md`.

## Dependency order

Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 5 → Phase 6 → Phase 7 → Phase 8 → Phase 9 → Phase 10.

Phases 9 and 10 can begin their foundations earlier, but the data-driven product features should not be represented as real until their dependencies are complete.
