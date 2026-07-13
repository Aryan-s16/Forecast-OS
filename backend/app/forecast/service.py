"""Reproducible Phase 5 daily-revenue forecasts with calibrated uncertainty."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
from math import cos, floor, pi, sin
from random import Random
from statistics import mean, pstdev
from typing import Callable
from uuid import uuid4

import joblib
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import ElasticNet
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.models.tables import DataImport, DataSnapshot, ForecastPoint, ForecastRun, MarketingMetric
from app.schemas.api import BaselineForecastResponse, ForecastResponse, SimulationRequest


PHASE_VERSION = "phase-5.0.0"
UNCERTAINTY_VERSION = "uncertainty-bootstrap.v1"
FEATURE_SET_VERSION = "revenue_daily.v1"
CANONICAL_SCHEMA_VERSION = "marketing_daily.v1"
MINIMUM_DAILY_OBSERVATIONS = 42
MINIMUM_SOURCE_QUALITY_SCORE = 70
MINIMUM_DATE_COVERAGE = 0.85
SIMULATION_PATHS = 5_000
PARAMETER_BOOTSTRAP_MODELS = 32
RESIDUAL_BLOCK_DAYS = 7
FEATURE_COLUMNS = [
    "time_index",
    "day_of_week_sin",
    "day_of_week_cos",
    "revenue_lag_1",
    "revenue_lag_7",
    "revenue_rolling_7",
    "spend_lag_1",
    "spend_rolling_7",
    "clicks_lag_1",
    "clicks_rolling_7",
    "conversions_lag_1",
    "conversions_rolling_7",
]


class ForecastDataError(ValueError):
    """A user-correctable data sufficiency or quality issue."""


@dataclass(frozen=True)
class DailyObservation:
    metric_date: date
    revenue: float
    spend: float
    clicks: float
    conversions: float


CandidateFactory = Callable[[], object]


def _candidate_factories() -> dict[str, CandidateFactory]:
    """Deterministic production-safe candidates available in the local runtime.

    Provider-specific libraries (LightGBM, CatBoost, XGBoost, Prophet) remain
    extension points: they are not silently substituted or labelled as models
    that did not actually run. This keeps the recorded leaderboard truthful.
    """
    return {
        "elastic_net": lambda: Pipeline(
            [
                ("scale", StandardScaler()),
                ("model", ElasticNet(alpha=0.12, l1_ratio=0.35, max_iter=10_000, random_state=42)),
            ]
        ),
        "random_forest": lambda: RandomForestRegressor(
            n_estimators=160,
            min_samples_leaf=2,
            max_depth=9,
            random_state=42,
            n_jobs=1,
        ),
        "hist_gradient_boosting": lambda: HistGradientBoostingRegressor(
            learning_rate=0.06,
            max_iter=180,
            max_leaf_nodes=15,
            l2_regularization=0.2,
            random_state=42,
        ),
    }


def simulate(request: SimulationRequest) -> BaselineForecastResponse:
    """Phase 2 compatibility endpoint; this is intentionally not trained data."""
    scenario_factor = {"expected": 1.0, "upside": 1.15, "downside": 0.84}[request.scenario]
    allocation_lift = 1 + (request.google_allocation - 46) * 0.004 + (request.meta_allocation - 31) * 0.002
    revenue = 1_248_000 * scenario_factor * allocation_lift
    return BaselineForecastResponse(
        horizon_days=30,
        projected_revenue=round(revenue, 2),
        projected_roas=round(4.32 * scenario_factor * allocation_lift, 2),
        projected_profit=round(revenue * 0.322, 2),
        confidence={"expected": 82, "upside": 86, "downside": 74}[request.scenario],
        model_version="phase-2-baseline-v0",
        source="phase_2_baseline",
    )


def _source_selection(db: Session, workspace_id: str, source_ids: list[str]) -> list[DataImport]:
    unique_ids = list(dict.fromkeys(source_ids))
    imports = db.scalars(
        select(DataImport).where(
            DataImport.workspace_id == workspace_id,
            DataImport.id.in_(unique_ids),
        )
    ).all()
    found = {data_import.id for data_import in imports}
    missing = [source_id for source_id in unique_ids if source_id not in found]
    if missing:
        raise ForecastDataError("Select only sources in this workspace.")
    if not imports:
        raise ForecastDataError("Select at least one completed data source before training.")
    for data_import in imports:
        if data_import.status not in {"completed", "completed_with_findings"}:
            raise ForecastDataError(f"{data_import.source_name} is not ready for model training.")
        if (data_import.data_quality_score or 0) < MINIMUM_SOURCE_QUALITY_SCORE:
            raise ForecastDataError(
                f"{data_import.source_name} has a quality score below {MINIMUM_SOURCE_QUALITY_SCORE}; resolve its findings first."
            )
    return sorted(imports, key=lambda data_import: data_import.id)


def _load_daily_observations(
    db: Session,
    workspace_id: str,
    source_ids: list[str],
) -> tuple[list[DailyObservation], int, str, dict]:
    currencies = db.scalars(
        select(distinct(MarketingMetric.currency)).where(
            MarketingMetric.workspace_id == workspace_id,
            MarketingMetric.data_import_id.in_(source_ids),
        )
    ).all()
    if len(currencies) != 1:
        raise ForecastDataError(
            "Selected sources contain mixed currencies. Configure conversion rates and import again before training one revenue model."
        )

    rows = db.execute(
        select(
            MarketingMetric.metric_date,
            func.sum(MarketingMetric.revenue).label("revenue"),
            func.sum(MarketingMetric.spend).label("spend"),
            func.sum(MarketingMetric.clicks).label("clicks"),
            func.sum(MarketingMetric.conversions).label("conversions"),
            func.count(MarketingMetric.id).label("metric_row_count"),
        )
        .where(
            MarketingMetric.workspace_id == workspace_id,
            MarketingMetric.data_import_id.in_(source_ids),
        )
        .group_by(MarketingMetric.metric_date)
        .order_by(MarketingMetric.metric_date)
    ).all()
    if not rows:
        raise ForecastDataError("The selected source does not contain normalized marketing rows.")

    metric_row_count = sum(int(row.metric_row_count) for row in rows)
    by_date = {
        row.metric_date: DailyObservation(
            metric_date=row.metric_date,
            revenue=float(row.revenue or 0),
            spend=float(row.spend or 0),
            clicks=float(row.clicks or 0),
            conversions=float(row.conversions or 0),
        )
        for row in rows
    }
    start_date = min(by_date)
    end_date = max(by_date)
    span_days = (end_date - start_date).days + 1
    coverage = len(by_date) / span_days
    if coverage < MINIMUM_DATE_COVERAGE:
        raise ForecastDataError(
            f"Selected data covers only {coverage:.0%} of its date range. Import a denser daily series before training."
        )
    daily: list[DailyObservation] = []
    current = start_date
    while current <= end_date:
        daily.append(by_date.get(current, DailyObservation(current, 0.0, 0.0, 0.0, 0.0)))
        current += timedelta(days=1)
    if len(daily) < MINIMUM_DAILY_OBSERVATIONS:
        raise ForecastDataError(
            f"At least {MINIMUM_DAILY_OBSERVATIONS} daily observations are required; this source has {len(daily)}."
        )
    if sum(item.revenue for item in daily) <= 0:
        raise ForecastDataError("Revenue must contain positive values before a revenue forecast can be trained.")
    summary = {
        "daily_coverage": round(coverage, 4),
        "source_metric_rows": metric_row_count,
        "daily_observations": len(daily),
        "minimum_source_quality_score": MINIMUM_SOURCE_QUALITY_SCORE,
        "minimum_daily_observations": MINIMUM_DAILY_OBSERVATIONS,
    }
    return daily, metric_row_count, str(currencies[0]), summary


def _fingerprint(daily: list[DailyObservation], source_ids: list[str]) -> str:
    payload = {
        "canonical_schema_version": CANONICAL_SCHEMA_VERSION,
        "source_ids": source_ids,
        "daily": [
            {
                "date": observation.metric_date.isoformat(),
                "revenue": round(observation.revenue, 4),
                "spend": round(observation.spend, 4),
                "clicks": round(observation.clicks, 4),
                "conversions": round(observation.conversions, 4),
            }
            for observation in daily
        ],
    }
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _average(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _feature_vector(history: list[DailyObservation], prediction_date: date, time_index: int) -> list[float]:
    if len(history) < 7:
        raise ForecastDataError("Seven historical observations are required to build lag features.")
    recent = history[-7:]
    return [
        float(time_index),
        sin(2 * pi * prediction_date.weekday() / 7),
        cos(2 * pi * prediction_date.weekday() / 7),
        history[-1].revenue,
        history[-7].revenue,
        _average([item.revenue for item in recent]),
        history[-1].spend,
        _average([item.spend for item in recent]),
        history[-1].clicks,
        _average([item.clicks for item in recent]),
        history[-1].conversions,
        _average([item.conversions for item in recent]),
    ]


def _training_matrix(daily: list[DailyObservation]) -> tuple[list[list[float]], list[float]]:
    features: list[list[float]] = []
    targets: list[float] = []
    for index in range(7, len(daily)):
        features.append(_feature_vector(daily[:index], daily[index].metric_date, index))
        targets.append(daily[index].revenue)
    return features, targets


def _metrics(actual: list[float], predicted: list[float]) -> dict[str, float]:
    mape_values = [abs((value - estimate) / value) for value, estimate in zip(actual, predicted) if abs(value) > 1]
    return {
        "mae": round(float(mean_absolute_error(actual, predicted)), 4),
        "rmse": round(float(mean_squared_error(actual, predicted) ** 0.5), 4),
        "mape": round(float(mean(mape_values) * 100) if mape_values else 0.0, 4),
        "bias": round(float(mean([estimate - value for value, estimate in zip(actual, predicted)])), 4),
    }


def _cross_validated_predictions(model: object, features: list[list[float]], targets: list[float]) -> tuple[list[float], list[float]]:
    if len(features) < 28:
        raise ForecastDataError("The selected history is too short for time-series cross-validation.")
    test_size = max(7, min(14, len(features) // 4))
    splitter = TimeSeriesSplit(n_splits=3, test_size=test_size)
    actual: list[float] = []
    predicted: list[float] = []
    for train_indices, test_indices in splitter.split(features):
        fold_model = clone(model)
        fold_x = [features[index] for index in train_indices]
        fold_y = [targets[index] for index in train_indices]
        test_x = [features[index] for index in test_indices]
        fold_model.fit(fold_x, fold_y)
        actual.extend(targets[index] for index in test_indices)
        predicted.extend(float(value) for value in fold_model.predict(test_x))
    return actual, predicted


def _backtest(model: object, features: list[list[float]], targets: list[float]) -> dict[str, float | int]:
    actual, predicted = _cross_validated_predictions(model, features, targets)
    return {**_metrics(actual, predicted), "folds": 3, "test_observations": len(actual)}


def _top_drivers(model: object, features: list[list[float]], targets: list[float]) -> list[dict[str, float | str]]:
    estimator = model.named_steps["model"] if isinstance(model, Pipeline) else model
    if hasattr(estimator, "coef_"):
        coefficients = [float(value) for value in estimator.coef_]
        importances = [abs(value) for value in coefficients]
        directions: list[str | None] = ["positive" if value >= 0 else "negative" for value in coefficients]
        method = "coefficient_magnitude"
    elif hasattr(estimator, "feature_importances_"):
        importances = [float(value) for value in estimator.feature_importances_]
        directions = [None] * len(importances)
        method = "tree_split_importance"
    else:
        # HistGradientBoosting has no native importances; use stable perturbation
        # rather than inventing an explanation.
        baseline = float(mean_absolute_error(targets, model.predict(features)))
        importances = []
        for feature_index in range(len(FEATURE_COLUMNS)):
            perturbed = [row[:] for row in features]
            values = [row[feature_index] for row in features]
            shifted = values[1:] + values[:1]
            for row, value in zip(perturbed, shifted):
                row[feature_index] = value
            importances.append(max(0.0, float(mean_absolute_error(targets, model.predict(perturbed))) - baseline))
        directions = [None] * len(importances)
        method = "permutation_error_impact"
    ranked = sorted(zip(FEATURE_COLUMNS, importances, directions), key=lambda item: item[1], reverse=True)[:5]
    total = sum(value for _, value, _ in ranked) or 1.0
    return [
        {
            "feature": feature,
            "importance": round(value, 6),
            "share": round(value / total, 4),
            "method": method,
            **({"direction": direction} if direction else {}),
        }
        for feature, value, direction in ranked
    ]


def _forecast_points(model: object, daily: list[DailyObservation], horizon_days: int) -> tuple[list[tuple[date, float]], float]:
    history = list(daily)
    points: list[tuple[date, float]] = []
    projected_spend = 0.0
    for step in range(1, horizon_days + 1):
        next_date = history[-1].metric_date + timedelta(days=1)
        feature = _feature_vector(history, next_date, len(history))
        prediction = max(0.0, float(model.predict([feature])[0]))
        recent = history[-7:]
        assumed_spend = _average([item.spend for item in recent])
        assumed_clicks = _average([item.clicks for item in recent])
        assumed_conversions = _average([item.conversions for item in recent])
        history.append(DailyObservation(next_date, prediction, assumed_spend, assumed_clicks, assumed_conversions))
        points.append((next_date, prediction))
        projected_spend += assumed_spend
    return points, projected_spend


def _quantile(values: list[float], percentile: float) -> float:
    if not values:
        raise ForecastDataError("Uncertainty estimation needs at least one validation residual.")
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = floor(position)
    upper = min(lower + 1, len(ordered) - 1)
    if lower == upper:
        return float(ordered[lower])
    return float(ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower))


def _moving_block_residuals(residuals: list[float], horizon_days: int, rng: Random) -> list[float]:
    sampled: list[float] = []
    while len(sampled) < horizon_days:
        start = rng.randrange(len(residuals))
        for offset in range(RESIDUAL_BLOCK_DAYS):
            if len(sampled) >= horizon_days:
                break
            sampled.append(residuals[(start + offset) % len(residuals)])
    return sampled


def _scenario_histogram(values: list[float], bucket_count: int = 8) -> list[dict[str, float | int]]:
    low = min(values)
    high = max(values)
    if high <= low:
        return [{"lower": round(low, 2), "upper": round(high, 2), "count": len(values), "probability": 1.0}]
    width = (high - low) / bucket_count
    counts = [0] * bucket_count
    for value in values:
        index = min(bucket_count - 1, int((value - low) / width))
        counts[index] += 1
    return [
        {
            "lower": round(low + index * width, 2),
            "upper": round(low + (index + 1) * width, 2),
            "count": count,
            "probability": round(count / len(values), 4),
        }
        for index, count in enumerate(counts)
    ]


def _simulate_uncertainty(
    *,
    model: object,
    features: list[list[float]],
    targets: list[float],
    daily: list[DailyObservation],
    horizon_days: int,
    residuals: list[float],
    seed: int,
) -> dict:
    """Create reproducible empirical percentile bands without storing raw paths.

    Each path combines a case-bootstrap refit (parameter uncertainty) with a
    moving block of cross-validated residuals (forecast-error uncertainty).
    We persist the reproducible seed, diagnostics, totals, and quantiles rather
    than 5,000 x horizon raw values.
    """
    if len(residuals) < 28:
        raise ForecastDataError("At least 28 out-of-sample residuals are required to calibrate uncertainty.")

    point_forecast, _ = _forecast_points(model, daily, horizon_days)
    parameter_rng = Random(seed ^ 0x5F3759DF)
    model_curves = [[value for _, value in point_forecast]]
    for _ in range(PARAMETER_BOOTSTRAP_MODELS):
        sample_indices = [parameter_rng.randrange(len(features)) for _ in features]
        bootstrap_model = clone(model)
        bootstrap_model.fit([features[index] for index in sample_indices], [targets[index] for index in sample_indices])
        bootstrap_points, _ = _forecast_points(bootstrap_model, daily, horizon_days)
        model_curves.append([value for _, value in bootstrap_points])

    simulation_rng = Random(seed)
    daily_paths: list[list[float]] = [[] for _ in range(horizon_days)]
    cumulative_paths: list[float] = []
    for _ in range(SIMULATION_PATHS):
        curve = model_curves[simulation_rng.randrange(len(model_curves))]
        innovations = _moving_block_residuals(residuals, horizon_days, simulation_rng)
        path = [max(0.0, estimate + innovation) for estimate, innovation in zip(curve, innovations)]
        for day_index, value in enumerate(path):
            daily_paths[day_index].append(value)
        cumulative_paths.append(sum(path))

    intervals: list[dict[str, date | float]] = []
    for day_index, (forecast_date, _) in enumerate(point_forecast):
        simulated_values = daily_paths[day_index]
        intervals.append(
            {
                "date": forecast_date,
                "p05_revenue": round(_quantile(simulated_values, 0.05), 4),
                "p25_revenue": round(_quantile(simulated_values, 0.25), 4),
                "p50_revenue": round(_quantile(simulated_values, 0.50), 4),
                "p75_revenue": round(_quantile(simulated_values, 0.75), 4),
                "p95_revenue": round(_quantile(simulated_values, 0.95), 4),
            }
        )

    residual_p05 = _quantile(residuals, 0.05)
    residual_p25 = _quantile(residuals, 0.25)
    residual_p75 = _quantile(residuals, 0.75)
    residual_p95 = _quantile(residuals, 0.95)
    central_90_coverage = sum(residual_p05 <= value <= residual_p95 for value in residuals) / len(residuals)
    central_50_coverage = sum(residual_p25 <= value <= residual_p75 for value in residuals) / len(residuals)
    mean_interval_width = _average([float(point["p95_revenue"]) - float(point["p05_revenue"]) for point in intervals])
    mean_interval_width_ratio = _average(
        [
            (float(point["p95_revenue"]) - float(point["p05_revenue"])) / max(float(point["p50_revenue"]), 1.0)
            for point in intervals
        ]
    )
    coverage_score = max(0.0, 100.0 - abs(central_90_coverage - 0.90) * 400.0)
    sample_score = min(100.0, len(residuals) / 42 * 100.0)
    sharpness_score = max(0.0, 100.0 - min(100.0, mean_interval_width_ratio * 400.0))
    confidence_score = round(coverage_score * 0.55 + sample_score * 0.25 + sharpness_score * 0.20)

    total_p05 = _quantile(cumulative_paths, 0.05)
    total_p25 = _quantile(cumulative_paths, 0.25)
    total_p50 = _quantile(cumulative_paths, 0.50)
    total_p75 = _quantile(cumulative_paths, 0.75)
    total_p95 = _quantile(cumulative_paths, 0.95)
    downside_exposure = max(0.0, (total_p50 - total_p05) / max(total_p50, 1.0))
    risk_level = "high" if downside_exposure >= 0.18 else "medium" if downside_exposure >= 0.08 else "low"
    point_total = sum(model_curves[0])

    return {
        "intervals": intervals,
        "confidence_score": confidence_score,
        "risk_level": risk_level,
        "metrics": {
            "method": "case_bootstrap_parameter_ensemble_plus_moving_block_oos_residuals",
            "nominal_central_90_coverage": 0.90,
            "observed_central_90_coverage": round(central_90_coverage, 4),
            "nominal_central_50_coverage": 0.50,
            "observed_central_50_coverage": round(central_50_coverage, 4),
            "residual_sample_count": len(residuals),
            "parameter_bootstrap_models": len(model_curves) - 1,
            "simulation_seed": seed,
            "residual_block_days": RESIDUAL_BLOCK_DAYS,
            "mean_daily_interval_width": round(mean_interval_width, 4),
            "mean_daily_interval_width_ratio": round(mean_interval_width_ratio, 4),
            "confidence_components": {
                "calibration_score": round(coverage_score, 2),
                "residual_sample_score": round(sample_score, 2),
                "interval_sharpness_score": round(sharpness_score, 2),
            },
        },
        "distribution": {
            "horizon_revenue": {
                "p05": round(total_p05, 2),
                "p25": round(total_p25, 2),
                "p50": round(total_p50, 2),
                "p75": round(total_p75, 2),
                "p95": round(total_p95, 2),
            },
            "downside_probability_vs_point_forecast": round(
                sum(value < point_total for value in cumulative_paths) / len(cumulative_paths), 4
            ),
            "downside_exposure_ratio": round(downside_exposure, 4),
            "histogram": _scenario_histogram(cumulative_paths),
        },
        "artifact_metadata": {
            "simulation_seed": seed,
            "simulation_count": SIMULATION_PATHS,
            "parameter_bootstrap_models": len(model_curves) - 1,
            "residuals": [round(value, 6) for value in residuals],
        },
    }


def train_forecast_run(db: Session, forecast_run_id: str) -> dict:
    run = db.get(ForecastRun, forecast_run_id)
    if run is None:
        raise ValueError("Forecast run was not found")
    if run.status == "completed":
        return serialize_forecast_run(run)

    run.status = "running"
    run.started_at = datetime.now(timezone.utc)
    run.error = None
    source_ids = list(run.training_config_json.get("source_ids", []))
    imports = _source_selection(db, run.workspace_id, source_ids)
    source_ids = [data_import.id for data_import in imports]
    daily, metric_row_count, currency, quality_summary = _load_daily_observations(db, run.workspace_id, source_ids)
    snapshot = DataSnapshot(
        id=str(uuid4()),
        workspace_id=run.workspace_id,
        source_import_ids_json=source_ids,
        metric_row_count=metric_row_count,
        daily_observation_count=len(daily),
        start_date=daily[0].metric_date,
        end_date=daily[-1].metric_date,
        reporting_currency=currency,
        data_fingerprint=_fingerprint(daily, source_ids),
        quality_summary_json=quality_summary,
        canonical_schema_version=CANONICAL_SCHEMA_VERSION,
    )
    db.add(snapshot)
    db.flush()
    run.data_snapshot_id = snapshot.id

    features, targets = _training_matrix(daily)
    candidates: list[dict] = []
    factories = _candidate_factories()
    for model_name, factory in factories.items():
        metrics = _backtest(factory(), features, targets)
        candidates.append({"model": model_name, "status": "evaluated", **metrics})
    selected = min(candidates, key=lambda item: (float(item["rmse"]), float(item["mae"]), str(item["model"])))
    selected_model = str(selected["model"])
    final_model = factories[selected_model]()
    final_model.fit(features, targets)
    top_drivers = _top_drivers(final_model, features, targets)
    _, projected_spend = _forecast_points(final_model, daily, run.forecast_horizon_days)
    residual_actual, residual_predicted = _cross_validated_predictions(final_model, features, targets)
    residuals = [actual - predicted for actual, predicted in zip(residual_actual, residual_predicted)]
    simulation_seed = int(
        sha256(
            f"{snapshot.data_fingerprint}:{selected_model}:{run.forecast_horizon_days}:{UNCERTAINTY_VERSION}".encode()
        ).hexdigest()[:8],
        16,
    )
    uncertainty = _simulate_uncertainty(
        model=final_model,
        features=features,
        targets=targets,
        daily=daily,
        horizon_days=run.forecast_horizon_days,
        residuals=residuals,
        seed=simulation_seed,
    )

    artifact = BytesIO()
    joblib.dump(
        {
            "model": final_model,
            "feature_columns": FEATURE_COLUMNS,
            "feature_set_version": FEATURE_SET_VERSION,
            "data_fingerprint": snapshot.data_fingerprint,
            "training_config": run.training_config_json,
            "uncertainty": {
                "version": UNCERTAINTY_VERSION,
                **uncertainty["artifact_metadata"],
            },
        },
        artifact,
    )
    run.selected_model = selected_model
    run.model_version = f"{selected_model}:{PHASE_VERSION}:{run.id[:8]}"
    run.feature_set_version = FEATURE_SET_VERSION
    run.candidate_metrics_json = candidates
    run.evaluation_metrics_json = {key: value for key, value in selected.items() if key not in {"model", "status"}}
    run.top_drivers_json = top_drivers
    run.assumptions_json = {
        "target": "daily workspace revenue",
        "future_spend": "Held at the trailing 7-day average from the selected snapshot.",
        "future_clicks_and_conversions": "Held at their trailing 7-day average for recursive lag features.",
        "uncertainty": "5,000 fixed-seed paths combine case-bootstrap parameter refits with moving blocks of out-of-sample residuals.",
        "intervals": "Daily p05, p25, p50, p75, and p95 values are empirical quantiles of the persisted simulation summary.",
        "candidate_catalog": {
            "evaluated": list(factories),
            "extension_points": ["lightgbm", "catboost", "xgboost", "prophet"],
        },
    }
    run.uncertainty_version = UNCERTAINTY_VERSION
    run.simulation_count = SIMULATION_PATHS
    run.confidence_score = int(uncertainty["confidence_score"])
    run.risk_level = str(uncertainty["risk_level"])
    run.uncertainty_metrics_json = uncertainty["metrics"]
    run.scenario_distribution_json = uncertainty["distribution"]
    run.model_artifact = artifact.getvalue()
    run.model_format = "joblib"
    run.status = "completed"
    run.completed_at = datetime.now(timezone.utc)
    for point in uncertainty["intervals"]:
        db.add(
            ForecastPoint(
                id=str(uuid4()),
                forecast_run_id=run.id,
                forecast_date=point["date"],
                projected_revenue=Decimal(str(point["p50_revenue"])),
                p05_revenue=Decimal(str(point["p05_revenue"])),
                p25_revenue=Decimal(str(point["p25_revenue"])),
                p50_revenue=Decimal(str(point["p50_revenue"])),
                p75_revenue=Decimal(str(point["p75_revenue"])),
                p95_revenue=Decimal(str(point["p95_revenue"])),
            )
        )
    db.flush()
    result = serialize_forecast_run(run)
    result.update(
        {
            "projected_revenue": uncertainty["distribution"]["horizon_revenue"]["p50"],
            "projected_spend": round(projected_spend, 2),
            "forecast_points": len(uncertainty["intervals"]),
            "simulation_count": SIMULATION_PATHS,
        }
    )
    return result


def serialize_forecast_run(run: ForecastRun) -> dict:
    return {
        "id": run.id,
        "job_id": run.job_id,
        "status": run.status,
        "data_snapshot_id": run.data_snapshot_id,
        "forecast_horizon_days": run.forecast_horizon_days,
        "feature_set_version": run.feature_set_version,
        "selected_model": run.selected_model,
        "model_version": run.model_version,
        "candidate_metrics": run.candidate_metrics_json or [],
        "evaluation_metrics": run.evaluation_metrics_json or {},
        "top_drivers": run.top_drivers_json or [],
        "assumptions": run.assumptions_json or {},
        "uncertainty_version": run.uncertainty_version,
        "simulation_count": run.simulation_count,
        "confidence_score": run.confidence_score,
        "risk_level": run.risk_level,
        "uncertainty_metrics": run.uncertainty_metrics_json or {},
        "scenario_distribution": run.scenario_distribution_json or {},
        "error": run.error,
        "created_at": run.created_at,
        "completed_at": run.completed_at,
    }


def trained_forecast(db: Session, workspace_id: str, run_id: str | None = None) -> ForecastResponse:
    statement = select(ForecastRun).where(
        ForecastRun.workspace_id == workspace_id,
        ForecastRun.status == "completed",
    )
    if run_id:
        statement = statement.where(ForecastRun.id == run_id)
    else:
        statement = statement.where(ForecastRun.simulation_count >= SIMULATION_PATHS)
    run = db.scalar(statement.order_by(ForecastRun.completed_at.desc()).limit(1))
    if run is None:
        raise ForecastDataError("No completed trained forecast is available. Train a model from a qualified source first.")
    points = db.scalars(
        select(ForecastPoint)
        .where(ForecastPoint.forecast_run_id == run.id)
        .order_by(ForecastPoint.forecast_date)
    ).all()
    if (
        not points
        or not run.data_snapshot_id
        or not run.model_version
        or not run.selected_model
        or run.uncertainty_version != UNCERTAINTY_VERSION
        or run.simulation_count < SIMULATION_PATHS
        or run.confidence_score is None
        or run.risk_level not in {"low", "medium", "high"}
        or any(
            point.p05_revenue is None
            or point.p25_revenue is None
            or point.p50_revenue is None
            or point.p75_revenue is None
            or point.p95_revenue is None
            for point in points
        )
    ):
        raise ForecastDataError("This run predates calibrated uncertainty. Train it again to produce Phase 5 confidence bands.")
    snapshot = db.get(DataSnapshot, run.data_snapshot_id)
    if snapshot is None:
        raise ForecastDataError("The selected forecast run is missing its data snapshot.")
    projected_revenue = float(run.scenario_distribution_json["horizon_revenue"]["p50"])
    source_ids = snapshot.source_import_ids_json
    historical_spend = db.scalar(
        select(func.sum(MarketingMetric.spend)).where(
            MarketingMetric.workspace_id == workspace_id,
            MarketingMetric.data_import_id.in_(source_ids),
            MarketingMetric.metric_date >= snapshot.end_date - timedelta(days=6),
        )
    )
    projected_spend = float(historical_spend or 0) / 7 * len(points)
    return ForecastResponse(
        run_id=run.id,
        data_snapshot_id=snapshot.id,
        model_version=run.model_version,
        selected_model=run.selected_model,
        feature_set_version=run.feature_set_version,
        horizon_days=len(points),
        projected_revenue=round(projected_revenue, 2),
        projected_spend=round(projected_spend, 2),
        projected_roas=round(projected_revenue / projected_spend, 4) if projected_spend else 0.0,
        projected_profit=round(projected_revenue - projected_spend, 2),
        evaluation_metrics=run.evaluation_metrics_json,
        top_drivers=run.top_drivers_json,
        assumptions=run.assumptions_json,
        uncertainty={
            "uncertainty_version": run.uncertainty_version,
            "simulation_count": run.simulation_count,
            "confidence_score": run.confidence_score,
            "risk_level": run.risk_level,
            "calibration_metrics": run.uncertainty_metrics_json,
            "scenario_distribution": run.scenario_distribution_json,
        },
        series=[
            {
                "date": point.forecast_date,
                "projected_revenue": float(point.projected_revenue),
                "p05_revenue": float(point.p05_revenue),
                "p25_revenue": float(point.p25_revenue),
                "p50_revenue": float(point.p50_revenue),
                "p75_revenue": float(point.p75_revenue),
                "p95_revenue": float(point.p95_revenue),
            }
            for point in points
        ],
        source="phase_5_calibrated",
    )
