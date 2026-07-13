"""Read any CSV files in a directory and produce model-ready, portable features."""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import datetime
from math import cos, pi, sin
from pathlib import Path
from typing import Any, Iterable


ALIASES = {
    "row_id": ("row_id", "id", "record_id"),
    "date": ("date", "day", "report_date", "transaction_date"),
    "channel": ("channel", "platform", "source", "source_medium", "medium"),
    "campaign": ("campaign", "campaign_name", "campaign_id"),
    "campaign_group": ("campaign_group", "campaign_type", "campaign_type_name", "ad_group"),
    "spend": ("spend", "cost", "ad_spend", "media_cost", "amount_spent"),
    "impressions": ("impressions", "impression"),
    "clicks": ("clicks", "click"),
    "conversions": ("conversions", "conversion", "purchases", "transactions", "orders"),
    "target_revenue": ("revenue", "sales_revenue", "sales", "purchase_revenue", "conversion_value", "total_sales"),
}


def normalise_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().casefold()).strip("_")


def parse_number(value: str | None) -> float:
    if value is None:
        return 0.0
    cleaned = str(value).strip().replace(",", "").replace("$", "").replace("%", "")
    try:
        parsed = float(cleaned)
    except ValueError:
        return 0.0
    return parsed if parsed == parsed else 0.0


def parse_date(value: str) -> datetime | None:
    value = value.strip()
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        pass
    for pattern in ("%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%Y%m%d"):
        try:
            return datetime.strptime(value, pattern)
        except ValueError:
            continue
    return None


def _value(row: dict[str, str], name: str) -> str | None:
    for alias in ALIASES[name]:
        if alias in row and row[alias] not in (None, ""):
            return row[alias]
    return None


def canonicalise_row(raw_row: dict[str, str], source_file: str, row_number: int) -> dict[str, Any]:
    row = {normalise_header(key): value for key, value in raw_row.items() if key is not None}
    raw_date = _value(row, "date") or ""
    parsed_date = parse_date(raw_date)
    day_of_week = parsed_date.weekday() if parsed_date else 0
    month = parsed_date.month if parsed_date else 1
    target = _value(row, "target_revenue")
    return {
        "row_id": str(_value(row, "row_id") or f"{source_file}:{row_number}"),
        "date": parsed_date.date().isoformat() if parsed_date else raw_date,
        "channel": str(_value(row, "channel") or ""),
        "campaign": str(_value(row, "campaign") or ""),
        "campaign_group": str(_value(row, "campaign_group") or ""),
        "spend": parse_number(_value(row, "spend")),
        "impressions": parse_number(_value(row, "impressions")),
        "clicks": parse_number(_value(row, "clicks")),
        "conversions": parse_number(_value(row, "conversions")),
        "day_of_week_sin": sin(2 * pi * day_of_week / 7),
        "day_of_week_cos": cos(2 * pi * day_of_week / 7),
        "month_sin": sin(2 * pi * (month - 1) / 12),
        "month_cos": cos(2 * pi * (month - 1) / 12),
        "target_revenue": parse_number(target) if target is not None else None,
        "source_file": source_file,
    }


def csv_paths(data_dir: Path) -> list[Path]:
    return sorted(path for path in data_dir.rglob("*") if path.is_file() and path.suffix.casefold() == ".csv")


def feature_rows(paths: Iterable[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        with path.open("r", encoding="utf-8-sig", newline="", errors="replace") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                continue
            for row_number, row in enumerate(reader, start=2):
                if any(str(value or "").strip() for value in row.values()):
                    rows.append(canonicalise_row(row, path.name, row_number))
    return rows


def build_payload(data_dir: Path) -> dict[str, Any]:
    if not data_dir.is_dir():
        raise ValueError(f"Data directory does not exist: {data_dir}")
    paths = csv_paths(data_dir)
    if not paths:
        raise ValueError(f"No CSV files found in data directory: {data_dir}")
    rows = feature_rows(paths)
    if not rows:
        raise ValueError("No non-empty input rows were found in the CSV files.")
    return {"schema_version": "forecastos-submission-features.v1", "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description="Create ForecastOS hackathon prediction features from CSV inputs.")
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    payload = build_payload(args.data_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print(f"Generated {len(payload['rows'])} feature rows from {args.data_dir}.")


if __name__ == "__main__":
    main()
