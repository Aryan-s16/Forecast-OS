from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, Integer, JSON, LargeBinary, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(24), index=True, nullable=False, default="queued")
    progress: Mapped[int] = mapped_column(default=0, nullable=False)
    input_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(50), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(36), nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("workspace_id", "key", "endpoint", name="uq_idempotency_scope"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), nullable=False)
    key: Mapped[str] = mapped_column(String(255), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(120), nullable=False)
    response_status: Mapped[int] = mapped_column(nullable=False)
    response_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DataImport(Base):
    """Immutable provenance record for a single imported source file."""

    __tablename__ = "data_imports"
    __table_args__ = (
        UniqueConstraint("workspace_id", "raw_sha256", name="uq_data_import_content_scope"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), nullable=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="csv")
    source_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    raw_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="queued")
    transformation_version: Mapped[str] = mapped_column(String(32), nullable=False, default="phase-3.0.0")
    canonical_schema_version: Mapped[str] = mapped_column(String(32), nullable=False, default="marketing_daily.v1")
    reporting_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    source_profile_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    column_mapping_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    validation_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    data_quality_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    accepted_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ValidationFinding(Base):
    __tablename__ = "validation_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    data_import_id: Mapped[str] = mapped_column(ForeignKey("data_imports.id"), index=True, nullable=False)
    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    field: Mapped[str | None] = mapped_column(String(80), nullable=True)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    decision: Mapped[str] = mapped_column(String(48), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MarketingMetric(Base):
    """Canonical daily marketing facts, traceable to one source and transform version."""

    __tablename__ = "marketing_metrics"
    __table_args__ = (
        UniqueConstraint("workspace_id", "record_fingerprint", name="uq_metric_fingerprint_scope"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    data_import_id: Mapped[str] = mapped_column(ForeignKey("data_imports.id"), index=True, nullable=False)
    transformation_version: Mapped[str] = mapped_column(String(32), nullable=False)
    metric_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    attribution_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    platform: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    campaign_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    campaign_name: Mapped[str] = mapped_column(String(255), nullable=False)
    campaign_key: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    campaign_group: Mapped[str] = mapped_column(String(120), nullable=False, default="uncategorized")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    source_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    exchange_rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=1)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    spend: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=0)
    impressions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    clicks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    conversions: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=0)
    revenue: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=0)
    record_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_row_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DataSnapshot(Base):
    """An immutable, reproducible selection of Phase 3 warehouse sources."""

    __tablename__ = "data_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    source_import_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    metric_row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    daily_observation_count: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    reporting_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    data_fingerprint: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    quality_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    canonical_schema_version: Mapped[str] = mapped_column(String(32), nullable=False, default="marketing_daily.v1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ForecastRun(Base):
    """One versioned training attempt, its selected model, and its output artifact."""

    __tablename__ = "forecast_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    data_snapshot_id: Mapped[str | None] = mapped_column(ForeignKey("data_snapshots.id"), index=True, nullable=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="queued")
    forecast_horizon_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    feature_set_version: Mapped[str] = mapped_column(String(32), nullable=False, default="revenue_daily.v1")
    selected_model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    training_config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    candidate_metrics_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    evaluation_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    top_drivers_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    assumptions_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    uncertainty_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    simulation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    confidence_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    risk_level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    uncertainty_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    scenario_distribution_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    model_artifact: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    model_format: Mapped[str | None] = mapped_column(String(40), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ForecastPoint(Base):
    __tablename__ = "forecast_points"
    __table_args__ = (UniqueConstraint("forecast_run_id", "forecast_date", name="uq_forecast_point_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    forecast_run_id: Mapped[str] = mapped_column(ForeignKey("forecast_runs.id"), index=True, nullable=False)
    forecast_date: Mapped[date] = mapped_column(Date, nullable=False)
    projected_revenue: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    p05_revenue: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    p25_revenue: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    p50_revenue: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    p75_revenue: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    p95_revenue: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OptimizationRun(Base):
    """A versioned, explainable channel-allocation recommendation."""

    __tablename__ = "optimization_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    forecast_run_id: Mapped[str] = mapped_column(ForeignKey("forecast_runs.id"), index=True, nullable=False)
    data_snapshot_id: Mapped[str] = mapped_column(ForeignKey("data_snapshots.id"), index=True, nullable=False)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="queued")
    objective: Mapped[str] = mapped_column(String(24), nullable=False)
    total_budget: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    constraint_config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    baseline_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    response_curves_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    recommendation_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    sensitivity_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    solver_metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    assumptions_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IntelligenceRun(Base):
    """A reproducible, evidence-grounded specialist and supervisor brief."""

    __tablename__ = "intelligence_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    forecast_run_id: Mapped[str] = mapped_column(ForeignKey("forecast_runs.id"), index=True, nullable=False)
    optimization_run_id: Mapped[str] = mapped_column(ForeignKey("optimization_runs.id"), index=True, nullable=False)
    data_snapshot_id: Mapped[str] = mapped_column(ForeignKey("data_snapshots.id"), index=True, nullable=False)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="queued")
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(48), nullable=False)
    evidence_bundle_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    specialist_outputs_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    supervisor_output_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    feedback_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExecutiveDecisionRecord(Base):
    """An immutable Phase 8 decision package built from one completed intelligence brief."""

    __tablename__ = "executive_decision_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    intelligence_run_id: Mapped[str] = mapped_column(ForeignKey("intelligence_runs.id"), index=True, nullable=False)
    forecast_run_id: Mapped[str] = mapped_column(ForeignKey("forecast_runs.id"), index=True, nullable=False)
    optimization_run_id: Mapped[str] = mapped_column(ForeignKey("optimization_runs.id"), index=True, nullable=False)
    data_snapshot_id: Mapped[str] = mapped_column(ForeignKey("data_snapshots.id"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    decision_bundle_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    health_score_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    opportunities_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    explainability_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    assumptions_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    model_performance_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    query_history_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SavedScenario(Base):
    """A replayable planning scenario limited to recorded optimization sensitivity evidence."""

    __tablename__ = "saved_scenarios"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    executive_decision_record_id: Mapped[str] = mapped_column(ForeignKey("executive_decision_records.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    budget_change_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    outcome_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    assumptions_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BoardReport(Base):
    """A reviewed board-artifact manifest rendered only from a frozen decision package."""

    __tablename__ = "board_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    executive_decision_record_id: Mapped[str] = mapped_column(ForeignKey("executive_decision_records.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="generated")
    manifest_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WorkspaceMember(Base):
    """A workspace-scoped human identity and its least-privilege role."""

    __tablename__ = "workspace_members"
    __table_args__ = (UniqueConstraint("workspace_id", "email", name="uq_workspace_member_email"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    role: Mapped[str] = mapped_column(String(24), nullable=False, default="viewer")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class WorkspaceApiKey(Base):
    """Hashed, revocable scoped API key. The raw secret is never persisted."""

    __tablename__ = "workspace_api_keys"
    __table_args__ = (UniqueConstraint("key_hash", name="uq_workspace_api_key_hash"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(20), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False, default="viewer")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ScheduledReport(Base):
    """An auditable delivery intent; sending is activated only with a configured provider."""

    __tablename__ = "scheduled_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    executive_decision_record_id: Mapped[str | None] = mapped_column(ForeignKey("executive_decision_records.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    schedule: Mapped[str] = mapped_column(String(120), nullable=False)
    recipients_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    delivery_status: Mapped[str] = mapped_column(String(32), nullable=False, default="provider_not_configured")
    last_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NotificationSubscription(Base):
    __tablename__ = "notification_subscriptions"
    __table_args__ = (UniqueConstraint("workspace_id", "email", "event_type", name="uq_notification_subscription"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    enabled: Mapped[bool] = mapped_column(nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ModelRegistryEntry(Base):
    """Promoted model metadata for operational traceability; artifact stays with its run."""

    __tablename__ = "model_registry_entries"
    __table_args__ = (UniqueConstraint("forecast_run_id", name="uq_model_registry_forecast_run"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True, nullable=False)
    forecast_run_id: Mapped[str] = mapped_column(ForeignKey("forecast_runs.id"), index=True, nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    model_version: Mapped[str] = mapped_column(String(160), nullable=False)
    feature_set_version: Mapped[str] = mapped_column(String(80), nullable=False)
    evaluation_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    calibration_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(String(32), nullable=False, default="registered")
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
