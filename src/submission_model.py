"""Portable, deterministic revenue and ROAS model used by the hackathon runner.

The artifact is deliberately implemented with the Python standard library only.
That keeps ``pickle/model.pkl`` loadable in the clean Python environment used by
the scoring pipeline and removes any runtime package-download requirement.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import exp, log
from statistics import mean, median, pstdev
from typing import Any


FEATURE_NAMES = (
    "spend",
    "impressions",
    "clicks",
    "conversions",
    "day_of_week_sin",
    "day_of_week_cos",
    "month_sin",
    "month_cos",
)
Z_90 = 1.6448536269514722


def number(value: Any) -> float:
    """Return a finite, non-negative-friendly numeric input without raising."""
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return 0.0
    return parsed if parsed == parsed else 0.0


def _solve_linear_system(matrix: list[list[float]], vector: list[float]) -> list[float]:
    """Solve a small dense system with partial pivoting, without NumPy."""
    size = len(vector)
    augmented = [row[:] + [vector[index]] for index, row in enumerate(matrix)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(augmented[row][column]))
        if abs(augmented[pivot][column]) < 1e-12:
            raise ValueError("Training matrix is singular.")
        augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        divisor = augmented[column][column]
        augmented[column] = [item / divisor for item in augmented[column]]
        for row in range(size):
            if row == column:
                continue
            factor = augmented[row][column]
            augmented[row] = [
                value - factor * basis
                for value, basis in zip(augmented[row], augmented[column])
            ]
    return [augmented[row][-1] for row in range(size)]


@dataclass
class RevenueRoasForecaster:
    """A regularized log-revenue model with deterministic prediction intervals."""

    feature_means: list[float]
    feature_scales: list[float]
    coefficients: list[float]
    residual_log_std: float
    roas_residual_log_std: float
    median_roas: float
    category_offsets: dict[str, float]
    training_rows: int
    artifact_version: str = "forecastos-hackathon.v1"

    @classmethod
    def fit(cls, rows: list[dict[str, Any]]) -> "RevenueRoasForecaster":
        training_rows = [row for row in rows if row.get("target_revenue") is not None]
        if len(training_rows) < 12:
            raise ValueError("At least 12 rows with a revenue target are required to train the submission model.")

        raw_features = [[number(row.get(name)) for name in FEATURE_NAMES] for row in training_rows]
        targets = [log(max(number(row["target_revenue"]), 0.0) + 1.0) for row in training_rows]
        means = [mean(values) for values in zip(*raw_features)]
        scales = [max(pstdev(values), 1.0) for values in zip(*raw_features)]
        design = [[1.0] + [(value - center) / scale for value, center, scale in zip(row, means, scales)] for row in raw_features]

        width = len(design[0])
        gram = [[0.0 for _ in range(width)] for _ in range(width)]
        response = [0.0 for _ in range(width)]
        for row, target in zip(design, targets):
            for left in range(width):
                response[left] += row[left] * target
                for right in range(width):
                    gram[left][right] += row[left] * row[right]
        for index in range(1, width):
            gram[index][index] += 0.35
        coefficients = _solve_linear_system(gram, response)

        base_predictions = [sum(weight * value for weight, value in zip(coefficients, row)) for row in design]
        residuals = [target - prediction for target, prediction in zip(targets, base_predictions)]
        residual_std = max(pstdev(residuals), 0.08)

        grouped_residuals: dict[str, list[float]] = {}
        for row, residual in zip(training_rows, residuals):
            key = _preferred_category_key(row)
            if key:
                grouped_residuals.setdefault(key, []).append(residual)
        category_offsets = {
            key: sum(values) / (len(values) + 5.0)
            for key, values in grouped_residuals.items()
            if len(values) >= 3
        }

        observed_roas = [
            max(number(row["target_revenue"]), 0.01) / max(number(row.get("spend")), 1.0)
            for row in training_rows
        ]
        roas_logs = [log(value) for value in observed_roas]
        return cls(
            feature_means=means,
            feature_scales=scales,
            coefficients=coefficients,
            residual_log_std=residual_std,
            roas_residual_log_std=max(pstdev(roas_logs), 0.12),
            median_roas=max(median(observed_roas), 0.01),
            category_offsets=category_offsets,
            training_rows=len(training_rows),
        )

    def predict(self, row: dict[str, Any]) -> dict[str, float]:
        raw = [number(row.get(name)) for name in FEATURE_NAMES]
        standardized = [(value - center) / scale for value, center, scale in zip(raw, self.feature_means, self.feature_scales)]
        log_revenue = self.coefficients[0] + sum(
            weight * value for weight, value in zip(self.coefficients[1:], standardized)
        )
        category_key = _preferred_category_key(row)
        log_revenue += self.category_offsets.get(category_key, 0.0)
        revenue_p50 = max(exp(log_revenue) - 1.0, 0.01)
        revenue_p05 = max(exp(log_revenue - Z_90 * self.residual_log_std) - 1.0, 0.0)
        revenue_p95 = max(exp(log_revenue + Z_90 * self.residual_log_std) - 1.0, revenue_p50)

        spend = number(row.get("spend"))
        roas_p50 = revenue_p50 / spend if spend > 0 else self.median_roas
        roas_p05 = max(roas_p50 * exp(-Z_90 * self.roas_residual_log_std), 0.0)
        roas_p95 = max(roas_p50 * exp(Z_90 * self.roas_residual_log_std), roas_p50)
        return {
            "revenue_p05": revenue_p05,
            "revenue_p50": revenue_p50,
            "revenue_p95": revenue_p95,
            "roas_p05": roas_p05,
            "roas_p50": roas_p50,
            "roas_p95": roas_p95,
        }


def _preferred_category_key(row: dict[str, Any]) -> str:
    for name in ("channel", "campaign_group", "campaign"):
        value = str(row.get(name) or "").strip().casefold()
        if value:
            return f"{name}:{value}"
    return ""
