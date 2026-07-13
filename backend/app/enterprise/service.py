"""Phase 10 workspace governance, key lifecycle, model registry, and monitoring."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from secrets import token_urlsafe
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.tables import AuditLog, DataImport, ForecastRun, Job, ModelRegistryEntry, NotificationSubscription, ScheduledReport, WorkspaceApiKey, WorkspaceMember


ROLES = ("viewer", "editor", "reviewer", "admin")
NOTIFICATION_EVENTS = ("forecast.completed", "optimization.approved", "board_report.generated", "model.monitoring.alert")


def now() -> datetime:
    return datetime.now(timezone.utc)


def hash_api_key(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


def issue_api_key(db: Session, *, workspace_id: str, name: str, role: str, expires_at: datetime | None) -> tuple[WorkspaceApiKey, str]:
    if role not in ROLES:
        raise ValueError("Role must be viewer, editor, reviewer, or admin.")
    raw = f"fos_{token_urlsafe(30)}"
    key = WorkspaceApiKey(id=str(uuid4()), workspace_id=workspace_id, name=name.strip(), key_prefix=raw[:12], key_hash=hash_api_key(raw), role=role, expires_at=expires_at)
    db.add(key)
    return key, raw


def serialize_member(member: WorkspaceMember) -> dict:
    return {"id": member.id, "email": member.email, "display_name": member.display_name, "role": member.role, "status": member.status, "created_at": member.created_at, "updated_at": member.updated_at}


def serialize_api_key(key: WorkspaceApiKey) -> dict:
    return {"id": key.id, "name": key.name, "prefix": key.key_prefix, "role": key.role, "expires_at": key.expires_at, "revoked_at": key.revoked_at, "last_used_at": key.last_used_at, "created_at": key.created_at}


def serialize_schedule(schedule: ScheduledReport) -> dict:
    return {"id": schedule.id, "name": schedule.name, "decision_record_id": schedule.executive_decision_record_id, "schedule": schedule.schedule, "recipients": schedule.recipients_json, "enabled": schedule.enabled, "delivery_status": schedule.delivery_status, "last_delivery_at": schedule.last_delivery_at, "created_at": schedule.created_at}


def serialize_subscription(subscription: NotificationSubscription) -> dict:
    return {"id": subscription.id, "email": subscription.email, "event_type": subscription.event_type, "enabled": subscription.enabled, "created_at": subscription.created_at}


def sync_model_registry(db: Session, run: ForecastRun) -> ModelRegistryEntry | None:
    if run.status != "completed" or not run.model_version or not run.selected_model:
        return None
    entry = db.scalar(select(ModelRegistryEntry).where(ModelRegistryEntry.forecast_run_id == run.id))
    calibration = run.uncertainty_metrics_json.get("calibration_metrics", run.uncertainty_metrics_json)
    if entry is None:
        entry = ModelRegistryEntry(id=str(uuid4()), workspace_id=run.workspace_id, forecast_run_id=run.id, model_name=run.selected_model, model_version=run.model_version, feature_set_version=run.feature_set_version, evaluation_metrics_json=run.evaluation_metrics_json, calibration_json=calibration)
        db.add(entry)
    else:
        entry.model_name = run.selected_model
        entry.model_version = run.model_version
        entry.feature_set_version = run.feature_set_version
        entry.evaluation_metrics_json = run.evaluation_metrics_json
        entry.calibration_json = calibration
    return entry


def monitoring_snapshot(db: Session, workspace_id: str) -> dict:
    imports = db.scalars(select(DataImport).where(DataImport.workspace_id == workspace_id).order_by(DataImport.completed_at.desc()).limit(2)).all()
    runs = db.scalars(select(ForecastRun).where(ForecastRun.workspace_id == workspace_id, ForecastRun.status == "completed").order_by(ForecastRun.completed_at.desc()).limit(12)).all()
    failed_jobs = db.scalar(select(func.count()).select_from(Job).where(Job.workspace_id == workspace_id, Job.status == "failed")) or 0
    latest = runs[0] if runs else None
    previous = runs[1] if len(runs) > 1 else None
    confidence_change = None
    if latest and previous and latest.confidence_score is not None and previous.confidence_score is not None:
        confidence_change = latest.confidence_score - previous.confidence_score
    quality_change = None
    if len(imports) > 1 and imports[0].data_quality_score is not None and imports[1].data_quality_score is not None:
        quality_change = imports[0].data_quality_score - imports[1].data_quality_score
    alerts: list[dict] = []
    if latest and (latest.confidence_score or 0) < 60:
        alerts.append({"severity": "warning", "message": "Latest forecast confidence is below 60. Review calibration before operational use."})
    if quality_change is not None and quality_change <= -10:
        alerts.append({"severity": "warning", "message": "Latest source quality dropped by at least 10 points versus the prior import."})
    if failed_jobs:
        alerts.append({"severity": "warning", "message": f"{failed_jobs} failed background job(s) are retained in the operational record."})
    return {"latest_model": None if latest is None else {"run_id": latest.id, "model": latest.selected_model, "model_version": latest.model_version, "confidence_score": latest.confidence_score, "risk_level": latest.risk_level, "evaluation_metrics": latest.evaluation_metrics_json, "calibration": latest.uncertainty_metrics_json.get("calibration_metrics", {}), "completed_at": latest.completed_at}, "data_quality": {"latest": imports[0].data_quality_score if imports else None, "change_vs_prior": quality_change, "status": "observed" if imports else "awaiting_import"}, "forecast_drift": {"confidence_change_vs_prior": confidence_change, "status": "observed" if confidence_change is not None else "insufficient_history", "note": "Outcome drift requires realized post-forecast observations; this local monitor does not fabricate it."}, "failed_job_count": failed_jobs, "alerts": alerts}


def audit_events(db: Session, workspace_id: str, limit: int = 50) -> list[dict]:
    events = db.scalars(select(AuditLog).where(AuditLog.workspace_id == workspace_id).order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return [{"id": event.id, "action": event.action, "resource_type": event.resource_type, "resource_id": event.resource_id, "request_id": event.request_id, "metadata": event.metadata_json, "created_at": event.created_at} for event in events]
