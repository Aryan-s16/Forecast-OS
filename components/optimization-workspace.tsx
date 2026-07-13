"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useForecast } from "./forecast-provider";
import { AllocationFlowChart, ShareStateButton } from "./evidence-charts";
import { Card, SectionTitle, StatusBadge } from "./ui";

type ForecastRun = { id: string; status: string; forecast_horizon_days: number; simulation_count: number; confidence_score: number | null; created_at: string | null };
type PreflightChannel = { channel: string; observation_days: number; baseline_horizon_budget: number; baseline_share: number; historical_roas: number; curve_fit_r2: number };
type Preflight = { forecast_run_id: string; data_snapshot_id: string; reporting_currency: string; forecast_horizon_days: number; suggested_budget: number; channels: PreflightChannel[]; assumptions: Record<string, string | number> };
type Allocation = { channel: string; recommended_budget: number; baseline_budget: number; change: number; share: number; marginal_revenue_per_100: number; marginal_conversions_per_100: number; bound_min: number; bound_max: number };
type OptimizationRun = {
  id: string; job_id: string | null; status: string; forecast_run_id: string; data_snapshot_id: string; objective: "revenue" | "roas" | "profit"; total_budget: number;
  baseline: Record<string, unknown>; response_curves: Array<{ channel: string; observation_days: number; historical_roas: number; curve_fit_r2: number; revenue_scale: number; revenue_saturation: number }>;
  recommendation: { projected_revenue?: number; projected_roas?: number; projected_media_contribution?: number; projected_cac?: number; projected_conversions?: number; projected_revenue_range?: { p05: number; p50: number; p95: number }; allocation?: Allocation[] };
  sensitivity: Array<{ budget_change_pct: number; total_budget: number; available: boolean; projected_revenue?: number; projected_roas?: number; reason?: string }>;
  solver_metadata: { selected_solver?: string; objective_equivalence?: string; constraint_handling?: string; method_comparison?: Record<string, string> };
  assumptions: Record<string, string | number>; approval_status: "draft" | "approved"; approved_at: string | null; error: string | null; created_at: string | null;
};
type Constraint = { min_budget: string; max_budget: string; locked_budget: string };

const apiUrl = (process.env.NEXT_PUBLIC_FORECASTOS_API_URL || "http://localhost:8000").replace(/\/$/, "");
const apiKey = process.env.NEXT_PUBLIC_FORECASTOS_API_KEY || "forecastos-dev-key";
const workspaceId = process.env.NEXT_PUBLIC_FORECASTOS_WORKSPACE_ID || "00000000-0000-0000-0000-000000000002";

