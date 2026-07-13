"""Phase 8 executive decision records, replay, scenarios, and reviewed board exports."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from textwrap import wrap
from typing import Any
from uuid import uuid4
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tables import (
    BoardReport,
    DataImport,
    DataSnapshot,
    ExecutiveDecisionRecord,
    ForecastRun,
    IntelligenceRun,
    OptimizationRun,
    SavedScenario,
)


EXECUTIVE_VERSION = "phase-8.0.0"
SUPPORTED_SCENARIO_CHANGES = (-0.20, -0.10, 0.10, 0.20)


class ExecutiveDataError(ValueError):
    """A user-correctable executive-decision provenance error."""


def _selected_records(
    db: Session, workspace_id: str, intelligence_run_id: str
) -> tuple[IntelligenceRun, ForecastRun, OptimizationRun, DataSnapshot, list[DataImport]]:
    intelligence = db.get(IntelligenceRun, intelligence_run_id)
    if intelligence is None or intelligence.workspace_id != workspace_id or intelligence.status != "completed":
        raise ExecutiveDataError("Select a completed grounded intelligence brief before creating an executive decision record.")
    forecast = db.get(ForecastRun, intelligence.forecast_run_id)
    optimization = db.get(OptimizationRun, intelligence.optimization_run_id)
    snapshot = db.get(DataSnapshot, intelligence.data_snapshot_id)
    if (
        forecast is None
        or optimization is None
        or snapshot is None
        or forecast.workspace_id != workspace_id
        or optimization.workspace_id != workspace_id
        or forecast.id != intelligence.forecast_run_id
        or optimization.forecast_run_id != forecast.id
        or optimization.data_snapshot_id != snapshot.id
        or forecast.data_snapshot_id != snapshot.id
        or forecast.status != "completed"
        or optimization.status != "completed"
    ):
        raise ExecutiveDataError("The intelligence brief is not linked to one completed forecast, optimization, and immutable snapshot.")
    sources = db.scalars(
        select(DataImport).where(
            DataImport.workspace_id == workspace_id,
            DataImport.id.in_(snapshot.source_import_ids_json),
        )
    ).all()
    if len(sources) != len(snapshot.source_import_ids_json):
        raise ExecutiveDataError("The decision snapshot is missing source-quality provenance.")
    return intelligence, forecast, optimization, snapshot, sorted(sources, key=lambda source: source.id)


def _evidence_ids(intelligence: IntelligenceRun) -> list[str]:
    return [str(item.get("id")) for item in intelligence.evidence_bundle_json.get("items", []) if item.get("id")]


def _health_score(
    intelligence: IntelligenceRun, forecast: ForecastRun, optimization: OptimizationRun, sources: list[DataImport]
) -> dict[str, Any]:
    source_quality = min((source.data_quality_score or 0) for source in sources)
    confidence = forecast.confidence_score or 0
    coverage = float(forecast.uncertainty_metrics_json.get("observed_central_90_coverage") or 0)
    feedback = intelligence.feedback_json or []
    average_feedback = sum(float(item.get("rating", 0)) for item in feedback) / len(feedback) if feedback else 0.0
    components = [
        {"key": "source_quality", "label": "Source quality", "score": round(source_quality * 0.30, 1), "weight": 30, "evidence": [f"source:{source.id}" for source in sources]},
        {"key": "forecast_confidence", "label": "Forecast confidence", "score": round(confidence * 0.30, 1), "weight": 30, "evidence": [f"forecast:{forecast.id}"]},
        {"key": "calibration", "label": "Observed interval coverage", "score": round(min(coverage * 100, 100) * 0.20, 1), "weight": 20, "evidence": [f"forecast:{forecast.id}"]},
        {"key": "optimization_readiness", "label": "Optimization review", "score": 10 if optimization.approval_status == "approved" else 5, "weight": 10, "evidence": [f"optimization:{optimization.id}"]},
        {"key": "human_review", "label": "Brief feedback", "score": round(min(average_feedback / 5, 1) * 10, 1), "weight": 10, "evidence": [f"intelligence:{intelligence.id}"]},
    ]
    score = round(sum(component["score"] for component in components))
    band = "strong" if score >= 80 else "watch" if score >= 60 else "needs attention"
    return {
        "score": score,
        "band": band,
        "components": components,
        "method": "30% source quality, 30% forecast confidence, 20% observed 90% interval coverage, 10% optimization review, 10% recorded human brief feedback.",
        "limitations": "This is a transparent decision-readiness score, not a causal performance score or a guarantee of future revenue.",
    }


def _opportunities(forecast: ForecastRun, optimization: OptimizationRun, intelligence: IntelligenceRun) -> list[dict[str, Any]]:
    allocation = list(optimization.recommendation_json.get("allocation", []))
    ranked = sorted(allocation, key=lambda item: float(item.get("change", 0)), reverse=True)
    output: list[dict[str, Any]] = []
    for item in ranked[:2]:
        change = float(item.get("change", 0))
        direction = "increase" if change >= 0 else "decrease"
        output.append(
            {
                "title": f"{direction.title()} review for {item.get('channel', 'channel')}",
                "priority": "high" if change > 0 else "medium",
                "detail": f"The frozen allocation records a {change:,.2f} budget change and {item.get('marginal_revenue_per_100')} marginal revenue per 100 budget units.",
                "evidence": [f"optimization:{optimization.id}"],
                "guardrail": "Use a bounded experiment before broad rollout; response curves are historical associations, not causal lift proof.",
            }
        )
    output.append(
        {
            "title": "Plan against the downside range",
            "priority": "high",
            "detail": f"The frozen forecast is {forecast.risk_level} risk with confidence {forecast.confidence_score}/100. Commitments should retain the stored p05 outcome.",
            "evidence": [f"forecast:{forecast.id}"],
            "guardrail": "The uncertainty band is predictive and should be refreshed when new actuals arrive.",
        }
    )
    if intelligence.supervisor_output_json.get("conflicts"):
        output.append(
            {
                "title": "Keep the supervisor tradeoff visible",
                "priority": "medium",
                "detail": str(intelligence.supervisor_output_json["conflicts"][0]),
                "evidence": [f"intelligence:{intelligence.id}"],
                "guardrail": "No automated platform action is enabled from this decision record.",
            }
        )
    return output


def _bundle(
    intelligence: IntelligenceRun, forecast: ForecastRun, optimization: OptimizationRun, snapshot: DataSnapshot, sources: list[DataImport]
) -> dict[str, Any]:
    return {
        "version": EXECUTIVE_VERSION,
        "frozen_at": datetime.now(timezone.utc).isoformat(),
        "lineage": {
            "intelligence_run_id": intelligence.id,
            "forecast_run_id": forecast.id,
            "optimization_run_id": optimization.id,
            "data_snapshot_id": snapshot.id,
            "data_fingerprint": snapshot.data_fingerprint,
            "data_as_of": snapshot.end_date.isoformat(),
        },
        "evidence_bundle": intelligence.evidence_bundle_json,
        "supervisor_output": intelligence.supervisor_output_json,
        "specialist_outputs": intelligence.specialist_outputs_json,
        "source_quality": [
            {"source_id": source.id, "name": source.source_name, "quality_score": source.data_quality_score, "accepted_rows": source.accepted_rows}
            for source in sources
        ],
    }


def _explainability(forecast: ForecastRun, snapshot: DataSnapshot) -> dict[str, Any]:
    return {
        "selected_model": forecast.selected_model,
        "model_version": forecast.model_version,
        "feature_set_version": forecast.feature_set_version,
        "top_drivers": forecast.top_drivers_json or [],
        "data_window": {"start": snapshot.start_date.isoformat(), "end": snapshot.end_date.isoformat(), "daily_observations": snapshot.daily_observation_count},
        "uncertainty": {"version": forecast.uncertainty_version, "simulation_count": forecast.simulation_count, "risk_level": forecast.risk_level},
    }


def _assumptions(forecast: ForecastRun, optimization: OptimizationRun, intelligence: IntelligenceRun) -> dict[str, Any]:
    return {
        "forecast": forecast.assumptions_json or {},
        "optimization": optimization.assumptions_json or {},
        "intelligence": intelligence.evidence_bundle_json.get("assumptions", {}),
        "executive": {
            "scenario_policy": "Saved scenarios can use only recorded -20%, -10%, +10%, or +20% optimization sensitivity cases.",
            "question_policy": "Natural-language answers are deterministic summaries of this frozen decision package only.",
            "report_policy": "Board artifacts are generated only after local human review and identify their exact data and model lineage.",
        },
    }


def _performance(forecast: ForecastRun) -> dict[str, Any]:
    return {
        "evaluation_metrics": forecast.evaluation_metrics_json or {},
        "candidate_models": forecast.candidate_metrics_json or [],
        "calibration": forecast.uncertainty_metrics_json or {},
        "confidence_score": forecast.confidence_score,
        "risk_level": forecast.risk_level,
    }


def create_decision_record(
    db: Session, workspace_id: str, intelligence_run_id: str, title: str | None
) -> ExecutiveDecisionRecord:
    intelligence, forecast, optimization, snapshot, sources = _selected_records(db, workspace_id, intelligence_run_id)
    return ExecutiveDecisionRecord(
        id=str(uuid4()),
        workspace_id=workspace_id,
        intelligence_run_id=intelligence.id,
        forecast_run_id=forecast.id,
        optimization_run_id=optimization.id,
        data_snapshot_id=snapshot.id,
        title=(title or f"Executive decision brief - {snapshot.end_date.isoformat()}").strip(),
        decision_bundle_json=_bundle(intelligence, forecast, optimization, snapshot, sources),
        health_score_json=_health_score(intelligence, forecast, optimization, sources),
        opportunities_json=_opportunities(forecast, optimization, intelligence),
        explainability_json=_explainability(forecast, snapshot),
        assumptions_json=_assumptions(forecast, optimization, intelligence),
        model_performance_json=_performance(forecast),
    )


def serialize_decision_record(record: ExecutiveDecisionRecord, scenarios: list[SavedScenario] | None = None, reports: list[BoardReport] | None = None) -> dict[str, Any]:
    return {
        "id": record.id,
        "title": record.title,
        "intelligence_run_id": record.intelligence_run_id,
        "forecast_run_id": record.forecast_run_id,
        "optimization_run_id": record.optimization_run_id,
        "data_snapshot_id": record.data_snapshot_id,
        "decision_bundle": record.decision_bundle_json or {},
        "health_score": record.health_score_json or {},
        "opportunities": record.opportunities_json or [],
        "explainability": record.explainability_json or {},
        "assumptions": record.assumptions_json or {},
        "model_performance": record.model_performance_json or {},
        "query_history": record.query_history_json or [],
        "review_status": record.review_status,
        "review_note": record.review_note,
        "reviewed_at": record.reviewed_at,
        "scenarios": [serialize_scenario(scenario) for scenario in scenarios] if scenarios is not None else [],
        "reports": [serialize_board_report(report) for report in reports] if reports is not None else [],
        "created_at": record.created_at,
    }


def serialize_scenario(scenario: SavedScenario) -> dict[str, Any]:
    return {
        "id": scenario.id,
        "name": scenario.name,
        "budget_change_pct": float(scenario.budget_change_pct),
        "outcome": scenario.outcome_json or {},
        "assumptions": scenario.assumptions_json or {},
        "created_at": scenario.created_at,
    }


def serialize_board_report(report: BoardReport) -> dict[str, Any]:
    return {
        "id": report.id,
        "status": report.status,
        "content_hash": report.content_hash,
        "manifest": report.manifest_json or {},
        "generated_at": report.generated_at,
    }


def scenario_from_optimization(record: ExecutiveDecisionRecord, optimization: OptimizationRun, name: str, budget_change_pct: float) -> SavedScenario:
    if not any(abs(budget_change_pct - supported) < 0.0001 for supported in SUPPORTED_SCENARIO_CHANGES):
        raise ExecutiveDataError("Choose one of the recorded -20%, -10%, +10%, or +20% sensitivity cases.")
    item = next(
        (candidate for candidate in optimization.sensitivity_json if abs(float(candidate.get("budget_change_pct", 0)) - budget_change_pct) < 0.0001),
        None,
    )
    if item is None or not item.get("available"):
        raise ExecutiveDataError("The selected sensitivity case is not available under the frozen constraints.")
    return SavedScenario(
        id=str(uuid4()),
        workspace_id=record.workspace_id,
        executive_decision_record_id=record.id,
        name=name.strip(),
        budget_change_pct=budget_change_pct,
        outcome_json=item,
        assumptions_json={
            "source": "Phase 6 frozen sensitivity case",
            "guardrail": "This is a constrained planning comparison, not a causal forecast or a live budget action.",
            "data_snapshot_id": record.data_snapshot_id,
            "optimization_run_id": record.optimization_run_id,
        },
    )


def ask_decision_question(record: ExecutiveDecisionRecord, question: str) -> dict[str, Any]:
    normalized = question.lower().strip()
    lineage = record.decision_bundle_json.get("lineage", {})
    health = record.health_score_json
    if any(term in normalized for term in ("health", "score", "readiness")):
        answer = f"The transparent decision-readiness score is {health.get('score')}/100 ({health.get('band')}). {health.get('method')}"
        citations = [citation for component in health.get("components", []) for citation in component.get("evidence", [])]
    elif any(term in normalized for term in ("risk", "confidence", "downside", "p05")):
        uncertainty = record.explainability_json.get("uncertainty", {})
        answer = f"The frozen forecast confidence is {record.model_performance_json.get('confidence_score')}/100 with {uncertainty.get('risk_level')} risk. Use its stored p05 outcome for near-term commitments."
        citations = [f"forecast:{record.forecast_run_id}"]
    elif any(term in normalized for term in ("budget", "allocation", "channel", "opportunity")):
        first = (record.opportunities_json or [{}])[0]
        answer = f"The highest-ranked frozen opportunity is: {first.get('title')}. {first.get('detail')}"
        citations = first.get("evidence", [f"optimization:{record.optimization_run_id}"])
    elif any(term in normalized for term in ("assumption", "causal", "limitation", "why")):
        answer = "The decision package treats forecasts and response curves as predictive and historical evidence. It does not claim causal lift, execute platform actions, or use evidence outside its frozen lineage."
        citations = [f"forecast:{record.forecast_run_id}", f"optimization:{record.optimization_run_id}", f"intelligence:{record.intelligence_run_id}"]
    else:
        summary = record.decision_bundle_json.get("supervisor_output", {}).get("executive_summary")
        answer = f"Within this frozen decision package: {summary or 'No supervisor summary was retained.'} Ask about health, risk, allocation, or assumptions for a narrower answer."
        citations = [f"intelligence:{record.intelligence_run_id}"]
    return {
        "answer": answer,
        "citations": sorted(set(citations)),
        "scope": "This answer is a deterministic summary of the frozen executive decision package only.",
        "lineage": lineage,
    }


def board_manifest(record: ExecutiveDecisionRecord) -> dict[str, Any]:
    lineage = record.decision_bundle_json.get("lineage", {})
    supervisor = record.decision_bundle_json.get("supervisor_output", {})
    return {
        "version": EXECUTIVE_VERSION,
        "title": record.title,
        "data_date": lineage.get("data_as_of"),
        "data_fingerprint": lineage.get("data_fingerprint"),
        "forecast_run_id": record.forecast_run_id,
        "model_version": record.explainability_json.get("model_version"),
        "confidence_score": record.model_performance_json.get("confidence_score"),
        "risk_level": record.model_performance_json.get("risk_level"),
        "health_score": record.health_score_json,
        "executive_summary": supervisor.get("executive_summary"),
        "prioritized_plan": supervisor.get("prioritized_plan", []),
        "opportunities": record.opportunities_json,
        "assumptions": record.assumptions_json,
        "review": {"status": record.review_status, "note": record.review_note, "reviewed_at": record.reviewed_at.isoformat() if record.reviewed_at else None},
        "citations": _evidence_ids_from_bundle(record.decision_bundle_json),
    }


def _evidence_ids_from_bundle(bundle: dict[str, Any]) -> list[str]:
    return [str(item.get("id")) for item in bundle.get("evidence_bundle", {}).get("items", []) if item.get("id")]


def create_board_report(record: ExecutiveDecisionRecord) -> BoardReport:
    if record.review_status != "reviewed":
        raise ExecutiveDataError("Record a local human review before generating a board artifact.")
    manifest = board_manifest(record)
    digest = sha256(json.dumps(manifest, sort_keys=True, default=str).encode()).hexdigest()
    return BoardReport(
        id=str(uuid4()),
        workspace_id=record.workspace_id,
        executive_decision_record_id=record.id,
        status="generated",
        manifest_json=manifest,
        content_hash=digest,
    )


def render_board_pdf(report: BoardReport) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    manifest = report.manifest_json
    stream = BytesIO()
    styles = getSampleStyleSheet()
    title = ParagraphStyle("ExecutiveTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=22, leading=27, textColor=colors.HexColor("#252035"))
    body = ParagraphStyle("ExecutiveBody", parent=styles["BodyText"], fontSize=9, leading=13, textColor=colors.HexColor("#383346"))
    heading = ParagraphStyle("ExecutiveHeading", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=colors.HexColor("#5f43a8"), spaceBefore=12)
    doc = SimpleDocTemplate(stream, pagesize=letter, rightMargin=0.62 * inch, leftMargin=0.62 * inch, topMargin=0.58 * inch, bottomMargin=0.55 * inch)
    story: list[Any] = [Paragraph(escape(str(manifest.get("title", "ForecastOS executive decision brief"))), title), Spacer(1, 8)]
    story.append(Paragraph(escape(f"Data date: {manifest.get('data_date')} | Model: {manifest.get('model_version')} | Confidence: {manifest.get('confidence_score')}/100 | Risk: {manifest.get('risk_level')}"), body))
    health = manifest.get("health_score", {})
    story.extend([Spacer(1, 10), Paragraph("Decision readiness", heading), Paragraph(escape(f"{health.get('score')}/100 - {health.get('band')}. {health.get('method')}"), body)])
    rows = [["Component", "Score", "Weight"]] + [[str(item.get("label")), str(item.get("score")), f"{item.get('weight')}%"] for item in health.get("components", [])]
    table = Table(rows, colWidths=[3.4 * inch, 1.0 * inch, 1.0 * inch])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eee8ff")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#352658")), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#d8d0e8")), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8), ("PADDING", (0, 0), (-1, -1), 6)]))
    story.extend([Spacer(1, 8), table, Paragraph("Executive recommendation", heading), Paragraph(escape(str(manifest.get("executive_summary") or "No executive summary was retained.")), body)])
    for index, item in enumerate(manifest.get("prioritized_plan", []), start=1):
        story.append(Paragraph(escape(f"{index}. {item.get('title')} - {item.get('detail')} ({item.get('owner')}, {item.get('priority')})"), body))
    story.append(Paragraph("Assumptions and guardrails", heading))
    story.append(Paragraph(escape("Forecast uncertainty and response curves are predictive/historical evidence, not causal proof. This reviewed artifact cannot execute a platform budget change."), body))
    story.append(Spacer(1, 10))
    story.append(Paragraph(escape(f"Evidence IDs: {', '.join(manifest.get('citations', []))}"), body))
    doc.build(story)
    return stream.getvalue()


def _pptx_slide_xml(title: str, lines: list[str]) -> str:
    def paragraph(text: str, size: int, bold: bool = False) -> str:
        return f'<a:p><a:r><a:rPr lang="en-US" sz="{size}" b="{1 if bold else 0}"/><a:t>{escape(text)}</a:t></a:r><a:endParaRPr lang="en-US"/></a:p>'
    # LibreOffice's headless renderer can incorrectly paint the slide canvas
    # when a single text run is wider than the shape. Keep every retained
    # evidence line deliberately bounded, rather than relying on renderer
    # specific automatic wrapping.
    wrapped_lines = [chunk for line in lines for chunk in (wrap(line, width=88, break_long_words=False) or [line])]
    body = paragraph(title, 3000, True) + "".join(paragraph(line, 1500) for line in wrapped_lines)
    canvas = '<p:sp><p:nvSpPr><p:cNvPr id="2" name="White canvas"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="12192000" cy="6858000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>'
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>{canvas}<p:sp><p:nvSpPr><p:cNvPr id="3" name="Title and content"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="685800" y="457200"/><a:ext cx="10972800" cy="5943600"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></p:spPr><p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>{body}</p:txBody></p:sp></p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'''


def render_board_pptx(report: BoardReport) -> bytes:
    manifest = report.manifest_json
    health = manifest.get("health_score", {})
    plan = manifest.get("prioritized_plan", [])
    slides = [
        (manifest.get("title", "ForecastOS executive decision brief"), [f"Data date: {manifest.get('data_date')}", f"Model: {manifest.get('model_version')}", f"Confidence: {manifest.get('confidence_score')}/100 | Risk: {manifest.get('risk_level')}"]),
        ("Decision readiness", [f"Health score: {health.get('score')}/100 ({health.get('band')})", str(health.get('method')), str(health.get('limitations'))]),
        ("Executive recommendation", [str(manifest.get("executive_summary") or "No supervisor summary was retained.")] + [f"{index}. {item.get('title')} - {item.get('detail')}" for index, item in enumerate(plan, start=1)]),
        ("Evidence and guardrails", ["Forecast intervals and response curves are predictive/historical evidence, not causal proof.", "No advertising-platform action can be executed from this report.", "Evidence references: " + ", ".join(f"{citation.split(':', 1)[0]} #{citation.split(':', 1)[-1][:8]}" for citation in manifest.get("citations", []))]),
    ]
    stream = BytesIO()
    master_xml = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:cSld name="ForecastOS"><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst><p:txStyles><p:titleStyle><a:lvl1pPr algn="l"><a:defRPr sz="4400" kern="1200"/></a:lvl1pPr></p:titleStyle><p:bodyStyle><a:lvl1pPr marL="0" indent="0"><a:defRPr sz="1800"/></a:lvl1pPr></p:bodyStyle><p:otherStyle><a:defPPr><a:defRPr lang="en-US"/></a:defPPr></p:otherStyle></p:txStyles></p:sldMaster>'''
    layout_xml = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="titleAndObj" preserve="1"><p:cSld name="ForecastOS board layout"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'''
    theme_xml = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="ForecastOS"><a:themeElements><a:clrScheme name="ForecastOS"><a:dk1><a:sysClr val="windowText" lastClr="252035"/></a:dk1><a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="252035"/></a:dk2><a:lt2><a:srgbClr val="F7F5FB"/></a:lt2><a:accent1><a:srgbClr val="7E5ACB"/></a:accent1><a:accent2><a:srgbClr val="B8E77A"/></a:accent2><a:accent3><a:srgbClr val="7EC8FF"/></a:accent3><a:accent4><a:srgbClr val="E7BD70"/></a:accent4><a:accent5><a:srgbClr val="A884F3"/></a:accent5><a:accent6><a:srgbClr val="77D5B5"/></a:accent6><a:hlink><a:srgbClr val="5F43A8"/></a:hlink><a:folHlink><a:srgbClr val="8061CC"/></a:folHlink></a:clrScheme><a:fontScheme name="ForecastOS"><a:majorFont><a:latin typeface="Aptos Display"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont><a:minorFont><a:latin typeface="Aptos"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme><a:fmtScheme name="ForecastOS"><a:fillStyleLst><a:solidFill><a:schemeClr val="accent1"/></a:solidFill></a:fillStyleLst><a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="accent1"/></a:solidFill><a:prstDash val="solid"/></a:ln></a:lnStyleLst><a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst><a:bgFillStyleLst><a:solidFill><a:schemeClr val="lt1"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>'''
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/><Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/><Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/><Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/><Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>{''.join(f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>' for i in range(1, len(slides) + 1))}</Types>''')
        archive.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/></Relationships>')
        archive.writestr("docProps/core.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>ForecastOS board brief</dc:title><dc:creator>ForecastOS</dc:creator></cp:coreProperties>')
        archive.writestr("docProps/app.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><Application>ForecastOS</Application><Slides>' + str(len(slides)) + '</Slides></Properties>')
        archive.writestr("ppt/presentation.xml", f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>{''.join(f'<p:sldId id="{255 + i}" r:id="rId{1 + i}"/>' for i in range(1, len(slides) + 1))}</p:sldIdLst><p:sldSz cx="12192000" cy="6858000" type="screen16x9"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>''')
        archive.writestr("ppt/_rels/presentation.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>' + ''.join(f'<Relationship Id="rId{1 + i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>' for i in range(1, len(slides) + 1)) + '</Relationships>')
        archive.writestr("ppt/slideMasters/slideMaster1.xml", master_xml)
        archive.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/></Relationships>')
        archive.writestr("ppt/slideLayouts/slideLayout1.xml", layout_xml)
        archive.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/></Relationships>')
        archive.writestr("ppt/theme/theme1.xml", theme_xml)
        for index, (title, lines) in enumerate(slides, start=1):
            archive.writestr(f"ppt/slides/slide{index}.xml", _pptx_slide_xml(str(title), [str(line) for line in lines]))
            archive.writestr(f"ppt/slides/_rels/slide{index}.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/></Relationships>')
    return stream.getvalue()
