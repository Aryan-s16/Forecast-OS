# ForecastOS - AIgnition Technical Brief

## Purpose

ForecastOS is an AI-assisted forecasting utility for digital marketing agencies. It converts channel-level CSV exports into traceable source records, probabilistic revenue forecasts, constrained budget recommendations, grounded business interpretation, and reviewable executive artifacts. It treats existing attribution as the source of truth rather than attempting to build a custom attribution model or full media-mix model.

## Architecture

```mermaid
flowchart LR
  A[CSV channel exports] --> B[Validation and canonicalization]
  B --> C[(PostgreSQL provenance store)]
  C --> D[Forecast training and calibration]
  D --> E[Budget response curves and constraints]
  E --> F[Evidence-bounded AI brief]
  F --> G[Executive decision record and board artifacts]
  H[Hackathon evaluator data/] --> I[run.sh]
  I --> J[pickle/model.pkl]
  J --> K[output/predictions.csv]
```

- **Frontend:** React 19, Vinext/Vite, D3 evidence charts, responsive accessible dashboard.
- **Backend:** FastAPI, SQLAlchemy/Alembic, PostgreSQL, Redis, Celery.
- **Full-product forecasting:** Elastic Net, Random Forest, and Histogram Gradient Boosting compared with time-series validation; the selected model is persisted with feature/model version, source snapshot, drivers, and calibration metadata.
- **Hackathon runner:** a portable standard-library model exists only to meet the evaluator's one-command, no-retraining contract. It is independent from Docker and the application database.

## Data preprocessing

The application ingestion path detects common Google Ads, Meta Ads, Microsoft Ads, GA4, Shopify, and generic CSV headers. It normalizes aliases including `Cost`, `Campaign Name`, `Conversion Value`, and `campaign group`; validates dates and timezones; records missing-value decisions; detects exact duplicate files; and records source-row hash, source checksum, transformation version, and a transparent quality score.

For forecasting, daily data is aggregated to revenue, spend, clicks, and conversions. The full product requires a source quality score of at least 70, one canonical currency, positive revenue, and at least 42 sufficiently dense daily observations. The evaluator adapter reads every CSV in its supplied directory, performs the same family of header normalization without filename assumptions, and creates calendar plus media features at runtime.

## Forecasting methodology and uncertainty

The product model compares Elastic Net, Random Forest, and Histogram Gradient Boosting using time-series splits and selects the lowest RMSE, with MAE as a tie-breaker. Features include trend, weekly seasonality, revenue lags/rolling values, and spend/click/conversion lags/rolling values. A fixed-seed bootstrap with moving residual blocks persists daily p05/p25/p50/p75/p95 ranges and records observed 50%/90% interval coverage.

The evaluator pickle is a pre-trained, deterministic regularized log-revenue regression artifact. It uses normalized spend, impressions, clicks, conversions, weekly/monthly seasonality, and shrinkage-adjusted known channel/campaign category effects. Revenue intervals use the retained log-residual dispersion; ROAS is revenue divided by supplied spend, with its retained log dispersion used for p05/p50/p95 ranges. The design makes the evaluator run reproducible while still producing probabilistic forecasts rather than point estimates.

## Budget simulation

The full product fits deterministic saturating response curves for eligible campaign groups and uses a water-fill solver for a separable concave allocation problem. It supports total budget, minimum, maximum, exact lock, and proportional pacing constraints to the cent, and reports marginal return, baseline comparison, revenue/ROAS/contribution/CAC, and four sensitivity cases. The curves represent historical association and diminishing returns; they are not causal lift estimates and no action is sent to an advertising platform.

## AI integration strategy

ForecastOS can generate Finance, Growth, Risk, and Marketing specialist views plus a supervisor brief. The default deterministic local policy works offline. Optional remote providers are opt-in and configured only with workspace-owned credentials. Every generated claim is constrained to stored evidence IDs from a completed forecast, optimization, source snapshot, and source-quality record. Unknown citations fail the run instead of producing unsupported text.

The automated `run.sh` prediction path makes no LLM or network call, by design: the official scoring guide requires offline, non-interactive execution.

## Assumptions and limitations

- Existing attribution is treated as the revenue source of truth.
- Forecast intervals are calibrated from historical residual behavior; they are not a guarantee of future business outcomes.
- Response curves model association, not experimental causal incrementality.
- The committed evaluation artifact uses the documented CSV aliases and may need its output column order changed only if organizers publish a stricter scorer schema not present in the provided brief.
- Live OAuth connectors, production identity, SMTP delivery, managed secrets, and deployment-specific controls remain intentionally outside the local hackathon prototype.