function label(value: string) { return value.replaceAll("_", " "); }
function number(value: number | undefined, digits = 0) { return typeof value === "number" && Number.isFinite(value) ? value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits }) : "—"; }
function money(value: number | undefined, currency: string) { return typeof value === "number" && Number.isFinite(value) ? new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(value) : "—"; }
function percent(value: number | undefined, digits = 0) { return typeof value === "number" && Number.isFinite(value) ? `${(value * 100).toFixed(digits)}%` : "—"; }
function requestKey() { return typeof crypto.randomUUID === "function" ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`; }

export function OptimizationWorkspace() {
  const { announce } = useForecast();
  const [forecastRuns, setForecastRuns] = useState<ForecastRun[]>([]);
  const [optimizationRuns, setOptimizationRuns] = useState<OptimizationRun[]>([]);
  const [selectedForecastId, setSelectedForecastId] = useState("");
  const [preflight, setPreflight] = useState<Preflight | null>(null);
  const [selectedRun, setSelectedRun] = useState<OptimizationRun | null>(null);
  const [totalBudget, setTotalBudget] = useState("");
  const [objective, setObjective] = useState<OptimizationRun["objective"]>("revenue");
  const [pacingLimit, setPacingLimit] = useState("50");
  const [constraints, setConstraints] = useState<Record<string, Constraint>>({});
  const [loading, setLoading] = useState(true);
  const [optimizing, setOptimizing] = useState(false);
  const [approving, setApproving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const headers = useMemo(() => ({ "X-API-Key": apiKey, "X-Workspace-ID": workspaceId }), []);
  const calibratedRuns = useMemo(() => forecastRuns.filter((run) => run.status === "completed" && run.simulation_count >= 5_000), [forecastRuns]);
  const currency = preflight?.reporting_currency || "USD";

  const loadPreflight = useCallback(async (forecastRunId: string, resetForm = true) => {
    const response = await fetch(`${apiUrl}/api/v1/optimization/preflight?forecast_run_id=${encodeURIComponent(forecastRunId)}`, { headers });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "This forecast cannot be used for allocation.");
    setPreflight(body);
    if (resetForm) {
      setTotalBudget(String(body.suggested_budget));
      setConstraints({});
    }
    return body as Preflight;
  }, [headers]);

  const loadData = useCallback(async (preferredForecastId?: string) => {
    try {
      const [forecastResponse, optimizationResponse] = await Promise.all([
        fetch(`${apiUrl}/api/v1/forecast/runs?page_size=100`, { headers }),
        fetch(`${apiUrl}/api/v1/optimization/runs?page_size=100`, { headers }),
      ]);
      if (!forecastResponse.ok || !optimizationResponse.ok) throw new Error("ForecastOS API is unavailable. Start the local API and try again.");
      const forecastBody = await forecastResponse.json();
      const optimizationBody = await optimizationResponse.json();
      const nextForecasts = (forecastBody.items || []) as ForecastRun[];
      const nextRuns = (optimizationBody.items || []) as OptimizationRun[];
      const eligible = nextForecasts.filter((run) => run.status === "completed" && run.simulation_count >= 5_000);
      const nextForecastId = preferredForecastId && eligible.some((run) => run.id === preferredForecastId)
        ? preferredForecastId
        : eligible[0]?.id || "";
      setForecastRuns(nextForecasts);
      setOptimizationRuns(nextRuns);
      setSelectedForecastId(nextForecastId);
      const requestedRunId = typeof window === "undefined" ? "" : new URLSearchParams(window.location.search).get("optimization") || "";
      setSelectedRun((current) => nextRuns.find((run) => run.id === requestedRunId) || nextRuns.find((run) => run.id === current?.id) || nextRuns[0] || null);
      if (nextForecastId) await loadPreflight(nextForecastId);
      else setPreflight(null);
      setError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load the budget optimization workspace.");
    } finally {
      setLoading(false);
    }
  }, [headers, loadPreflight]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadData(), 0);
    return () => window.clearTimeout(timer);
  }, [loadData]);

  async function chooseForecast(forecastRunId: string) {
    setSelectedForecastId(forecastRunId);
    setError(null);
    try { await loadPreflight(forecastRunId); }
    catch (caught) { setPreflight(null); setError(caught instanceof Error ? caught.message : "Could not inspect this forecast."); }
  }

  function updateConstraint(channel: string, field: keyof Constraint, value: string) {
    setConstraints((current) => ({ ...current, [channel]: { min_budget: "", max_budget: "", locked_budget: "", ...current[channel], [field]: value } }));
  }

  async function pollJob(jobId: string) {
    for (let attempt = 0; attempt < 60; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 700));
      const response = await fetch(`${apiUrl}/api/v1/jobs/${jobId}`, { headers });
      if (!response.ok) throw new Error("Could not read the optimization job status.");
      const job = await response.json();
      if (job.status === "completed") return;
      if (job.status === "failed") throw new Error(job.error || "The optimization could not be completed.");
    }
    throw new Error("Optimization is still running. Refresh this page in a moment.");
  }

  async function runOptimization() {
    if (!preflight || !selectedForecastId) return;
    const parsedBudget = Number(totalBudget);
    const parsedPacing = Number(pacingLimit);
    if (!Number.isFinite(parsedBudget) || parsedBudget <= 0) { setError("Enter a total budget greater than zero."); return; }
    if (!Number.isFinite(parsedPacing) || parsedPacing < 0 || parsedPacing > 100) { setError("Pacing must be between 0% and 100%."); return; }
    const channel_constraints = preflight.channels.flatMap((item) => {
      const raw = constraints[item.channel];
      if (!raw) return [];
      const values = Object.fromEntries(Object.entries(raw).filter(([, value]) => value.trim() !== "").map(([key, value]) => [key, Number(value)]));
      return Object.keys(values).length ? [{ channel: item.channel, ...values }] : [];
    });
    setOptimizing(true);
    setError(null);
    try {
      const response = await fetch(`${apiUrl}/api/v1/optimization/runs`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json", "Idempotency-Key": requestKey() },
        body: JSON.stringify({ forecast_run_id: selectedForecastId, total_budget: parsedBudget, objective, pacing_limit_pct: parsedPacing / 100, channel_constraints }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || "The optimization could not be started.");
      await pollJob(body.job.id);
      const detailResponse = await fetch(`${apiUrl}/api/v1/optimization/runs/${body.run.id}`, { headers });
      if (!detailResponse.ok) throw new Error("The completed optimization could not be loaded.");
      const completed = await detailResponse.json() as OptimizationRun;
      setSelectedRun(completed);
      await loadData(selectedForecastId);
      announce("A constraint-aware budget recommendation was created from the selected calibrated forecast.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The optimization could not be completed.");
    } finally {
      setOptimizing(false);
    }
  }

  async function approve() {
    if (!selectedRun || selectedRun.status !== "completed") return;
    setApproving(true);
    setError(null);
    try {
      const response = await fetch(`${apiUrl}/api/v1/optimization/runs/${selectedRun.id}/approve`, { method: "POST", headers: { ...headers, "Idempotency-Key": requestKey() } });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || "Could not approve this recommendation.");
      setSelectedRun(body);
      await loadData(selectedForecastId);
      announce("Recommendation approved locally. You can now export its CSV; no platform budget has changed.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not approve this recommendation.");
    } finally { setApproving(false); }
  }

  async function exportCsv() {
    if (!selectedRun) return;
    setExporting(true);
    setError(null);
    try {
      const response = await fetch(`${apiUrl}/api/v1/optimization/runs/${selectedRun.id}/export`, { headers });
      if (!response.ok) { const body = await response.json().catch(() => ({})); throw new Error(body.detail || "Could not export this recommendation."); }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = `forecastos-optimization-${selectedRun.id}.csv`;
      link.click();
      URL.revokeObjectURL(url);
      announce("Approved allocation exported as a local CSV. No ad-platform budget was changed.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not export this recommendation.");
    } finally { setExporting(false); }
  }

  const recommendation = selectedRun?.recommendation;
  const allocation = recommendation?.allocation || [];
  const maxSaturation = Math.max(...(selectedRun?.response_curves || []).map((curve) => curve.revenue_saturation), 1);

  return <>
    <section className="route-grid optimization-setup-grid">
      <Card>
        <SectionTitle eyebrow="CALIBRATED INPUT" title="Build a constrained allocation" trailing={<StatusBadge tone={calibratedRuns.length ? "positive" : "warning"}>{calibratedRuns.length ? "Forecast ready" : "Forecast required"}</StatusBadge>} />
        <p className="surface-copy">Choose a completed Phase 5 forecast. ForecastOS learns a deterministic diminishing-return curve per eligible channel from that run’s immutable source snapshot, then allocates the exact total budget under your hard limits.</p>
        <div className="optimization-controls">
          <label><span>Calibrated forecast</span><select value={selectedForecastId} onChange={(event) => void chooseForecast(event.target.value)} disabled={loading || optimizing}>{calibratedRuns.length ? calibratedRuns.map((run) => <option key={run.id} value={run.id}>{run.id.slice(0, 8)} · {run.forecast_horizon_days} days · {run.confidence_score ?? "—"}/100 confidence</option>) : <option value="">No calibrated forecast available</option>}</select></label>
          <label><span>Total budget ({currency})</span><input type="number" min="1" step="0.01" value={totalBudget} onChange={(event) => setTotalBudget(event.target.value)} disabled={!preflight || optimizing} /></label>
          <label><span>Optimize for</span><select value={objective} onChange={(event) => setObjective(event.target.value as OptimizationRun["objective"])} disabled={!preflight || optimizing}><option value="revenue">Revenue</option><option value="roas">ROAS</option><option value="profit">Media contribution</option></select></label>
          <label><span>Pacing limit</span><select value={pacingLimit} onChange={(event) => setPacingLimit(event.target.value)} disabled={!preflight || optimizing}><option value="0">No movement</option><option value="25">±25% of baseline share</option><option value="50">±50% of baseline share</option><option value="75">±75% of baseline share</option><option value="100">No pacing guardrail</option></select></label>
        </div>
        {preflight && <div className="optimization-forecast-note"><span><b>{preflight.channels.length}</b> eligible channels</span><span><b>{money(preflight.suggested_budget, currency)}</b> historic horizon spend</span><span><b>{preflight.forecast_horizon_days} days</b> recommendation horizon</span></div>}
        <button className="model-button optimization-run-button" onClick={() => void runOptimization()} disabled={!preflight || optimizing}>{optimizing ? "Learning curves and solving…" : "Create allocation recommendation"}</button>
        {error && <p className="import-error" role="alert">{error}</p>}
      </Card>
      <Card>
        <SectionTitle eyebrow="DECISION SAFEGUARDS" title="What the optimizer will and will not do" />
        <div className="optimization-contract"><span><b>Uses evidence</b> Only channels with 21 positive-spend days and a revenue-curve R² of at least 0.15 are eligible.</span><span><b>Honors hard limits</b> Minimums, maximums, locked amounts, and pacing are solved to the nearest cent.</span><span><b>Transfers uncertainty</b> The selected Phase 5 p05/p50/p95 range is scaled onto the recommendation.</span><span><b>Stays local</b> Approval and CSV export never write a budget into Google, Meta, or another platform.</span></div>
        <p className="local-note">Response curves describe historical association and diminishing returns, not causal incrementality. Validate material reallocations with an experiment.</p>
      </Card>
    </section>

    <Card className="optimization-constraints-card">
      <SectionTitle eyebrow="CHANNEL GUARDRAILS" title="Set optional minimums, maximums, or a fixed amount" trailing={<StatusBadge>{preflight ? `${preflight.channels.length} observed channels` : "Awaiting forecast"}</StatusBadge>} />
      {preflight ? <><div className="optimization-constraint-table"><div className="optimization-constraint-head"><span>Channel evidence</span><span>Historic horizon</span><span>ROAS / fit</span><span>Minimum</span><span>Maximum</span><span>Lock exact budget</span></div>{preflight.channels.map((channel) => { const current = constraints[channel.channel] || { min_budget: "", max_budget: "", locked_budget: "" }; return <div className="optimization-constraint-row" key={channel.channel}><span><b>{label(channel.channel)}</b><small>{channel.observation_days} positive-spend days · {percent(channel.baseline_share, 1)} historic share</small></span><span>{money(channel.baseline_horizon_budget, currency)}</span><span>{number(channel.historical_roas, 2)}× <small>R² {number(channel.curve_fit_r2, 2)}</small></span><input aria-label={`${channel.channel} minimum budget`} type="number" min="0" step="0.01" placeholder="Optional" value={current.min_budget} onChange={(event) => updateConstraint(channel.channel, "min_budget", event.target.value)} disabled={optimizing} /><input aria-label={`${channel.channel} maximum budget`} type="number" min="0" step="0.01" placeholder="Optional" value={current.max_budget} onChange={(event) => updateConstraint(channel.channel, "max_budget", event.target.value)} disabled={optimizing} /><input aria-label={`${channel.channel} locked budget`} type="number" min="0" step="0.01" placeholder="Optional" value={current.locked_budget} onChange={(event) => updateConstraint(channel.channel, "locked_budget", event.target.value)} disabled={optimizing} /></div>; })}</div><p className="local-note">A locked amount must sit inside any explicit minimum and maximum. The exact total must remain feasible after all limits and pacing are applied.</p></> : <p className="surface-copy">Train a calibrated forecast using a multi-channel source, then select it above to inspect available channel evidence and limits.</p>}
    </Card>

    <section className="route-grid optimization-summary-grid">
      <Card className="optimization-result-card">
        <SectionTitle eyebrow="RECOMMENDATION" title={selectedRun?.status === "completed" ? `${label(selectedRun.objective)} allocation` : "No completed recommendation"} trailing={<StatusBadge tone={selectedRun?.approval_status === "approved" ? "positive" : selectedRun?.status === "completed" ? "warning" : "neutral"}>{selectedRun?.approval_status === "approved" ? "Locally approved" : selectedRun?.status === "completed" ? "Review required" : loading ? "Loading" : "Awaiting run"}</StatusBadge>} />
        {selectedRun?.status === "completed" ? <><div className="optimization-metrics"><div><span>Projected revenue</span><strong>{money(recommendation?.projected_revenue, currency)}</strong><small>p05–p95: {money(recommendation?.projected_revenue_range?.p05, currency)} – {money(recommendation?.projected_revenue_range?.p95, currency)}</small></div><div><span>Projected ROAS</span><strong>{number(recommendation?.projected_roas, 2)}×</strong><small>from learned response curves</small></div><div><span>Media contribution</span><strong>{money(recommendation?.projected_media_contribution, currency)}</strong><small>CAC {money(recommendation?.projected_cac, currency)}</small></div></div><div className="optimization-action-row"><button className="model-button" onClick={() => void approve()} disabled={selectedRun.approval_status === "approved" || approving}>{selectedRun.approval_status === "approved" ? "Approved locally" : approving ? "Approving…" : "Approve recommendation"}</button><button className="optimization-export-button" onClick={() => void exportCsv()} disabled={selectedRun.approval_status !== "approved" || exporting}>{exporting ? "Exporting…" : "Export approved CSV"}</button></div><p className="local-note">Approval records a local review decision and enables CSV export. It does not change a live campaign budget.</p></> : <p className="surface-copy">Create a recommendation to persist its input forecast, immutable snapshot, response curves, solver decisions, allocation, sensitivity, and local approval state.</p>}
      </Card>
      <Card>
        <SectionTitle eyebrow="SOLVER RECORD" title="Why this method was selected" />
        {selectedRun?.status === "completed" ? <div className="optimization-contract"><span><b>{label(selectedRun.solver_metadata.selected_solver || "deterministic solver")}</b> {selectedRun.solver_metadata.objective_equivalence}</span><span><b>Hard constraints</b> {selectedRun.solver_metadata.constraint_handling}</span>{Object.entries(selectedRun.solver_metadata.method_comparison || {}).map(([method, reason]) => <span key={method}><b>{label(method)}</b> {reason}</span>)}</div> : <p className="surface-copy">The completed run will retain why this exact deterministic solver was appropriate and why stochastic or linear alternatives were not selected.</p>}
      </Card>
    </section>

    <section className="route-grid optimization-results-grid">
      <Card>
        <SectionTitle eyebrow="ALLOCATION" title="Recommended channel budgets" />
        {allocation.length ? <div className="optimization-allocation-list">{allocation.map((item) => <div className="optimization-allocation-row" key={item.channel}><div><b>{label(item.channel)}</b><small>{percent(item.share, 1)} of total · marginal {money(item.marginal_revenue_per_100, currency)} per 100</small></div><div className="optimization-allocation-bar"><i style={{ width: `${Math.max(2, item.share * 100)}%` }} /></div><div><b>{money(item.recommended_budget, currency)}</b><small className={item.change >= 0 ? "positive" : "negative"}>{item.change >= 0 ? "+" : ""}{money(item.change, currency)} vs baseline</small></div></div>)}</div> : <p className="surface-copy">The allocation will show the recommendation, baseline comparison, marginal return, and enforced budget bounds.</p>}
      </Card>
      <Card>
        <SectionTitle eyebrow="RESPONSE EVIDENCE" title="Observed channel curves" />
        {selectedRun?.response_curves?.length ? <div className="optimization-curve-list">{selectedRun.response_curves.map((curve) => <div key={curve.channel}><span><b>{label(curve.channel)}</b><small>{curve.observation_days} days · ROAS {number(curve.historical_roas, 2)}× · R² {number(curve.curve_fit_r2, 2)}</small></span><i><em style={{ width: `${Math.max(3, Math.min(100, curve.revenue_saturation / maxSaturation * 100))}%` }} /></i><small>Saturates near {money(curve.revenue_saturation, currency)} per day</small></div>)}</div> : <p className="surface-copy">Each eligible channel receives a recorded empirical diminishing-return curve rather than a static percentage split.</p>}
      </Card>
    </section>

    <section className="route-grid optimization-results-grid">
      <Card>
        <SectionTitle eyebrow="SENSITIVITY" title="Budget-change scenarios" />
        {selectedRun?.sensitivity?.length ? <div className="optimization-sensitivity">{selectedRun.sensitivity.map((scenario) => <span key={scenario.budget_change_pct}><b>{scenario.budget_change_pct > 0 ? "+" : ""}{percent(scenario.budget_change_pct)}</b><small>{money(scenario.total_budget, currency)}</small>{scenario.available ? <em>{money(scenario.projected_revenue, currency)} · {number(scenario.projected_roas, 2)}×</em> : <em>{scenario.reason || "Not feasible"}</em>}</span>)}</div> : <p className="surface-copy">The solver will re-evaluate the allocation at −20%, −10%, +10%, and +20% of the selected total, transparently flagging an infeasible case.</p>}
      </Card>
      <Card>
        <SectionTitle eyebrow="RUN HISTORY" title="Traceable optimization decisions" trailing={<span className="section-actions"><ShareStateButton state={{ optimization: selectedRun?.id }} /><button className="text-button" onClick={() => void loadData(selectedForecastId)} disabled={loading || optimizing}>Refresh</button></span>} />
        {optimizationRuns.length ? <div className="optimization-run-list">{optimizationRuns.map((run) => <button key={run.id} type="button" className={selectedRun?.id === run.id ? "selected" : ""} onClick={() => setSelectedRun(run)}><span><b>{label(run.objective)} · {money(run.total_budget, currency)}</b><small>{run.created_at ? new Date(run.created_at).toLocaleString() : "Created locally"} · forecast {run.forecast_run_id.slice(0, 8)}</small></span><StatusBadge tone={run.approval_status === "approved" ? "positive" : run.status === "completed" ? "warning" : "neutral"}>{run.approval_status === "approved" ? "Approved" : label(run.status)}</StatusBadge></button>)}</div> : <p className="surface-copy">No optimization runs yet. Your first recommendation will remain here with its forecast link, data snapshot, constraints, solver record, and approval state.</p>}
      </Card>
    </section>

    {allocation.length > 0 && <Card className="allocation-flow-card"><SectionTitle eyebrow="ALLOCATION FLOW" title="Baseline to recommended budget movement" trailing={<StatusBadge tone="positive">Interactive evidence</StatusBadge>} /><p className="surface-copy">Select a channel flow to inspect its exact stored budget movement. The visual restates the recommendation; it does not infer causal lift or push a budget to an advertising platform.</p><AllocationFlowChart allocation={allocation} currency={currency} /></Card>}
  </>;
}
