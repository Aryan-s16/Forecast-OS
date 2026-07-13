"""Phase 7 evidence bundles, specialist reasoning, and supervisor synthesis."""

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.llm.providers import ProviderError, configured_model, configured_provider
from app.models.tables import DataImport, DataSnapshot, ForecastRun, IntelligenceRun, OptimizationRun


INTELLIGENCE_VERSION = "phase-7.0.0"
PROMPT_VERSION = "grounded-brief.v1"
SPECIALISTS = ("finance", "growth", "risk", "marketing")


class IntelligenceDataError(ValueError):
    """A user-correctable provenance or evidence selection error."""


AGENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "recommendations", "cautions"],
    "properties": {
        "summary": {"type": "string"},
        "recommendations": {
            "type": "array",
            "minItems": 1,
            "maxItems": 3,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["title", "detail", "owner", "priority", "citations"],
                "properties": {
                    "title": {"type": "string"},
                    "detail": {"type": "string"},
                    "owner": {"type": "string"},
                    "priority": {"type": "string", "enum": ["high", "medium", "low"]},
                    "citations": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                },
            },
        },
        "cautions": {"type": "array", "items": {"type": "string"}},
    },
}

SUPERVISOR_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["executive_summary", "prioritized_plan", "conflicts"],
    "properties": {
        "executive_summary": {"type": "string"},
        "prioritized_plan": {
            "type": "array",
            "minItems": 1,
            "maxItems": 5,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["title", "detail", "owner", "priority", "citations"],
                "properties": {
                    "title": {"type": "string"},
                    "detail": {"type": "string"},
                    "owner": {"type": "string"},
                    "priority": {"type": "string", "enum": ["high", "medium", "low"]},
                    "citations": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                },
            },
        },
        "conflicts": {"type": "array", "items": {"type": "string"}},
    },
}


def _selected_records(
    db: Session, workspace_id: str, forecast_run_id: str, optimization_run_id: str
) -> tuple[ForecastRun, OptimizationRun, DataSnapshot, list[DataImport]]:
    forecast = db.get(ForecastRun, forecast_run_id)
    if (
        forecast is None
        or forecast.workspace_id != workspace_id
        or forecast.status != "completed"
        or forecast.simulation_count < 5_000
        or not forecast.data_snapshot_id
    ):
        raise IntelligenceDataError("Select a completed Phase 5 calibrated forecast before creating an intelligence brief.")
    optimization = db.get(OptimizationRun, optimization_run_id)
    if (
        optimization is None
        or optimization.workspace_id != workspace_id
        or optimization.status != "completed"
        or optimization.forecast_run_id != forecast.id
        or optimization.data_snapshot_id != forecast.data_snapshot_id
    ):
        raise IntelligenceDataError("Select a completed optimization linked to the same calibrated forecast and immutable snapshot.")
    snapshot = db.get(DataSnapshot, forecast.data_snapshot_id)
    if snapshot is None:
        raise IntelligenceDataError("The selected forecast is missing its immutable data snapshot.")
    sources = db.scalars(
        select(DataImport).where(
            DataImport.workspace_id == workspace_id,
            DataImport.id.in_(snapshot.source_import_ids_json),
        )
    ).all()
    if len(sources) != len(snapshot.source_import_ids_json):
        raise IntelligenceDataError("The immutable snapshot is missing one or more source provenance records.")
    return forecast, optimization, snapshot, sorted(sources, key=lambda source: source.id)


