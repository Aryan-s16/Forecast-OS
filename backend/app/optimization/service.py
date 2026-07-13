"""Phase 6 reproducible, constrained budget optimization from canonical facts."""

from dataclasses import dataclass
from datetime import datetime, timezone
from math import exp, log
from statistics import mean
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.tables import DataSnapshot, ForecastRun, MarketingMetric, OptimizationRun


OPTIMIZATION_VERSION = "phase-6.0.0"
MINIMUM_CHANNEL_OBSERVATIONS = 21
MINIMUM_REVENUE_CURVE_FIT_R2 = 0.15


class OptimizationDataError(ValueError):
    """A user-correctable data or constraint error."""


@dataclass(frozen=True)
class ResponseCurve:
    channel: str
    observation_days: int
    average_daily_spend: float
    average_daily_revenue: float
    average_daily_conversions: float
    revenue_saturation: float
    revenue_scale: float
    conversion_saturation: float
    conversion_scale: float
    revenue_fit_r2: float

    def revenue(self, spend: float) -> float:
        return self.revenue_saturation * (1 - exp(-max(spend, 0.0) / self.revenue_scale))

    def conversions(self, spend: float) -> float:
        return self.conversion_saturation * (1 - exp(-max(spend, 0.0) / self.conversion_scale))

    def marginal_revenue(self, spend: float) -> float:
        return self.revenue_saturation / self.revenue_scale * exp(-max(spend, 0.0) / self.revenue_scale)

    def marginal_conversions(self, spend: float) -> float:
        return self.conversion_saturation / self.conversion_scale * exp(-max(spend, 0.0) / self.conversion_scale)


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def _fit_saturating_curve(spend: list[float], outcome: list[float]) -> tuple[float, float, float]:
    """Fit y = saturation * (1 - exp(-spend / scale)) by deterministic search."""
    positive_spend = [value for value in spend if value > 0]
    if not positive_spend:
        raise OptimizationDataError("A channel needs positive historical spend to estimate a response curve.")
    median_spend = max(_median(positive_spend), 1.0)
    candidates = sorted({max(1.0, median_spend * multiplier) for multiplier in (0.35, 0.6, 1.0, 1.7, 2.8, 4.5, 7.5)})
    best: tuple[float, float, float] | None = None
    outcome_mean = mean(outcome)
    total_variance = sum((value - outcome_mean) ** 2 for value in outcome) or 1.0
    for scale in candidates:
        transformed = [1 - exp(-value / scale) for value in spend]
        denominator = sum(value * value for value in transformed) or 1.0
        saturation = max(0.0, sum(value * target for value, target in zip(transformed, outcome)) / denominator)
        squared_error = sum((target - saturation * value) ** 2 for value, target in zip(transformed, outcome))
        candidate = (squared_error, saturation, scale)
        if best is None or candidate[0] < best[0]:
            best = candidate
    assert best is not None
    squared_error, saturation, scale = best
    return saturation, scale, round(1 - squared_error / total_variance, 4)


def _eligible_forecast(db: Session, workspace_id: str, forecast_run_id: str) -> tuple[ForecastRun, DataSnapshot]:
    forecast_run = db.get(ForecastRun, forecast_run_id)
    if (
        forecast_run is None
        or forecast_run.workspace_id != workspace_id
        or forecast_run.status != "completed"
        or forecast_run.simulation_count < 5_000
        or not forecast_run.data_snapshot_id
    ):
        raise OptimizationDataError("Select a completed Phase 5 calibrated forecast before optimizing a budget.")
    snapshot = db.get(DataSnapshot, forecast_run.data_snapshot_id)
    if snapshot is None:
        raise OptimizationDataError("The selected forecast is missing its immutable data snapshot.")
    return forecast_run, snapshot


