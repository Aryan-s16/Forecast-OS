"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useForecast } from "./forecast-provider";
import { ForecastFanChart, ShareStateButton } from "./evidence-charts";
import { Card, SectionTitle, StatusBadge } from "./ui";

type Source = {
  id: string;
  source_name: string;
  status: string;
  accepted_rows: number;
  data_quality_score: number | null;
  reporting_currency: string;
};

type Driver = { feature?: string; direction?: string; importance?: number; share?: number; method?: string };
type Candidate = { model?: string; name?: string; status?: string; rmse?: number; mae?: number; mape?: number; bias?: number };
type ScenarioBucket = { lower: number; upper: number; count: number; probability: number };
type Uncertainty = {
  uncertainty_version: string;
  simulation_count: number;
  confidence_score: number;
  risk_level: "low" | "medium" | "high";
  calibration_metrics: Record<string, unknown>;
  scenario_distribution: {
    horizon_revenue: { p05: number; p25: number; p50: number; p75: number; p95: number };
    downside_probability_vs_point_forecast: number;
    downside_exposure_ratio: number;
    histogram: ScenarioBucket[];
  };
};
type ForecastRun = {
  id: string;
  job_id: string | null;
  status: string;
  data_snapshot_id: string | null;
  forecast_horizon_days: number;
  feature_set_version: string;
  selected_model: string | null;
  model_version: string | null;
  candidate_metrics: Candidate[];
  evaluation_metrics: Record<string, number>;
  top_drivers: Driver[];
  assumptions: Record<string, string | number>;
  uncertainty_version: string | null;
  simulation_count: number;
  confidence_score: number | null;
  risk_level: "low" | "medium" | "high" | null;
  uncertainty_metrics: Record<string, unknown>;
  scenario_distribution: Record<string, unknown>;
  error: string | null;
  created_at: string | null;
  completed_at: string | null;
};

type Forecast = {
  run_id: string;
  data_snapshot_id: string;
  model_version: string;
  selected_model: string;
  feature_set_version: string;
  horizon_days: number;
  projected_revenue: number;
  projected_spend: number;
  projected_roas: number;
  projected_profit: number;
  evaluation_metrics: Record<string, number>;
  top_drivers: Driver[];
  assumptions: Record<string, string | number>;
  uncertainty: Uncertainty;
  series: Array<{ date: string; projected_revenue: number; p05_revenue: number; p25_revenue: number; p50_revenue: number; p75_revenue: number; p95_revenue: number }>;
};

const apiUrl = (process.env.NEXT_PUBLIC_FORECASTOS_API_URL || "http://localhost:8000").replace(/\/$/, "");
const apiKey = process.env.NEXT_PUBLIC_FORECASTOS_API_KEY || "forecastos-dev-key";
const workspaceId = process.env.NEXT_PUBLIC_FORECASTOS_WORKSPACE_ID || "00000000-0000-0000-0000-000000000002";

function number(value: number | undefined, digits = 0) {
  return typeof value === "number" && Number.isFinite(value) ? value.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: digits }) : "—";
}

function money(value: number | undefined, currency = "USD") {
  return typeof value === "number" && Number.isFinite(value)
    ? new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(value)
    : "—";
}

function label(value: string | undefined | null) {
  return (value || "Not selected").replaceAll("_", " ");
}

function percentage(value: unknown, digits = 0) {
  return typeof value === "number" && Number.isFinite(value) ? `${(value * 100).toFixed(digits)}%` : "—";
}

