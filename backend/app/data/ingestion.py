"""CSV validation, normalization, and canonical warehouse writing for Phase 3."""

import csv
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import io
import json
import re
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.data.connectors import detect_column_mapping, source_profile
from app.data.storage import read_raw_file
from app.models.tables import DataImport, MarketingMetric, ValidationFinding


TRANSFORMATION_VERSION = "phase-3.0.0"
CANONICAL_SCHEMA_VERSION = "marketing_daily.v1"
METRIC_FIELDS = ("spend", "impressions", "clicks", "conversions", "revenue")
MONEY_FIELDS = {"spend", "revenue"}
COUNT_FIELDS = {"impressions", "clicks"}


def _add_finding(
    db: Session,
    data_import: DataImport,
    *,
    severity: str,
    code: str,
    message: str,
    decision: str,
    row_number: int | None = None,
    field: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        ValidationFinding(
            id=str(uuid4()),
            workspace_id=data_import.workspace_id,
            data_import_id=data_import.id,
            row_number=row_number,
            severity=severity,
            field=field,
            code=code,
            message=message,
            decision=decision,
            metadata_json=metadata or {},
        )
    )


def _value(row: dict[str | None, Any], mapping: dict[str, str], field: str) -> str:
    column = mapping.get(field)
    value = row.get(column) if column else None
    return "" if value is None else str(value).strip()


def _parse_decimal(value: str) -> tuple[Decimal | None, bool]:
    """Return value and whether an empty source value used the zero default."""
    if not value:
        return Decimal("0"), True
    normalized = value.strip().replace(",", "")
    negative_parentheses = normalized.startswith("(") and normalized.endswith(")")
    normalized = normalized.strip("()")
    normalized = re.sub(r"[^0-9.\-]", "", normalized)
    if negative_parentheses and not normalized.startswith("-"):
        normalized = f"-{normalized}"
    if not normalized or normalized in {"-", ".", "-."}:
        return None, False
    try:
        return Decimal(normalized), False
    except InvalidOperation:
        return None, False


def _parse_metric(
    db: Session,
    data_import: DataImport,
    row_number: int,
    field: str,
    value: str,
) -> Decimal | None:
    parsed, used_default = _parse_decimal(value)
    if parsed is None:
        _add_finding(
            db,
            data_import,
            severity="error",
            field=field,
            code="invalid_numeric",
            message=f"{field} could not be parsed as a number.",
            decision="row_rejected",
            row_number=row_number,
            metadata={"raw_value": value},
        )
        return None
    if used_default:
        _add_finding(
            db,
            data_import,
            severity="warning",
            field=field,
            code="missing_metric_defaulted",
            message=f"Blank {field} was normalized to 0 under the missing-value policy.",
            decision="defaulted_to_zero",
            row_number=row_number,
        )
    if field != "revenue" and parsed < 0:
        _add_finding(
            db,
            data_import,
            severity="error",
            field=field,
            code="negative_metric",
            message=f"{field} cannot be negative in the canonical daily schema.",
            decision="row_rejected",
            row_number=row_number,
        )
        return None
    if field in COUNT_FIELDS and parsed != parsed.to_integral_value():
        _add_finding(
            db,
            data_import,
            severity="error",
            field=field,
            code="non_integer_count",
            message=f"{field} must be a whole number.",
            decision="row_rejected",
            row_number=row_number,
        )
        return None
    return parsed