def _channel_curves(db: Session, workspace_id: str, snapshot: DataSnapshot) -> list[ResponseCurve]:
    rows = db.execute(
        select(
            MarketingMetric.metric_date,
            MarketingMetric.campaign_group,
            MarketingMetric.platform,
            func.sum(MarketingMetric.spend).label("spend"),
            func.sum(MarketingMetric.revenue).label("revenue"),
            func.sum(MarketingMetric.conversions).label("conversions"),
        )
        .where(
            MarketingMetric.workspace_id == workspace_id,
            MarketingMetric.data_import_id.in_(snapshot.source_import_ids_json),
        )
        .group_by(MarketingMetric.metric_date, MarketingMetric.campaign_group, MarketingMetric.platform)
        .order_by(MarketingMetric.metric_date)
    ).all()
    grouped: dict[str, list[tuple[float, float, float]]] = {}
    for row in rows:
        channel = (row.campaign_group or "").strip().lower()
        if not channel or channel == "uncategorized":
            channel = (row.platform or "unattributed").strip().lower()
        grouped.setdefault(channel, []).append(
            (float(row.spend or 0), float(row.revenue or 0), float(row.conversions or 0))
        )

    curves: list[ResponseCurve] = []
    insufficient_fit_channels: list[str] = []
    for channel, observations in sorted(grouped.items()):
        usable = [item for item in observations if item[0] > 0]
        if len(usable) < MINIMUM_CHANNEL_OBSERVATIONS:
            continue
        spend = [item[0] for item in usable]
        revenue = [item[1] for item in usable]
        conversions = [item[2] for item in usable]
        revenue_saturation, revenue_scale, revenue_fit_r2 = _fit_saturating_curve(spend, revenue)
        if revenue_fit_r2 < MINIMUM_REVENUE_CURVE_FIT_R2:
            insufficient_fit_channels.append(channel)
            continue
        conversion_saturation, conversion_scale, _ = _fit_saturating_curve(spend, conversions)
        curves.append(
            ResponseCurve(
                channel=channel,
                observation_days=len(usable),
                average_daily_spend=mean(spend),
                average_daily_revenue=mean(revenue),
                average_daily_conversions=mean(conversions),
                revenue_saturation=revenue_saturation,
                revenue_scale=revenue_scale,
                conversion_saturation=conversion_saturation,
                conversion_scale=conversion_scale,
                revenue_fit_r2=revenue_fit_r2,
            )
        )
    if len(curves) < 2:
        excluded = f" Low-fit channels excluded: {', '.join(insufficient_fit_channels)}." if insufficient_fit_channels else ""
        raise OptimizationDataError(
            f"At least two channels with {MINIMUM_CHANNEL_OBSERVATIONS} positive-spend days and revenue curve R² of at least {MINIMUM_REVENUE_CURVE_FIT_R2:.2f} are required for a constrained allocation.{excluded}"
        )
    return curves


def _baseline_budget(curves: list[ResponseCurve], horizon_days: int) -> float:
    return sum(curve.average_daily_spend * horizon_days for curve in curves)


def optimization_preflight(db: Session, workspace_id: str, forecast_run_id: str) -> dict[str, Any]:
    forecast_run, snapshot = _eligible_forecast(db, workspace_id, forecast_run_id)
    curves = _channel_curves(db, workspace_id, snapshot)
    suggested_budget = _baseline_budget(curves, forecast_run.forecast_horizon_days)
    return {
        "forecast_run_id": forecast_run.id,
        "data_snapshot_id": snapshot.id,
        "reporting_currency": snapshot.reporting_currency,
        "forecast_horizon_days": forecast_run.forecast_horizon_days,
        "suggested_budget": round(suggested_budget, 2),
        "channels": [
            {
                "channel": curve.channel,
                "observation_days": curve.observation_days,
                "baseline_horizon_budget": round(curve.average_daily_spend * forecast_run.forecast_horizon_days, 2),
                "baseline_share": round(
                    curve.average_daily_spend * forecast_run.forecast_horizon_days / suggested_budget, 4
                ),
                "historical_roas": round(curve.average_daily_revenue / curve.average_daily_spend, 4),
                "curve_fit_r2": curve.revenue_fit_r2,
            }
            for curve in curves
        ],
        "assumptions": {
            "response_curve": "Empirical, diminishing-return curve estimated from canonical daily channel facts; it is not a causal lift experiment.",
            "minimum_channel_observations": MINIMUM_CHANNEL_OBSERVATIONS,
            "minimum_revenue_curve_fit_r2": MINIMUM_REVENUE_CURVE_FIT_R2,
            "forecast_confidence_score": forecast_run.confidence_score,
        },
    }