export function ModelTrainingPanel() {
  const { announce } = useForecast();
  const [sources, setSources] = useState<Source[]>([]);
  const [runs, setRuns] = useState<ForecastRun[]>([]);
  const [selectedSourceId, setSelectedSourceId] = useState("");
  const [selectedRunId, setSelectedRunId] = useState("");
  const [forecast, setForecast] = useState<Forecast | null>(null);
  const [horizon, setHorizon] = useState(30);
  const [loading, setLoading] = useState(true);
  const [training, setTraining] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const headers = useMemo(() => ({ "X-API-Key": apiKey, "X-Workspace-ID": workspaceId }), []);
  const eligibleSources = useMemo(
    () => sources.filter((source) => ["completed", "completed_with_findings"].includes(source.status) && source.accepted_rows >= 42 && (source.data_quality_score || 0) >= 70),
    [sources],
  );
  const selectedSource = eligibleSources.find((source) => source.id === selectedSourceId);
  const activeRun = runs.find((run) => run.id === selectedRunId) || runs.find((run) => run.status === "completed" && run.simulation_count >= 5_000) || null;
  const currency = selectedSource?.reporting_currency || "USD";

  const loadForecast = useCallback(async (runId: string) => {
    const response = await fetch(`${apiUrl}/api/v1/forecast?run_id=${encodeURIComponent(runId)}`, { headers });
    if (response.status === 409) {
      setForecast(null);
      throw new Error((await response.json().catch(() => ({}))).detail || "This run needs calibrated uncertainty before it can be viewed.");
    }
    if (!response.ok) throw new Error("Could not load the persisted forecast result.");
    setForecast(await response.json());
  }, [headers]);

  const loadData = useCallback(async () => {
    try {
      const [sourceResponse, runResponse] = await Promise.all([
        fetch(`${apiUrl}/api/v1/data-sources?page_size=100`, { headers }),
        fetch(`${apiUrl}/api/v1/forecast/runs?page_size=20`, { headers }),
      ]);
      if (!sourceResponse.ok || !runResponse.ok) throw new Error("ForecastOS API is unavailable.");
      const sourceBody = await sourceResponse.json();
      const runBody = await runResponse.json();
      const nextSources = sourceBody.items || [];
      const nextRuns = runBody.items || [];
      const nextEligible = nextSources.filter((source: Source) => ["completed", "completed_with_findings"].includes(source.status) && source.accepted_rows >= 42 && (source.data_quality_score || 0) >= 70);
      setSources(nextSources);
      setRuns(nextRuns);
      setSelectedSourceId((current) => nextEligible.some((source: Source) => source.id === current) ? current : (nextEligible[0]?.id || ""));
      const calibrated = nextRuns.find((run: ForecastRun) => run.status === "completed" && run.simulation_count >= 5_000);
      const requestedRunId = typeof window === "undefined" ? "" : new URLSearchParams(window.location.search).get("run") || "";
      const requestedRun = nextRuns.find((run: ForecastRun) => run.id === requestedRunId && run.status === "completed" && run.simulation_count >= 5_000);
      const selected = requestedRun || calibrated;
      setSelectedRunId((current) => requestedRun ? requestedRun.id : (nextRuns.some((run: ForecastRun) => run.id === current && run.simulation_count >= 5_000) ? current : (calibrated?.id || "")));
      if (selected) await loadForecast(selected.id);
      else setForecast(null);
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load the forecasting workspace.");
    } finally {
      setLoading(false);
    }
  }, [headers, loadForecast]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadData(), 0);
    return () => window.clearTimeout(timer);
  }, [loadData]);

  async function selectRun(run: ForecastRun) {
    setSelectedRunId(run.id);
    if (run.status !== "completed") {
      setForecast(null);
      return;
    }
    try {
      await loadForecast(run.id);
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load this forecast run.");
    }
  }

  async function pollJob(jobId: string) {
    for (let attempt = 0; attempt < 60; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 700));
      const response = await fetch(`${apiUrl}/api/v1/jobs/${jobId}`, { headers });
      if (!response.ok) throw new Error("Could not read the forecast-training job status.");
      const job = await response.json();
      if (job.status === "completed") return job;
      if (job.status === "failed") throw new Error(job.error || "Forecast training could not be completed.");
    }
    throw new Error("Training is still running. Refresh this page in a moment.");
  }

  async function trainModel() {
    if (!selectedSourceId) return;
    setTraining(true);
    setError(null);
    try {
      const idempotencyKey = typeof crypto.randomUUID === "function" ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;
      const response = await fetch(`${apiUrl}/api/v1/forecast/runs`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json", "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({ source_ids: [selectedSourceId], forecast_horizon_days: horizon }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || "The forecast run could not be started.");
      await pollJob(body.job.id);
      await loadData();
      if (body.run?.id) {
        setSelectedRunId(body.run.id);
        await loadForecast(body.run.id);
      }
      announce("A calibrated forecast has been trained, backtested, and simulated across 5,000 paths.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The forecast run could not be completed.");
    } finally {
      setTraining(false);
    }
  }

  const metrics = forecast?.evaluation_metrics || activeRun?.evaluation_metrics || {};
  const drivers = forecast?.top_drivers || activeRun?.top_drivers || [];
  const assumptions = forecast?.assumptions || activeRun?.assumptions || {};
  const uncertainty = forecast?.uncertainty;
  const calibration = uncertainty?.calibration_metrics || {};
  const distribution = uncertainty?.scenario_distribution;
  const bandScale = forecast ? Math.max(...forecast.series.map((point) => point.p95_revenue), 1) : 1;

  return <>
    <section className="route-grid model-grid">
      <Card className="model-training-card">
        <SectionTitle eyebrow="VERSIONED TRAINING" title="Train a daily-revenue model" trailing={<StatusBadge tone={eligibleSources.length ? "positive" : "warning"}>{eligibleSources.length ? "Data eligible" : "Data required"}</StatusBadge>} />
        <p className="surface-copy">Select one validated source. Training creates an immutable data snapshot, scores each candidate with time-series validation, then simulates 5,000 calibrated revenue paths from bootstrap model and residual uncertainty.</p>
        <div className="model-source-list" aria-label="Eligible data sources">
          {eligibleSources.map((source) => <label className={`model-source-option ${source.id === selectedSourceId ? "selected" : ""}`} key={source.id}><input type="radio" name="forecast-source" checked={source.id === selectedSourceId} onChange={() => setSelectedSourceId(source.id)} /><span><b>{source.source_name}</b><small>{source.accepted_rows.toLocaleString()} accepted daily rows · quality {source.data_quality_score}/100 · {source.reporting_currency}</small></span><i>✓</i></label>)}
          {!eligibleSources.length && <p className="model-empty">Import a CSV with at least 42 dense daily revenue observations and a quality score of 70 or higher. The sample file in <code>examples/forecast-training-sample.csv</code> is ready for local testing.</p>}
        </div>
        <div className="model-controls"><label><span>Forecast horizon</span><select value={horizon} onChange={(event) => setHorizon(Number(event.target.value))} disabled={training}><option value={14}>14 days</option><option value={30}>30 days</option><option value={60}>60 days</option><option value={90}>90 days</option></select></label><button className="model-button" onClick={() => void trainModel()} disabled={!selectedSourceId || training}>{training ? "Training and backtesting…" : "Train forecast model"}</button></div>
        {error && <p className="import-error" role="alert">{error}</p>}
      </Card>
      <Card className="model-proof-card">
        <SectionTitle eyebrow="MODEL CONTRACT" title="What this run records" />
        <div className="model-contract"><span><b>Snapshot</b> Source IDs, date bounds, quality summary, and content fingerprint.</span><span><b>Leaderboard</b> Elastic Net, Random Forest, and Histogram Gradient Boosting scorecards.</span><span><b>Selection</b> Lowest time-series RMSE, then MAE as the tie-breaker.</span><span><b>Uncertainty</b> 5,000 paths, out-of-sample residual coverage, five percentile bands, and risk evidence.</span></div>
        <p className="local-note">The bands describe forecast uncertainty, not a promise. Causal attribution and budget-response experimentation remain later work.</p>
      </Card>
    </section>

    <section className="route-grid model-summary-grid">
      <Card>
        <SectionTitle eyebrow="PERSISTED FORECAST" title={forecast ? `${forecast.horizon_days}-day outlook` : "No trained result selected"} trailing={<StatusBadge tone={forecast ? "positive" : "neutral"}>{forecast ? "Trained data" : loading ? "Loading" : "Awaiting run"}</StatusBadge>} />
        {forecast ? <><div className="model-metrics"><div><span>Median revenue</span><strong>{money(forecast.projected_revenue, currency)}</strong></div><div><span>Projected ROAS</span><strong>{number(forecast.projected_roas, 2)}×</strong></div><div><span>Projected profit</span><strong>{money(forecast.projected_profit, currency)}</strong></div></div><div className="forecast-points">{forecast.series.slice(0, 7).map((point) => <span key={point.date}><small>{new Date(`${point.date}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" })}</small><b>{money(point.p50_revenue, currency)}</b></span>)}</div><p className="local-note">Top-line revenue is the median cumulative path; daily values above are p50 estimates, not dashboard placeholders.</p></> : <p className="surface-copy">Run training from an eligible source to view persisted daily projections, aggregate revenue, spend, ROAS, and profit here.</p>}
      </Card>
      <Card>
        <SectionTitle eyebrow="BACKTEST EVIDENCE" title={activeRun?.selected_model ? `Selected: ${label(activeRun.selected_model)}` : "No model selected"} />
        {activeRun?.selected_model ? <><div className="model-metrics compact"><div><span>RMSE</span><strong>{number(metrics.rmse, 0)}</strong></div><div><span>MAE</span><strong>{number(metrics.mae, 0)}</strong></div><div><span>MAPE</span><strong>{typeof metrics.mape === "number" ? `${number(metrics.mape * 100, 1)}%` : "—"}</strong></div></div><div className="model-identity"><span>Run <b>{activeRun.id.slice(0, 8)}</b></span><span>Snapshot <b>{(forecast?.data_snapshot_id || activeRun.data_snapshot_id || "").slice(0, 8)}</b></span><span>Features <b>{activeRun.feature_set_version}</b></span></div></> : <p className="surface-copy">The winner, backtest metrics, selected snapshot, and model version appear after a successful training run.</p>}
      </Card>
    </section>

    <section className="route-grid uncertainty-grid">
      <Card className="confidence-card">
        <SectionTitle eyebrow="CALIBRATED CONFIDENCE" title={uncertainty ? `${uncertainty.confidence_score}/100 confidence` : "No calibrated run selected"} trailing={<StatusBadge tone={uncertainty?.risk_level === "high" ? "warning" : uncertainty ? "positive" : "neutral"}>{uncertainty ? `${label(uncertainty.risk_level)} risk` : "Awaiting run"}</StatusBadge>} />
        {uncertainty ? <><div className="confidence-score"><strong>{uncertainty.confidence_score}</strong><span>Confidence score</span><small>Based on interval coverage, residual evidence, and interval width.</small></div><div className="uncertainty-stat-grid"><span><b>{uncertainty.simulation_count.toLocaleString()}</b><small>simulated paths</small></span><span><b>{percentage(calibration["observed_central_90_coverage"], 1)}</b><small>observed 90% coverage</small></span><span><b>{number(calibration["residual_sample_count"] as number | undefined)}</b><small>out-of-sample residuals</small></span></div><p className="local-note">Coverage is measured on held-out time-series predictions. It describes calibration quality, while risk reflects the downside spread for this forecast.</p></> : <p className="surface-copy">Train a new Phase 5 run to calculate observed interval coverage, confidence, and risk.</p>}
      </Card>
      <Card>
        <SectionTitle eyebrow="DAILY CONFIDENCE BANDS" title="5th to 95th percentile range" trailing={forecast ? <ShareStateButton state={{ run: activeRun?.id }} /> : undefined} />
        {forecast ? <div className="confidence-band-list">{forecast.series.slice(0, 7).map((point) => { const left = point.p05_revenue / bandScale * 100; const width = Math.max(2, (point.p95_revenue - point.p05_revenue) / bandScale * 100); const median = point.p50_revenue / bandScale * 100; return <div key={point.date}><small>{new Date(`${point.date}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" })}</small><span><i style={{ left: `${left}%`, width: `${width}%` }} /><b style={{ left: `${median}%` }} /></span><em>{money(point.p05_revenue, currency)} – {money(point.p95_revenue, currency)}</em></div>; })}</div> : <p className="surface-copy">Each training run persists daily p05, p25, p50, p75, and p95 revenue estimates.</p>}
      </Card>
    </section>

    {forecast && <Card className="forecast-fan-card"><SectionTitle eyebrow="INTERACTIVE FORECAST FAN" title="Inspect stored uncertainty by day" trailing={<StatusBadge tone="positive">Keyboard ready</StatusBadge>} /><p className="surface-copy">Select or focus a point to inspect the persisted p05, p50, and p95 range. This chart never smooths away the uncertainty retained by the calibrated run.</p><ForecastFanChart series={forecast.series} currency={currency} /></Card>}

    <Card className="scenario-distribution-card">
      <SectionTitle eyebrow="SCENARIO DISTRIBUTION" title="Simulated cumulative revenue outcomes" trailing={<StatusBadge tone={uncertainty?.risk_level === "high" ? "warning" : uncertainty ? "positive" : "neutral"}>{uncertainty ? `${percentage(distribution?.downside_exposure_ratio, 1)} downside exposure` : "Awaiting run"}</StatusBadge>} />
      {distribution ? <><div className="scenario-percentiles">{(["p05", "p25", "p50", "p75", "p95"] as const).map((percentile) => <span key={percentile}><small>{percentile.toUpperCase()}</small><b>{money(distribution.horizon_revenue[percentile], currency)}</b></span>)}</div><div className="scenario-bars" aria-label="Simulated cumulative revenue distribution">{distribution.histogram.map((bucket, index) => <span key={`${bucket.lower}-${index}`}><i style={{ height: `${Math.max(8, bucket.probability * 260)}px` }} /><small>{number(bucket.lower, 0)}</small></span>)}</div><p className="local-note">{percentage(distribution.downside_probability_vs_point_forecast, 1)} of simulated paths fall below the fitted point forecast. The histogram retains aggregate outcomes, not raw customer data.</p></> : <p className="surface-copy">The distribution view appears after a calibrated run completes.</p>}
    </Card>

    <section className="route-grid model-evidence-grid">
      <Card>
        <SectionTitle eyebrow="CANDIDATE SCORECARD" title="Time-series validation leaderboard" />
        {activeRun?.candidate_metrics?.length ? <div className="model-table"><div className="model-table-head"><span>Candidate</span><span>RMSE</span><span>MAE</span><span>MAPE</span></div>{activeRun.candidate_metrics.map((candidate) => { const candidateName = candidate.model || candidate.name; return <div className="model-table-row" key={candidateName}><span><b>{label(candidateName)}</b>{candidateName === activeRun.selected_model && <small>Selected</small>}</span><span>{number(candidate.rmse, 0)}</span><span>{number(candidate.mae, 0)}</span><span>{typeof candidate.mape === "number" ? `${number(candidate.mape * 100, 1)}%` : "—"}</span></div>; })}</div> : <p className="surface-copy">The complete scorecard is stored per run after backtesting.</p>}
      </Card>
      <Card>
        <SectionTitle eyebrow="TOP DRIVERS" title="Feature influence for the selected model" />
        {drivers.length ? <div className="driver-list">{drivers.map((driver, index) => <span key={`${driver.feature}-${index}`}><b>{label(driver.feature)}</b><small>{driver.direction === "positive" ? "Positive linear relationship in the final model" : driver.direction === "negative" ? "Negative linear relationship in the final model" : driver.method === "permutation_error_impact" ? "Prediction error impact under feature perturbation" : "Relative feature importance in the final model"}</small><i style={{ width: `${Math.max(8, Math.min(100, (driver.share || 0) * 100))}%` }} /></span>)}</div> : <p className="surface-copy">Driver ranking becomes available with the selected model.</p>}
      </Card>
    </section>

    <Card>
      <SectionTitle eyebrow="RUN HISTORY" title="Reproducible forecast runs" trailing={<button className="text-button" onClick={() => void loadData()} disabled={loading || training}>{loading ? "Loading…" : "Refresh"}</button>} />
      {runs.length ? <div className="model-run-list">{runs.map((run) => <button type="button" className={`model-run ${run.id === selectedRunId ? "selected" : ""}`} key={run.id} onClick={() => void selectRun(run)}><span><b>{run.selected_model ? label(run.selected_model) : "Training run"}</b><small>{run.created_at ? new Date(run.created_at).toLocaleString() : "Created locally"} · {run.forecast_horizon_days} days{run.simulation_count >= 5_000 ? ` · ${run.confidence_score}/100 confidence` : " · Point-only legacy run"}</small></span><span>{run.model_version || "Pending"}</span><StatusBadge tone={run.status === "completed" && run.simulation_count >= 5_000 ? "positive" : run.status === "failed" || run.status === "completed" ? "warning" : "neutral"}>{run.simulation_count >= 5_000 ? "Calibrated" : label(run.status)}</StatusBadge></button>)}</div> : <p className="surface-copy">No forecast runs yet. Your first successful run will be retained here with its snapshot and evaluation evidence.</p>}
      {Object.keys(assumptions).length > 0 && <p className="local-note">Run assumptions: {Object.entries(assumptions).map(([key, value]) => `${key.replaceAll("_", " ")}: ${String(value)}`).join(" · ")}</p>}
    </Card>
  </>;
}