def build_evidence_bundle(
    db: Session, workspace_id: str, forecast_run_id: str, optimization_run_id: str
) -> dict[str, Any]:
    forecast, optimization, snapshot, sources = _selected_records(db, workspace_id, forecast_run_id, optimization_run_id)
    horizon = forecast.scenario_distribution_json.get("horizon_revenue", {})
    evidence = [
        {
            "id": f"forecast:{forecast.id}",
            "kind": "calibrated_forecast",
            "facts": {
                "forecast_run_id": forecast.id,
                "model_version": forecast.model_version,
                "selected_model": forecast.selected_model,
                "horizon_days": forecast.forecast_horizon_days,
                "confidence_score": forecast.confidence_score,
                "risk_level": forecast.risk_level,
                "simulation_count": forecast.simulation_count,
                "horizon_revenue": {key: horizon.get(key) for key in ("p05", "p50", "p95")},
                "observed_central_90_coverage": forecast.uncertainty_metrics_json.get("observed_central_90_coverage"),
            },
        },
        {
            "id": f"optimization:{optimization.id}",
            "kind": "constrained_optimization",
            "facts": {
                "optimization_run_id": optimization.id,
                "objective": optimization.objective,
                "total_budget": float(optimization.total_budget),
                "approval_status": optimization.approval_status,
                "projected_revenue": optimization.recommendation_json.get("projected_revenue"),
                "projected_roas": optimization.recommendation_json.get("projected_roas"),
                "projected_media_contribution": optimization.recommendation_json.get("projected_media_contribution"),
                "projected_cac": optimization.recommendation_json.get("projected_cac"),
                "allocation": optimization.recommendation_json.get("allocation", []),
                "assumptions": optimization.assumptions_json,
            },
        },
        {
            "id": f"snapshot:{snapshot.id}",
            "kind": "immutable_data_snapshot",
            "facts": {
                "data_snapshot_id": snapshot.id,
                "data_fingerprint": snapshot.data_fingerprint,
                "metric_row_count": snapshot.metric_row_count,
                "daily_observation_count": snapshot.daily_observation_count,
                "start_date": snapshot.start_date.isoformat(),
                "end_date": snapshot.end_date.isoformat(),
                "reporting_currency": snapshot.reporting_currency,
                "quality_summary": snapshot.quality_summary_json,
            },
        },
    ]
    for source in sources:
        evidence.append(
            {
                "id": f"source:{source.id}",
                "kind": "data_quality",
                "facts": {
                    "source_id": source.id,
                    "source_name": source.source_name,
                    "status": source.status,
                    "quality_score": source.data_quality_score,
                    "accepted_rows": source.accepted_rows,
                    "rejected_rows": source.rejected_rows,
                    "duplicate_rows": source.duplicate_rows,
                    "transformation_version": source.transformation_version,
                },
            }
        )
    return {
        "version": INTELLIGENCE_VERSION,
        "created_from": {
            "forecast_run_id": forecast.id,
            "optimization_run_id": optimization.id,
            "data_snapshot_id": snapshot.id,
        },
        "items": evidence,
        "assumptions": {
            "grounding": "Every recommendation must cite only evidence IDs stored in this immutable bundle.",
            "causality": "Forecast and response curves are predictive/historical evidence, not causal lift proof.",
            "external_actions": "This brief cannot execute or change an advertising-platform budget.",
        },
    }


def intelligence_preflight(
    db: Session, workspace_id: str, forecast_run_id: str, optimization_run_id: str, provider: str | None
) -> dict[str, Any]:
    selected_provider = provider or get_settings().intelligence_provider
    if selected_provider not in {"deterministic", "openai", "gemini"}:
        raise IntelligenceDataError("Choose deterministic, openai, or gemini as the intelligence provider.")
    bundle = build_evidence_bundle(db, workspace_id, forecast_run_id, optimization_run_id)
    return {
        "forecast_run_id": forecast_run_id,
        "optimization_run_id": optimization_run_id,
        "data_snapshot_id": bundle["created_from"]["data_snapshot_id"],
        "provider": selected_provider,
        "model": configured_model(selected_provider),
        "evidence": bundle["items"],
        "assumptions": bundle["assumptions"],
    }


def _evidence_map(bundle: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(item["id"]): item for item in bundle.get("items", []) if isinstance(item, dict) and item.get("id")}


def _recommendation(title: str, detail: str, owner: str, priority: str, citations: list[str]) -> dict[str, Any]:
    return {"title": title, "detail": detail, "owner": owner, "priority": priority, "citations": citations}