def _constraint_map(config: dict[str, Any]) -> dict[str, dict[str, float]]:
    result: dict[str, dict[str, float]] = {}
    for raw in config.get("channel_constraints", []):
        channel = str(raw.get("channel", "")).strip().lower()
        if not channel:
            continue
        result[channel] = {
            key: float(value)
            for key in ("min_budget", "max_budget", "locked_budget")
            if (value := raw.get(key)) is not None
        }
    return result


def _bounds(
    curves: list[ResponseCurve], total_budget: float, horizon_days: int, config: dict[str, Any]
) -> dict[str, tuple[float, float]]:
    baseline_total = _baseline_budget(curves, horizon_days)
    constraints = _constraint_map(config)
    unknown_channels = sorted(set(constraints) - {curve.channel for curve in curves})
    if unknown_channels:
        raise OptimizationDataError(
            f"Unknown optimization channel(s): {', '.join(unknown_channels)}. Use the channels returned by preflight."
        )
    pacing_limit = config.get("pacing_limit_pct")
    bounds: dict[str, tuple[float, float]] = {}
    for curve in curves:
        raw = constraints.get(curve.channel, {})
        minimum = raw.get("min_budget", 0.0)
        maximum = raw.get("max_budget", total_budget)
        if minimum > maximum:
            raise OptimizationDataError(f"{curve.channel} has a minimum budget greater than its maximum budget.")
        locked = raw.get("locked_budget")
        if locked is not None:
            if locked < minimum or locked > maximum:
                raise OptimizationDataError(f"{curve.channel} locked budget must remain within its explicit minimum and maximum.")
            bounds[curve.channel] = (locked, locked)
            continue
        if pacing_limit is not None:
            baseline_share = curve.average_daily_spend * horizon_days / baseline_total
            baseline_at_total = total_budget * baseline_share
            minimum = max(minimum, baseline_at_total * (1 - float(pacing_limit)))
            maximum = min(maximum, baseline_at_total * (1 + float(pacing_limit)))
        if minimum > maximum + 1e-6:
            raise OptimizationDataError(f"{curve.channel} constraints conflict with the selected pacing limit.")
        bounds[curve.channel] = (minimum, maximum)
    minimum_total = sum(lower for lower, _ in bounds.values())
    maximum_total = sum(upper for _, upper in bounds.values())
    if total_budget < minimum_total - 0.01 or total_budget > maximum_total + 0.01:
        raise OptimizationDataError(
            f"The constraints permit {minimum_total:.2f} to {maximum_total:.2f}, which cannot satisfy a total budget of {total_budget:.2f}."
        )
    return bounds


def _solve_allocation(
    curves: list[ResponseCurve], total_budget: float, horizon_days: int, config: dict[str, Any]
) -> tuple[dict[str, float], dict[str, tuple[float, float]]]:
    bounds = _bounds(curves, total_budget, horizon_days, config)
    curve_by_channel = {curve.channel: curve for curve in curves}

    def allocation_for_lambda(value: float) -> dict[str, float]:
        allocation: dict[str, float] = {}
        for channel, curve in curve_by_channel.items():
            lower, upper = bounds[channel]
            initial_marginal = curve.revenue_saturation / curve.revenue_scale
            unconstrained = (
                0.0
                if value >= initial_marginal
                else horizon_days * curve.revenue_scale * log(initial_marginal / max(value, 1e-12))
            )
            allocation[channel] = min(upper, max(lower, unconstrained))
        return allocation

    upper_lambda = max(
        curve.marginal_revenue(bounds[curve.channel][0] / horizon_days) for curve in curves
    ) + 1.0
    lower_lambda = 0.0
    for _ in range(90):
        midpoint = (lower_lambda + upper_lambda) / 2
        candidate = allocation_for_lambda(midpoint)
        if sum(candidate.values()) > total_budget:
            lower_lambda = midpoint
        else:
            upper_lambda = midpoint
    allocation = allocation_for_lambda(upper_lambda)
    remainder = total_budget - sum(allocation.values())
    if remainder > 1e-5:
        for channel in sorted(
            curve_by_channel,
            key=lambda item: curve_by_channel[item].marginal_revenue(allocation[item] / horizon_days),
            reverse=True,
        ):
            upper = bounds[channel][1]
            addition = min(remainder, upper - allocation[channel])
            allocation[channel] += addition
            remainder -= addition
            if remainder <= 1e-5:
                break
    rounded = {channel: round(value, 2) for channel, value in allocation.items()}
    rounding_gap = round(total_budget - sum(rounded.values()), 2)
    if abs(rounding_gap) >= 0.01:
        for channel in sorted(
            curve_by_channel,
            key=lambda item: curve_by_channel[item].marginal_revenue(rounded[item] / horizon_days),
            reverse=True,
        ):
            lower, upper = bounds[channel]
            candidate = round(rounded[channel] + rounding_gap, 2)
            if lower - 0.01 <= candidate <= upper + 0.01:
                rounded[channel] = candidate
                break
    if round(sum(rounded.values()), 2) != round(total_budget, 2):
        raise OptimizationDataError("The solver could not satisfy the requested budget to cents.")
    return rounded, bounds


