from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class ApiMeta(BaseModel):
    request_id: str


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str = "forecastos-api"


class JobResponse(BaseModel):
    id: str
    kind: str
    status: str
    progress: int
    result: dict | None = None
    error: str | None = None
    created_at: datetime | None = None


class UploadResponse(BaseModel):
    job: JobResponse
    source: "DataSourceSummary"
    accepted_bytes: int
    message: str


class BaselineForecastResponse(BaseModel):
    horizon_days: int = Field(ge=7, le=365)
    projected_revenue: float
    projected_roas: float
    projected_profit: float
    confidence: int
    model_version: str
    source: Literal["phase_2_baseline"]


class SimulationRequest(BaseModel):
    scenario: Literal["expected", "upside", "downside"] = "expected"
    google_allocation: int = Field(default=46, ge=0, le=100)
    meta_allocation: int = Field(default=31, ge=0, le=100)


class ForecastTrainingRequest(BaseModel):
    source_ids: list[str] = Field(min_length=1, max_length=100)
    forecast_horizon_days: int = Field(default=30, ge=7, le=90)


class ForecastPointResponse(BaseModel):
    date: date
    projected_revenue: float
    p05_revenue: float
    p25_revenue: float
    p50_revenue: float
    p75_revenue: float
    p95_revenue: float


class ForecastUncertaintyResponse(BaseModel):
    uncertainty_version: str
    simulation_count: int = Field(ge=5_000)
    confidence_score: int = Field(ge=0, le=100)
    risk_level: Literal["low", "medium", "high"]
    calibration_metrics: dict
    scenario_distribution: dict


class ForecastRunResponse(BaseModel):
    id: str
    job_id: str | None = None
    status: str
    data_snapshot_id: str | None = None
    forecast_horizon_days: int
    feature_set_version: str
    selected_model: str | None = None
    model_version: str | None = None
    candidate_metrics: list[dict] = Field(default_factory=list)
    evaluation_metrics: dict = Field(default_factory=dict)
    top_drivers: list[dict] = Field(default_factory=list)
    assumptions: dict = Field(default_factory=dict)
    uncertainty_version: str | None = None
    simulation_count: int = Field(default=0, ge=0)
    confidence_score: int | None = Field(default=None, ge=0, le=100)
    risk_level: Literal["low", "medium", "high"] | None = None
    uncertainty_metrics: dict = Field(default_factory=dict)
    scenario_distribution: dict = Field(default_factory=dict)
    error: str | None = None
    created_at: datetime | None = None
    completed_at: datetime | None = None


class ForecastRunsResponse(BaseModel):
    items: list[ForecastRunResponse]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total: int = Field(ge=0)


class ForecastTrainingResponse(BaseModel):
    job: JobResponse
    run: ForecastRunResponse
    message: str


class ForecastResponse(BaseModel):
    run_id: str
    data_snapshot_id: str
    model_version: str
    selected_model: str
    feature_set_version: str
    horizon_days: int = Field(ge=7, le=90)
    projected_revenue: float
    projected_spend: float
    projected_roas: float
    projected_profit: float
    evaluation_metrics: dict
    top_drivers: list[dict]
    assumptions: dict
    uncertainty: ForecastUncertaintyResponse
    series: list[ForecastPointResponse]
    source: Literal["phase_5_calibrated"]


class OptimizationChannelConstraintRequest(BaseModel):
    channel: str = Field(min_length=1, max_length=120)
    min_budget: float | None = Field(default=None, ge=0)
    max_budget: float | None = Field(default=None, ge=0)
    locked_budget: float | None = Field(default=None, ge=0)


class OptimizationRunRequest(BaseModel):
    forecast_run_id: str = Field(min_length=1, max_length=36)
    total_budget: float = Field(gt=0, le=100_000_000)
    objective: Literal["revenue", "roas", "profit"] = "revenue"
    pacing_limit_pct: float | None = Field(default=0.50, ge=0, le=1)
    channel_constraints: list[OptimizationChannelConstraintRequest] = Field(default_factory=list, max_length=100)