def _parse_date(value: str, timezone_name: str) -> date | None:
    if not value:
        return None
    raw_value = value.strip()
    try:
        parsed = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
        if "T" in raw_value or " " in raw_value:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=ZoneInfo(timezone_name))
            return parsed.astimezone(timezone.utc).date()
        return parsed.date()
    except ValueError:
        pass
    for fmt in ("%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(raw_value, fmt).date()
        except ValueError:
            continue
    return None


def _timezone_for_row(
    db: Session,
    data_import: DataImport,
    row_number: int,
    value: str,
) -> str:
    timezone_name = value or "UTC"
    try:
        ZoneInfo(timezone_name)
        return timezone_name
    except ZoneInfoNotFoundError:
        _add_finding(
            db,
            data_import,
            severity="warning",
            field="timezone",
            code="invalid_timezone_defaulted",
            message=f"Timezone '{timezone_name}' is unknown and was normalized to UTC.",
            decision="defaulted_to_utc",
            row_number=row_number,
        )
        return "UTC"


def _currency_for_row(
    db: Session,
    data_import: DataImport,
    row_number: int,
    value: str,
) -> tuple[str, str, Decimal]:
    settings = get_settings()
    source_currency = (value or settings.reporting_currency).upper()
    if not re.fullmatch(r"[A-Z]{3}", source_currency):
        _add_finding(
            db,
            data_import,
            severity="warning",
            field="currency",
            code="invalid_currency_defaulted",
            message=f"Currency '{value}' is invalid and was normalized to {settings.reporting_currency.upper()}.",
            decision="defaulted_to_reporting_currency",
            row_number=row_number,
        )
        source_currency = settings.reporting_currency.upper()
    rate = settings.exchange_rates.get(source_currency)
    if rate is None:
        _add_finding(
            db,
            data_import,
            severity="warning",
            field="currency",
            code="currency_conversion_unavailable",
            message=f"No configured conversion rate exists for {source_currency}; financial values remain in {source_currency}.",
            decision="preserved_in_source_currency",
            row_number=row_number,
        )
        return source_currency, source_currency, Decimal("1")
    return settings.reporting_currency.upper(), source_currency, Decimal(str(rate))


def _campaign_group(campaign_name: str, explicit_group: str) -> str:
    if explicit_group:
        return re.sub(r"\s+", " ", explicit_group.strip().lower())[:120]
    label = campaign_name.lower()
    for needle, group in (
        ("brand", "branded"),
        ("remarket", "retargeting"),
        ("retarget", "retargeting"),
        ("shopping", "shopping"),
        ("video", "video"),
        ("prospect", "prospecting"),
    ):
        if needle in label:
            return group
    return "uncategorized"


def _campaign_key(campaign_id: str, campaign_name: str) -> str:
    raw_value = campaign_id or campaign_name or "unattributed"
    key = re.sub(r"[^a-z0-9]+", "-", raw_value.lower()).strip("-")
    return key[:255] or "unattributed"


def _row_hash(row: dict[str | None, Any]) -> str:
    stable_row = {str(key): "" if value is None else str(value).strip() for key, value in row.items()}
    return sha256(json.dumps(stable_row, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _fingerprint(values: dict[str, Any]) -> str:
    stable = json.dumps(values, sort_keys=True, default=str, separators=(",", ":"))
    return sha256(stable.encode()).hexdigest()


def _quality_score(total_rows: int, rejected_rows: int, duplicate_rows: int, warnings: int) -> int:
    if total_rows == 0:
        return 0
    rejected_penalty = 70 * (rejected_rows / total_rows)
    duplicate_penalty = 10 * (duplicate_rows / total_rows)
    warning_penalty = 20 * min(1, warnings / total_rows)
    return max(0, min(100, round(100 - rejected_penalty - duplicate_penalty - warning_penalty)))


def _finish_import(
    db: Session,
    data_import: DataImport,
    *,
    total_rows: int,
    accepted_rows: int,
    rejected_rows: int,
    duplicate_rows: int,
    errors: int,
    warnings: int,
) -> dict[str, Any]:
    # Count the persisted decision records rather than only the local counters:
    # every validation pathway then contributes to the quality result.
    db.flush()
    errors = int(
        db.scalar(
            select(func.count()).select_from(ValidationFinding).where(
                ValidationFinding.data_import_id == data_import.id,
                ValidationFinding.severity == "error",
            )
        )
        or 0
    )
    warnings = int(
        db.scalar(
            select(func.count()).select_from(ValidationFinding).where(
                ValidationFinding.data_import_id == data_import.id,
                ValidationFinding.severity == "warning",
            )
        )
        or 0
    )
    score = _quality_score(total_rows, rejected_rows, duplicate_rows, warnings)
    data_import.total_rows = total_rows
    data_import.accepted_rows = accepted_rows
    data_import.rejected_rows = rejected_rows
    data_import.duplicate_rows = duplicate_rows
    data_import.data_quality_score = score
    data_import.status = "completed" if not (errors or warnings or rejected_rows or duplicate_rows) else "completed_with_findings"
    data_import.completed_at = datetime.now(timezone.utc)
    data_import.validation_summary_json = {
        "total_rows": total_rows,
        "accepted_rows": accepted_rows,
        "rejected_rows": rejected_rows,
        "duplicate_rows": duplicate_rows,
        "errors": errors,
        "warnings": warnings,
        "missing_value_policy": "Blank mapped metrics become 0 with a warning; rows without a valid date or numeric metric are rejected.",
        "duplicate_policy": "Exact canonical rows are skipped within and across source imports.",
        "currency_policy": "Configured reference rates convert financial values to the reporting currency; unknown rates preserve source currency and record a warning.",
    }
    return {
        "import_id": data_import.id,
        "status": data_import.status,
        "data_quality_score": score,
        "accepted_rows": accepted_rows,
        "rejected_rows": rejected_rows,
        "duplicate_rows": duplicate_rows,
        "transformation_version": data_import.transformation_version,
        "canonical_schema_version": data_import.canonical_schema_version,
    }


def process_csv_import(db: Session, data_import_id: str) -> dict[str, Any]:
    """Process exactly one raw file. Calling it again is safe after completion."""
    data_import = db.get(DataImport, data_import_id)
    if data_import is None:
        raise ValueError("Data import was not found")
    if data_import.status in {"completed", "completed_with_findings"}:
        return {
            "import_id": data_import.id,
            "status": data_import.status,
            "data_quality_score": data_import.data_quality_score,
            "accepted_rows": data_import.accepted_rows,
            "rejected_rows": data_import.rejected_rows,
            "duplicate_rows": data_import.duplicate_rows,
            "transformation_version": data_import.transformation_version,
            "canonical_schema_version": data_import.canonical_schema_version,
        }

    data_import.status = "processing"
    raw_payload = read_raw_file(data_import.raw_storage_key)
    try:
        raw_text = raw_payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        _add_finding(
            db,
            data_import,
            severity="error",
            code="unsupported_encoding",
            message="CSV must use UTF-8 encoding.",
            decision="import_completed_without_rows",
        )
        data_import.source_profile_json = {"detected_provider": "csv", "headers": [], "mapped_fields": {}}
        return _finish_import(db, data_import, total_rows=0, accepted_rows=0, rejected_rows=0, duplicate_rows=0, errors=1, warnings=0)

    reader = csv.DictReader(io.StringIO(raw_text))
    headers = [header for header in (reader.fieldnames or []) if header and header.strip()]
    mapping = detect_column_mapping(headers)
    profile = source_profile(data_import.source_name, headers, mapping)
    data_import.provider = str(profile["detected_provider"])
    data_import.source_profile_json = profile
    data_import.column_mapping_json = mapping

    errors = 0
    warnings = 0
    if not headers:
        _add_finding(
            db,
            data_import,
            severity="error",
            code="missing_header_row",
            message="CSV does not contain a usable header row.",
            decision="import_completed_without_rows",
        )
        return _finish_import(db, data_import, total_rows=0, accepted_rows=0, rejected_rows=0, duplicate_rows=0, errors=1, warnings=0)
    if "metric_date" not in mapping:
        _add_finding(
            db,
            data_import,
            severity="error",
            field="metric_date",
            code="missing_required_column",
            message="A date column is required (for example: date, day, or report date).",
            decision="import_completed_without_rows",
        )
        return _finish_import(db, data_import, total_rows=0, accepted_rows=0, rejected_rows=0, duplicate_rows=0, errors=1, warnings=0)
    if not any(field in mapping for field in METRIC_FIELDS):
        _add_finding(
            db,
            data_import,
            severity="error",
            code="missing_metric_columns",
            message="At least one canonical metric column (spend, impressions, clicks, conversions, or revenue) is required.",
            decision="import_completed_without_rows",
        )
        return _finish_import(db, data_import, total_rows=0, accepted_rows=0, rejected_rows=0, duplicate_rows=0, errors=1, warnings=0)

    total_rows = accepted_rows = rejected_rows = duplicate_rows = 0
    seen_fingerprints: set[str] = set()
    for row_number, row in enumerate(reader, start=2):
        if not any(str(value).strip() for value in row.values() if value is not None):
            continue
        total_rows += 1
        timezone_name = _timezone_for_row(db, data_import, row_number, _value(row, mapping, "timezone"))
        metric_date = _parse_date(_value(row, mapping, "metric_date"), timezone_name)
        attribution_date = _parse_date(_value(row, mapping, "attribution_date"), timezone_name) or metric_date
        if metric_date is None:
            _add_finding(
                db,
                data_import,
                severity="error",
                field="metric_date",
                code="invalid_date",
                message="A valid metric date is required.",
                decision="row_rejected",
                row_number=row_number,
                metadata={"raw_value": _value(row, mapping, "metric_date")},
            )
            errors += 1
            rejected_rows += 1
            continue

        metrics: dict[str, Decimal] = {}
        row_is_invalid = False
        for field in METRIC_FIELDS:
            if field not in mapping:
                metrics[field] = Decimal("0")
                continue
            metric = _parse_metric(db, data_import, row_number, field, _value(row, mapping, field))
            if metric is None:
                errors += 1
                row_is_invalid = True
            else:
                metrics[field] = metric
                if not _value(row, mapping, field):
                    warnings += 1
        if row_is_invalid:
            rejected_rows += 1
            continue

        currency, source_currency, exchange_rate = _currency_for_row(
            db, data_import, row_number, _value(row, mapping, "currency")
        )
        if currency == source_currency and source_currency != get_settings().reporting_currency.upper():
            warnings += 1
        for field in MONEY_FIELDS:
            metrics[field] *= exchange_rate
        campaign_id = _value(row, mapping, "campaign_id") or None
        campaign_name = _value(row, mapping, "campaign_name") or campaign_id or "Unattributed"
        platform = (_value(row, mapping, "platform") or data_import.provider).lower().replace(" ", "_")[:40]
        canonical_values = {
            "metric_date": metric_date,
            "attribution_date": attribution_date,
            "platform": platform,
            "campaign_id": campaign_id,
            "campaign_name": campaign_name,
            "currency": currency,
            "spend": metrics["spend"],
            "impressions": metrics["impressions"],
            "clicks": metrics["clicks"],
            "conversions": metrics["conversions"],
            "revenue": metrics["revenue"],
        }
        fingerprint = _fingerprint(canonical_values)
        already_imported = fingerprint in seen_fingerprints or db.scalar(
            select(MarketingMetric.id)
            .where(
                MarketingMetric.workspace_id == data_import.workspace_id,
                MarketingMetric.record_fingerprint == fingerprint,
            )
            .limit(1)
        )
        if already_imported:
            _add_finding(
                db,
                data_import,
                severity="warning",
                code="duplicate_canonical_row",
                message="An identical canonical daily row already exists and was not written again.",
                decision="duplicate_skipped",
                row_number=row_number,
                metadata={"record_fingerprint": fingerprint},
            )
            warnings += 1
            duplicate_rows += 1
            seen_fingerprints.add(fingerprint)
            continue
        seen_fingerprints.add(fingerprint)
        db.add(
            MarketingMetric(
                id=str(uuid4()),
                workspace_id=data_import.workspace_id,
                data_import_id=data_import.id,
                transformation_version=TRANSFORMATION_VERSION,
                metric_date=metric_date,
                attribution_date=attribution_date or metric_date,
                platform=platform,
                campaign_id=campaign_id,
                campaign_name=campaign_name[:255],
                campaign_key=_campaign_key(campaign_id or "", campaign_name),
                campaign_group=_campaign_group(campaign_name, _value(row, mapping, "campaign_group")),
                currency=currency,
                source_currency=source_currency,
                exchange_rate=exchange_rate,
                timezone=timezone_name,
                spend=metrics["spend"],
                impressions=int(metrics["impressions"]),
                clicks=int(metrics["clicks"]),
                conversions=metrics["conversions"],
                revenue=metrics["revenue"],
                record_fingerprint=fingerprint,
                raw_row_hash=_row_hash(row),
                source_row_number=row_number,
            )
        )
        accepted_rows += 1

    return _finish_import(
        db,
        data_import,
        total_rows=total_rows,
        accepted_rows=accepted_rows,
        rejected_rows=rejected_rows,
        duplicate_rows=duplicate_rows,
        errors=errors,
        warnings=warnings,
    )