def _allocation_stats(
    curves: list[ResponseCurve], allocation: dict[str, float], horizon_days: int
) -> dict[str, float]:
    curve_by_channel = {curve.channel: curve for curve in curves}
    revenue = sum(
        horizon_days * curve_by_channel[channel].revenue(value / horizon_days)
        for channel, value in allocation.items()
    )
    conversions = sum(
        horizon_days * curve_by_channel[channel].conversions(value / horizon_days)
        for channel, value in allocation.items()
    )
    budget = sum(allocation.values())
    return {
        "projected_revenue": round(revenue, 2),
        "projected_roas": round(revenue / budget, 4) if budget else 0.0,
        "projected_media_contribution": round(revenue - budget, 2),
        "projected_cac": round(budget / conversions, 2) if conversions else 0.0,
        "projected_conversions": round(conversions, 2),
    }


def _forecast_adjusted_range(forecast_run: ForecastRun, projected_revenue: float) -> dict[str, float]:
    horizon = forecast_run.scenario_distribution_json.get("horizon_revenue", {})
    median = float(horizon.get("p50", 0))
    if median <= 0:
        return {"p05": projected_revenue, "p50": projected_revenue, "p95": projected_revenue}
    return {
        percentile: round(projected_revenue * float(horizon.get(percentile, median)) / median, 2)
        for percentile in ("p05", "p50", "p95")
    }