def _deterministic_specialists(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    evidence = _evidence_map(bundle)
    forecast_id = next(key for key in evidence if key.startswith("forecast:"))
    optimization_id = next(key for key in evidence if key.startswith("optimization:"))
    snapshot_id = next(key for key in evidence if key.startswith("snapshot:"))
    forecast = evidence[forecast_id]["facts"]
    optimization = evidence[optimization_id]["facts"]
    distribution = forecast.get("horizon_revenue", {})
    allocation = optimization.get("allocation", [])
    increase = max(allocation, key=lambda item: float(item.get("change", 0)), default={})
    decrease = min(allocation, key=lambda item: float(item.get("change", 0)), default={})
    approval = optimization.get("approval_status")
    finance = {
        "agent": "finance",
        "summary": f"The calibrated {forecast.get('horizon_days')}-day revenue range spans {distribution.get('p05')} to {distribution.get('p95')}; the selected optimization projects media contribution of {optimization.get('projected_media_contribution')}.",
        "recommendations": [
            _recommendation(
                "Plan to the downside range",
                "Use the stored p05 outcome when setting near-term commitments; treat the p50 as a planning estimate rather than a guarantee.",
                "Finance",
                "high",
                [forecast_id, optimization_id],
            )
        ],
        "cautions": ["Forecast intervals communicate predictive uncertainty and do not establish causal impact."],
        "citations": [forecast_id, optimization_id],
    }
    growth = {
        "agent": "growth",
        "summary": "The constrained plan shifts allocation according to recorded marginal-return estimates while preserving the stated hard limits.",
        "recommendations": [
            _recommendation(
                f"Review the proposed increase for {increase.get('channel', 'the highest-priority channel')}",
                f"The stored plan changes this channel by {increase.get('change')} and records its marginal revenue estimate; confirm operational readiness before applying it outside ForecastOS.",
                "Growth",
                "high",
                [optimization_id],
            )
        ],
        "cautions": [
            f"The plan also reduces {decrease.get('channel', 'another channel')}; response curves are historical associations, not lift experiments."
        ],
        "citations": [optimization_id],
    }
    risk = {
        "agent": "risk",
        "summary": f"Forecast confidence is {forecast.get('confidence_score')}/100 with a recorded {forecast.get('risk_level')} risk classification and measured interval coverage in the evidence bundle.",
        "recommendations": [
            _recommendation(
                "Monitor the forecast and allocation together",
                "Check realized revenue, spend, and channel response against this frozen evidence bundle before expanding any recommendation.",
                "Risk",
                "medium",
                [forecast_id, snapshot_id, optimization_id],
            )
        ],
        "cautions": ["No anomaly detector or causal incrementality test has been run in this brief."],
        "citations": [forecast_id, snapshot_id, optimization_id],
    }
    marketing = {
        "agent": "marketing",
        "summary": f"The selected optimization is currently {approval}; ForecastOS will not apply it to an advertising platform.",
        "recommendations": [
            _recommendation(
                "Run a controlled validation before scaling",
                "If the recommendation is approved locally, use a bounded test with pre-defined success metrics to validate the proposed mix before a broader rollout.",
                "Marketing",
                "medium",
                [optimization_id, forecast_id],
            )
        ],
        "cautions": ["A local approval records review only; it does not authorize or execute a platform change."],
        "citations": [optimization_id, forecast_id],
    }
    return [finance, growth, risk, marketing]


def _deterministic_supervisor(bundle: dict[str, Any], specialist_outputs: list[dict[str, Any]]) -> dict[str, Any]:
    evidence = _evidence_map(bundle)
    forecast_id = next(key for key in evidence if key.startswith("forecast:"))
    optimization_id = next(key for key in evidence if key.startswith("optimization:"))
    growth = next(output for output in specialist_outputs if output["agent"] == "growth")
    return {
        "executive_summary": "The evidence supports a locally reviewable constrained allocation, with forecast uncertainty and non-causal response-curve limitations kept visible.",
        "prioritized_plan": [
            _recommendation("Review the constrained allocation", growth["recommendations"][0]["detail"], "Growth", "high", [optimization_id]),
            _recommendation("Use the downside range for commitments", "Anchor near-term commitments to the stored p05 forecast outcome and revisit after realized performance is available.", "Finance", "high", [forecast_id]),
            _recommendation("Validate before broad rollout", "Use a bounded experiment because neither the forecast nor response curves prove causal lift.", "Marketing", "medium", [forecast_id, optimization_id]),
        ],
        "conflicts": ["Growth opportunity is balanced against Finance/Risk caution: the allocation is predictive evidence, not a causal guarantee."],
        "citations": [forecast_id, optimization_id],
    }


def _normalise_recommendations(raw: Any, evidence_ids: set[str]) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise ProviderError("Provider structured output did not contain at least one recommendation.")
    recommendations: list[dict[str, Any]] = []
    for item in raw[:5]:
        if not isinstance(item, dict):
            continue
        citations = [str(value) for value in item.get("citations", []) if str(value) in evidence_ids]
        if not citations:
            raise ProviderError("Provider output referenced evidence that is not in the frozen bundle.")
        priority = str(item.get("priority", "medium")).lower()
        if priority not in {"high", "medium", "low"}:
            priority = "medium"
        title = str(item.get("title", "")).strip()
        detail = str(item.get("detail", "")).strip()
        owner = str(item.get("owner", "")).strip()
        if not title or not detail or not owner:
            raise ProviderError("Provider output omitted a required recommendation field.")
        recommendations.append(_recommendation(title, detail, owner, priority, citations))
    if not recommendations:
        raise ProviderError("Provider output did not contain usable recommendations.")
    return recommendations


def _remote_specialist_outputs(bundle: dict[str, Any], provider_name: str) -> list[dict[str, Any]]:
    provider = configured_provider(provider_name)
    evidence_ids = set(_evidence_map(bundle))
    outputs: list[dict[str, Any]] = []
    for agent in SPECIALISTS:
        raw = provider.generate_json(
            schema_name=f"forecastos_{agent}_brief",
            schema=AGENT_SCHEMA,
            system=(
                f"You are ForecastOS's {agent} specialist. Use only the supplied frozen evidence. "
                "Do not claim causality, do not invent metrics, do not propose external execution, and cite only supplied evidence IDs."
            ),
            user=json.dumps({"agent": agent, "evidence_bundle": bundle}, separators=(",", ":"), default=str),
        )
        recommendations = _normalise_recommendations(raw.get("recommendations"), evidence_ids)
        outputs.append(
            {
                "agent": agent,
                "summary": str(raw.get("summary", "")).strip() or "No summary returned.",
                "recommendations": recommendations,
                "cautions": [str(value) for value in raw.get("cautions", []) if str(value).strip()][:5],
                "citations": sorted({citation for recommendation in recommendations for citation in recommendation["citations"]}),
            }
        )
    return outputs


def _remote_supervisor(bundle: dict[str, Any], specialist_outputs: list[dict[str, Any]], provider_name: str) -> dict[str, Any]:
    provider = configured_provider(provider_name)
    evidence_ids = set(_evidence_map(bundle))
    raw = provider.generate_json(
        schema_name="forecastos_supervisor_brief",
        schema=SUPERVISOR_SCHEMA,
        system=(
            "You are the ForecastOS supervisor. Reconcile specialist briefs into one prioritized plan. "
            "Use only the supplied frozen evidence and specialist outputs. Do not invent metrics or causal claims. "
            "Cite only supplied evidence IDs and describe unresolved tradeoffs in conflicts."
        ),
        user=json.dumps({"evidence_bundle": bundle, "specialist_outputs": specialist_outputs}, separators=(",", ":"), default=str),
    )
    plan = _normalise_recommendations(raw.get("prioritized_plan"), evidence_ids)
    return {
        "executive_summary": str(raw.get("executive_summary", "")).strip() or "No supervisor summary returned.",
        "prioritized_plan": plan,
        "conflicts": [str(value) for value in raw.get("conflicts", []) if str(value).strip()][:5],
        "citations": sorted({citation for recommendation in plan for citation in recommendation["citations"]}),
    }


def run_intelligence(db: Session, intelligence_run_id: str) -> dict[str, Any]:
    run = db.get(IntelligenceRun, intelligence_run_id)
    if run is None:
        raise ValueError("Intelligence run was not found")
    if run.status == "completed":
        return serialize_intelligence_run(run)
    if not run.evidence_bundle_json.get("items"):
        raise IntelligenceDataError("The intelligence run has no frozen evidence bundle.")
    run.status = "running"
    run.started_at = datetime.now(timezone.utc)
    run.error = None
    if run.provider == "deterministic":
        specialists = _deterministic_specialists(run.evidence_bundle_json)
        supervisor = _deterministic_supervisor(run.evidence_bundle_json, specialists)
    else:
        specialists = _remote_specialist_outputs(run.evidence_bundle_json, run.provider)
        supervisor = _remote_supervisor(run.evidence_bundle_json, specialists, run.provider)
    run.specialist_outputs_json = specialists
    run.supervisor_output_json = supervisor
    run.status = "completed"
    run.completed_at = datetime.now(timezone.utc)
    db.flush()
    return serialize_intelligence_run(run)


def serialize_intelligence_run(run: IntelligenceRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "job_id": run.job_id,
        "status": run.status,
        "forecast_run_id": run.forecast_run_id,
        "optimization_run_id": run.optimization_run_id,
        "data_snapshot_id": run.data_snapshot_id,
        "provider": run.provider,
        "model": run.model,
        "prompt_version": run.prompt_version,
        "evidence_bundle": run.evidence_bundle_json or {},
        "specialist_outputs": run.specialist_outputs_json or [],
        "supervisor_output": run.supervisor_output_json or {},
        "feedback": run.feedback_json or [],
        "error": run.error,
        "created_at": run.created_at,
        "completed_at": run.completed_at,
    }
