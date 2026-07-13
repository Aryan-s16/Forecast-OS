"""Load the committed ForecastOS pickle and write fresh probabilistic predictions."""

from __future__ import annotations

import argparse
import csv
import json
import pickle
from pathlib import Path

from submission_model import RevenueRoasForecaster


OUTPUT_COLUMNS = (
    "row_id",
    "date",
    "channel",
    "campaign",
    "campaign_group",
    "predicted_revenue",
    "revenue_p05",
    "revenue_p50",
    "revenue_p95",
    "predicted_roas",
    "roas_p05",
    "roas_p50",
    "roas_p95",
)


def formatted(value: float) -> str:
    return f"{value:.6f}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Write ForecastOS revenue and ROAS prediction intervals.")
    parser.add_argument("--features", required=True, type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    payload = json.loads(args.features.read_text(encoding="utf-8"))
    rows = payload.get("rows", [])
    if not rows:
        raise ValueError("Feature file contains no rows.")
    with args.model.open("rb") as handle:
        model = pickle.load(handle)
    if not isinstance(model, RevenueRoasForecaster):
        raise TypeError("The supplied model is not a ForecastOS RevenueRoasForecaster artifact.")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS)
        writer.writeheader()
        for row in rows:
            prediction = model.predict(row)
            writer.writerow(
                {
                    "row_id": row["row_id"],
                    "date": row["date"],
                    "channel": row["channel"],
                    "campaign": row["campaign"],
                    "campaign_group": row["campaign_group"],
                    "predicted_revenue": formatted(prediction["revenue_p50"]),
                    "revenue_p05": formatted(prediction["revenue_p05"]),
                    "revenue_p50": formatted(prediction["revenue_p50"]),
                    "revenue_p95": formatted(prediction["revenue_p95"]),
                    "predicted_roas": formatted(prediction["roas_p50"]),
                    "roas_p05": formatted(prediction["roas_p05"]),
                    "roas_p50": formatted(prediction["roas_p50"]),
                    "roas_p95": formatted(prediction["roas_p95"]),
                }
            )
    print(f"Done. Wrote {len(rows)} predictions to {args.output}")


if __name__ == "__main__":
    main()