def optimize_run(db: Session, optimization_run_id: str) -> dict[str, Any]:
    run = db.get(OptimizationRun, optimization_run_id)
    if run is None:
        raise ValueError("Optimization run was not found")
    if run.status == "completed":
        return serialize_optimization_run(run)

    run.status = "running"
    run.started_at = datetime.now(timezone.utc)
    run.error = None
    forecast_run, snapshot = _eligible_forecast(db, run.workspace_id, run.forecast_run_id)
    curves = _channel_curves(db, run.workspace_id, snapshot)
    total_budget = float(run.total_budget)
    config = run.constraint_config_json or {}
    allocation, bounds = _solve_allocation(curves, total_budget, forecast_run.forecast_horizon_days, config)
    baseline_total = _baseline_budget(curves, forecast_run.forecast_horizon_days)
    baseline_allocation = {
        curve.channel: round(total_budget * curve.average_daily_spend * forecast_run.forecast_horizon_days / baseline_total, 2)
        for curve in curves
    }
    first_channel = next(iter(baseline_allocation))
    baseline_allocation[first_channel] = round(
        total_budget - sum(value for channel, value in baseline_allocation.items() if channel != first_channel), 2
    )
    baseline = _allocation_stats(curves, baseline_allocation, forecast_run.forecast_horizon_days)
    recommendation = _allocation_stats(curves, allocation, forecast_run.forecast_horizon_days)
    curve_by_channel = {curve.channel: curve for curve in curves}
    recommendation["allocation"] = [
        {
            "channel": channel,
            "recommended_budget": allocation[channel],
            "baseline_budget": baseline_allocation[channel],
            "change": round(allocation[channel] - baseline_allocation[channel], 2),
            "share": round(allocation[channel] / total_budget, 4),
            "marginal_revenue_per_100": round(
                curve_by_channel[channel].marginal_revenue(allocation[channel] / forecast_run.forecast_horizon_days) * 100,
                2,
            ),
            "marginal_conversions_per_100": round(
                curve_by_channel[channel].marginal_conversions(allocation[channel] / forecast_run.forecast_horizon_days) * 100,
                4,
            ),
            "bound_min": round(bounds[channel][0], 2),
            "bound_max": round(bounds[channel][1], 2),
        }
        for channel in sorted(allocation)
    ]
    recommendation["projected_revenue_range"] = _forecast_adjusted_range(forecast_run, recommendation["projected_revenue"])

    sensitivity: list[dict[str, Any]] = []
    for change in (-0.20, -0.10, 0.10, 0.20):
        scenario_budget = round(total_budget * (1 + change), 2)
        try:
            scenario_allocation, _ = _solve_allocation(curves, scenario_budget, forecast_run.forecast_horizon_days, config)
            sensitivity.append(
                {
                    "budget_change_pct": change,
                    "total_budget": scenario_budget,
                    "available": True,
                    **_allocation_stats(curves, scenario_allocation, forecast_run.forecast_horizon_days),
                }
            )
        except OptimizationDataError as exc:
            sensitivity.append({"budget_change_pct": change, "total_budget": scenario_budget, "available": False, "reason": str(exc)})

    run.data_snapshot_id = snapshot.id
    run.baseline_json = {"allocation": baseline_allocation, **baseline, "currency": snapshot.reporting_currency}
    run.response_curves_json = [
        {
            "channel": curve.channel,
            "observation_days": curve.observation_days,
            "average_daily_spend": round(curve.average_daily_spend, 4),
            "average_daily_revenue": round(curve.average_daily_revenue, 4),
            "historical_roas": round(curve.average_daily_revenue / curve.average_daily_spend, 4),
            "curve_fit_r2": curve.revenue_fit_r2,
            "revenue_scale": round(curve.revenue_scale, 4),
            "revenue_saturation": round(curve.revenue_saturation, 4),
        }
        for curve in curves
    ]
    run.recommendation_json = recommendation
    run.sensitivity_json = sensitivity
    run.solver_metadata_json = {
        "version": OPTIMIZATION_VERSION,
        "selected_solver": "separable_concave_waterfill",
        "objective_equivalence": "With a fixed total spend, revenue, ROAS, and media-contribution objectives all maximize the learned revenue response; the selected objective is retained for audit.",
        "method_comparison": {
            "linear_programming": "Not selected: learned diminishing-return curves are nonlinear.",
            "bayesian_optimization": "Not selected: the separable concave objective has an exact deterministic water-fill solution.",
            "optuna_search": "Not selected: stochastic search would add variance without improving this analytically solvable constraint shape.",
        },
        "constraint_handling": "Minimums, maximums, locks, and proportional pacing bounds are solved as hard constraints to the nearest cent.",
    }
    run.assumptions_json = {
        "response_curve": "Empirical response curves estimate diminishing returns from canonical historical spend/revenue facts; they do not prove causal lift.",
        "uncertainty_transfer": "Phase 5 cumulative p05/p50/p95 ratios scale the recommended revenue range; channel-level causal uncertainty is not inferred.",
        "external_actions": "Approval and CSV export are local workflow states only. No ad-platform budget is changed by ForecastOS.",
        "forecast_confidence_score": forecast_run.confidence_score,
    }
    run.status = "completed"
    run.completed_at = datetime.now(timezone.utc)
    db.flush()
    return serialize_optimization_run(run)


def serialize_optimization_run(run: OptimizationRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "job_id": run.job_id,
        "status": run.status,
        "forecast_run_id": run.forecast_run_id,
        "data_snapshot_id": run.data_snapshot_id,
        "objective": run.objective,
        "total_budget": float(run.total_budget),
        "constraint_config": run.constraint_config_json or {},
        "baseline": run.baseline_json or {},
        "response_curves": run.response_curves_json or [],
        "recommendation": run.recommendation_json or {},
        "sensitivity": run.sensitivity_json or [],
        "solver_metadata": run.solver_metadata_json or {},
        "assumptions": run.assumptions_json or {},
        "approval_status": run.approval_status,
        "approved_at": run.approved_at,
        "error": run.error,
        "created_at": run.created_at,
        "completed_at": run.completed_at,
    }