class OptimizationPreflightChannel(BaseModel):
    channel: str
    observation_days: int
    baseline_horizon_budget: float
    baseline_share: float
    historical_roas: float
    curve_fit_r2: float


class OptimizationPreflightResponse(BaseModel):
    forecast_run_id: str
    data_snapshot_id: str
    reporting_currency: str
    forecast_horizon_days: int
    suggested_budget: float
    channels: list[OptimizationPreflightChannel]
    assumptions: dict


class OptimizationRunResponse(BaseModel):
    id: str
    job_id: str | None = None
    status: str
    forecast_run_id: str
    data_snapshot_id: str
    objective: Literal["revenue", "roas", "profit"]
    total_budget: float
    constraint_config: dict = Field(default_factory=dict)
    baseline: dict = Field(default_factory=dict)
    response_curves: list[dict] = Field(default_factory=list)
    recommendation: dict = Field(default_factory=dict)
    sensitivity: list[dict] = Field(default_factory=list)
    solver_metadata: dict = Field(default_factory=dict)
    assumptions: dict = Field(default_factory=dict)
    approval_status: Literal["draft", "approved"]
    approved_at: datetime | None = None
    error: str | None = None
    created_at: datetime | None = None
    completed_at: datetime | None = None


class OptimizationRunsResponse(BaseModel):
    items: list[OptimizationRunResponse]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total: int = Field(ge=0)


class OptimizationRunCreateResponse(BaseModel):
    job: JobResponse
    run: OptimizationRunResponse
    message: str


class IntelligenceRunRequest(BaseModel):
    forecast_run_id: str = Field(min_length=1, max_length=36)
    optimization_run_id: str = Field(min_length=1, max_length=36)
    provider: Literal["deterministic", "openai", "gemini"] | None = None


class IntelligencePreflightResponse(BaseModel):
    forecast_run_id: str
    optimization_run_id: str
    data_snapshot_id: str
    provider: Literal["deterministic", "openai", "gemini"]
    model: str
    evidence: list[dict]
    assumptions: dict


class IntelligenceFeedbackRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(min_length=1, max_length=1_000)


class IntelligenceRunResponse(BaseModel):
    id: str
    job_id: str | None = None
    status: str
    forecast_run_id: str
    optimization_run_id: str
    data_snapshot_id: str
    provider: Literal["deterministic", "openai", "gemini"]
    model: str
    prompt_version: str
    evidence_bundle: dict = Field(default_factory=dict)
    specialist_outputs: list[dict] = Field(default_factory=list)
    supervisor_output: dict = Field(default_factory=dict)
    feedback: list[dict] = Field(default_factory=list)
    error: str | None = None
    created_at: datetime | None = None
    completed_at: datetime | None = None


class IntelligenceRunsResponse(BaseModel):
    items: list[IntelligenceRunResponse]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total: int = Field(ge=0)


class IntelligenceRunCreateResponse(BaseModel):
    job: JobResponse
    run: IntelligenceRunResponse
    message: str


class ExecutiveDecisionRequest(BaseModel):
    intelligence_run_id: str = Field(min_length=1, max_length=36)
    title: str | None = Field(default=None, min_length=1, max_length=160)


class ExecutiveReviewRequest(BaseModel):
    note: str = Field(min_length=1, max_length=1_000)


class ExecutiveScenarioRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    budget_change_pct: Literal[-0.20, -0.10, 0.10, 0.20]


class ExecutiveQuestionRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1_000)


class SavedScenarioResponse(BaseModel):
    id: str
    name: str
    budget_change_pct: float
    outcome: dict = Field(default_factory=dict)
    assumptions: dict = Field(default_factory=dict)
    created_at: datetime | None = None


class BoardReportResponse(BaseModel):
    id: str
    status: str
    content_hash: str
    manifest: dict = Field(default_factory=dict)
    generated_at: datetime | None = None


