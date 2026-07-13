"""Connector contracts and deterministic CSV source detection.

OAuth connector implementations deliberately stop at this contract until the
workspace has provider credentials. CSV is the only active data connector in
Phase 3, which prevents the API from suggesting that ad-platform data is live
when it is not.
"""

from dataclasses import asdict, dataclass
import re
from typing import Iterable


def normalized_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.strip().lower())


@dataclass(frozen=True)
class ConnectorDefinition:
    key: str
    display_name: str
    auth_kind: str
    status: str
    supports_csv_export: bool
    description: str

    def serialize(self) -> dict[str, str | bool]:
        return asdict(self)


CONNECTORS = (
    ConnectorDefinition(
        key="csv",
        display_name="CSV import",
        auth_kind="none",
        status="available",
        supports_csv_export=True,
        description="Validated local CSV import into the canonical marketing warehouse.",
    ),
    ConnectorDefinition(
        key="google_ads",
        display_name="Google Ads",
        auth_kind="oauth",
        status="credentials_required",
        supports_csv_export=True,
        description="OAuth connector contract ready; a secure workspace credential is required.",
    ),
    ConnectorDefinition(
        key="meta_ads",
        display_name="Meta Ads",
        auth_kind="oauth",
        status="credentials_required",
        supports_csv_export=True,
        description="OAuth connector contract ready; a secure workspace credential is required.",
    ),
    ConnectorDefinition(
        key="microsoft_ads",
        display_name="Microsoft Ads",
        auth_kind="oauth",
        status="credentials_required",
        supports_csv_export=True,
        description="OAuth connector contract ready; a secure workspace credential is required.",
    ),
    ConnectorDefinition(
        key="ga4",
        display_name="Google Analytics 4",
        auth_kind="oauth",
        status="credentials_required",
        supports_csv_export=True,
        description="OAuth connector contract ready; a secure workspace credential is required.",
    ),
    ConnectorDefinition(
        key="shopify",
        display_name="Shopify",
        auth_kind="oauth",
        status="credentials_required",
        supports_csv_export=True,
        description="OAuth connector contract ready; a secure workspace credential is required.",
    ),
)


COLUMN_ALIASES: dict[str, set[str]] = {
    "metric_date": {"date", "day", "reportdate", "startdate", "datestart", "dateofevent"},
    "attribution_date": {"attributiondate", "conversiondate", "dateofconversion"},
    "platform": {"platform", "sourceplatform", "channel", "network"},
    "campaign_id": {"campaignid", "campaignidentifier"},
    "campaign_name": {"campaign", "campaignname", "campaignnames", "campaigntitle"},
    "campaign_group": {"campaigngroup", "campaigncategory", "campaignbucket"},
    "currency": {"currency", "currencycode"},
    "timezone": {"timezone", "timezonename", "accounttimezone"},
    "spend": {"spend", "cost", "amountspent", "totalspend", "adspend", "mediaexpense"},
    "impressions": {"impressions", "impression"},
    "clicks": {"clicks", "click", "linkclicks", "allclicks"},
    "conversions": {"conversions", "conversion", "purchases", "purchase", "orders", "transactions"},
    "revenue": {"revenue", "sales", "conversionvalue", "conversionvalues", "purchasevalue", "ordervalue"},
}


def detect_column_mapping(headers: Iterable[str]) -> dict[str, str]:
    """Choose one explicit source column for each canonical field."""
    # Keep the original field name because csv.DictReader uses it as the row key.
    normalized = {normalized_header(header): header for header in headers if header and header.strip()}
    mapping: dict[str, str] = {}
    for canonical_field, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in normalized:
                mapping[canonical_field] = normalized[alias]
                break
    return mapping


def detect_provider(filename: str, headers: Iterable[str], mapping: dict[str, str]) -> str:
    filename_key = normalized_header(filename)
    header_keys = {normalized_header(header) for header in headers if header}
    combined = " ".join([filename_key, *header_keys])
    if "googleads" in combined or {"cost", "campaignid", "clicks"}.issubset(header_keys):
        return "google_ads"
    if any(token in combined for token in ("facebook", "metaads", "adset", "amountspent")):
        return "meta_ads"
    if any(token in combined for token in ("microsoftads", "bingads", "msads")):
        return "microsoft_ads"
    if any(token in combined for token in ("googleanalytics", "ga4", "ga4property")):
        return "ga4"
    if any(token in combined for token in ("shopify", "ordername", "lineitem")):
        return "shopify"
    if mapping.get("platform"):
        return "csv"
    return "csv"


def source_profile(filename: str, headers: list[str], mapping: dict[str, str]) -> dict[str, object]:
    provider = detect_provider(filename, headers, mapping)
    known_headers = set(mapping.values())
    return {
        "detected_provider": provider,
        "headers": [header.strip() for header in headers],
        "mapped_fields": mapping,
        "unmapped_headers": [header for header in headers if header not in known_headers],
        "required_fields": ["metric_date"],
        "available_metrics": [field for field in ("spend", "impressions", "clicks", "conversions", "revenue") if field in mapping],
    }
