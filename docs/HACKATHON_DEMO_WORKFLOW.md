# ForecastOS Hackathon Demo Workflow

This is a concise 6-8 minute product demonstration. It maps directly to the requested ingestion, forecasting, budget simulation, and AI-insight flow.

## Before the demo

```bash
docker compose up --build
```

Open [http://localhost:3001](http://localhost:3001). Keep `examples/forecast-training-sample.csv` and `examples/budget-optimization-sample.csv` available for upload.

## Suggested walkthrough

1. **Data ingestion (1 minute).** Open **Data sources** and upload `forecast-training-sample.csv`. Show column mapping, validation findings, quality score, checksum provenance, and normalized warehouse rows.
2. **Probabilistic forecast (2 minutes).** Open **Forecast Studio**, select the imported source, choose a 30-day horizon, and train. Show the model leaderboard, selected model, drivers, p05-p95 forecast fan, observed coverage, and simulated cumulative distribution.
3. **Channel budget planning (2 minutes).** Upload and train from `budget-optimization-sample.csv`, then open **Budget Optimization**. Add an optional channel constraint, create a recommendation, and show response curves, allocation movement, marginal return, and sensitivity cases.
4. **AI-assisted interpretation (1 minute).** Open **Insights**, use **Local deterministic policy**, and create a grounded brief. Show that Finance, Growth, Risk, Marketing, and the supervisor cite retained evidence IDs rather than unsupported claims.
5. **Decision record (1-2 minutes).** Open **Reports**, create a decision record, save an exact sensitivity scenario, record a human review, and generate the board PDF/PowerPoint. Emphasize frozen lineage and the fact that no live ad budget is changed.

## Close with the evaluator contract

For the automated scoring sequence, show the separate reproducible command:

```bash
./run.sh ./data ./pickle/model.pkl ./output/predictions.csv
```

It reads whatever CSV files are supplied in `data/`, loads the committed model, and writes fresh probabilistic revenue/ROAS predictions without Docker, prompts, or network access.