class ExecutiveDecisionResponse(BaseModel):
    id: str
    title: str
    intelligence_run_id: str
    forecast_run_id: str
    optimization_run_id: str
    data_snapshot_id: str
    decision_bundle: dict = Field(default_factory=dict)
    health_score: dict = Field(default_factory=dict)
    opportunities: list[dict] = Field(default_factory=list)
    explainability: dict = Field(default_factory=dict)
    assumptions: dict = Field(default_factory=dict)
    model_performance: dict = Field(default_factory=dict)
    query_history: list[dict] = Field(default_factory=list)
    review_status: Literal["draft", "reviewed"]
    review_note: str | None = None
    reviewed_at: datetime | None = None
    scenarios: list[SavedScenarioResponse] = Field(default_factory=list)
    reports: list[BoardReportResponse] = Field(default_factory=list)
    created_at: datetime | None = None


class ExecutiveDecisionsResponse(BaseModel):
    items: list[ExecutiveDecisionResponse]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total: int = Field(ge=0)


class ExecutiveQuestionResponse(BaseModel):
    answer: str
    citations: list[str]
    scope: str
    lineage: dict


class RiskItem(BaseModel):
    title: str
    severity: Literal["low", "medium", "high"]
    signal: str


class RisksResponse(BaseModel):
    score: int = Field(ge=0, le=100)
    source: Literal["phase_2_baseline"]
    items: list[RiskItem]


class InsightItem(BaseModel):
    category: str
    title: str
    evidence: str


class InsightsResponse(BaseModel):
    source: Literal["phase_2_baseline"]
    items: list[InsightItem]


class ReportItem(BaseModel):
    id: str
    name: str
    status: str
    generated_at: datetime | None = None


class ReportsResponse(BaseModel):
    reports: list[ReportItem]


class DataSourceSummary(BaseModel):
    id: str
    job_id: str | None = None
    provider: str
    source_name: str
    status: str
    byte_size: int
    raw_sha256: str
    transformation_version: str
    canonical_schema_version: str
    reporting_currency: str
    data_quality_score: int | None = None
    total_rows: int
    accepted_rows: int
    rejected_rows: int
    duplicate_rows: int
    created_at: datetime | None = None
    completed_at: datetime | None = None


class DataSourceDetail(DataSourceSummary):
    source_profile: dict
    column_mapping: dict
    validation_summary: dict


class DataSourcesResponse(BaseModel):
    items: list[DataSourceSummary]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=1000)
    total: int = Field(ge=0)


class ValidationFindingResponse(BaseModel):
    id: str
    row_number: int | None = None
    severity: Literal["error", "warning", "info"]
    field: str | None = None
    code: str
    message: str
    decision: str
    metadata: dict
    created_at: datetime | None = None


class ValidationReportResponse(BaseModel):
    source: DataSourceDetail
    findings: list[ValidationFindingResponse]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total: int = Field(ge=0)


class WarehouseMetricResponse(BaseModel):
    id: str
    source_id: str
    transformation_version: str
    metric_date: date
    attribution_date: date
    platform: str
    campaign_id: str | None = None
    campaign_name: str
    campaign_key: str
    campaign_group: str
    currency: str
    source_currency: str
    exchange_rate: float
    timezone: str
    spend: float
    impressions: int
    clicks: int
    conversions: float
    revenue: float
    source_row_number: int


class WarehouseMetricsResponse(BaseModel):
    items: list[WarehouseMetricResponse]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total: int = Field(ge=0)


class ConnectorResponse(BaseModel):
    key: str
    display_name: str
    auth_kind: str
    status: Literal["available", "credentials_required"]
    supports_csv_export: bool
    description: str


class ConnectorsResponse(BaseModel):
    items: list[ConnectorResponse]


class EnterpriseMemberRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    display_name: str | None = Field(default=None, max_length=160)
    role: Literal["viewer", "editor", "reviewer", "admin"] = "viewer"


class EnterpriseApiKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    role: Literal["viewer", "editor", "reviewer", "admin"] = "viewer"
    expires_at: datetime | None = None


class EnterpriseScheduleRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    schedule: str = Field(min_length=5, max_length=120)
    recipients: list[str] = Field(min_length=1, max_length=50)
    decision_record_id: str | None = Field(default=None, min_length=1, max_length=36)


class EnterpriseNotificationRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    event_type: Literal["forecast.completed", "optimization.approved", "board_report.generated", "model.monitoring.alert"]
