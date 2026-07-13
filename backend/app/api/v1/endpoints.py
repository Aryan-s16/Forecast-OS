import csv
from datetime import date, datetime, timezone
from decimal import Decimal
from io import StringIO
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import request_id
from app.core.database import get_db
from app.core.security import WorkspaceContext, require_workspace
from app.data.connectors import CONNECTORS
from app.data.storage import content_checksum, store_raw_csv
from app.executive.service import (
    ExecutiveDataError,
    ask_decision_question,
    create_board_report,
    create_decision_record,
    render_board_pdf,
    render_board_pptx,
    scenario_from_optimization,
    serialize_board_report,
    serialize_decision_record,
)
from app.enterprise.service import NOTIFICATION_EVENTS, ROLES, audit_events, issue_api_key, monitoring_snapshot, serialize_api_key, serialize_member, serialize_schedule, serialize_subscription, sync_model_registry
from app.forecast.service import ForecastDataError, serialize_forecast_run, simulate, trained_forecast
from app.agents.service import INTELLIGENCE_VERSION, PROMPT_VERSION, IntelligenceDataError, build_evidence_bundle, intelligence_preflight, serialize_intelligence_run
from app.llm.providers import configured_model
from app.models.tables import BoardReport, DataImport, ExecutiveDecisionRecord, ForecastRun, IntelligenceRun, Job, MarketingMetric, ModelRegistryEntry, NotificationSubscription, OptimizationRun, SavedScenario, ScheduledReport, ValidationFinding, WorkspaceApiKey, WorkspaceMember
from app.optimization.service import OptimizationDataError, optimization_preflight, serialize_optimization_run
from app.schemas.api import (
    BaselineForecastResponse,
    ConnectorsResponse,
    DataSourceDetail,
    DataSourceSummary,
    DataSourcesResponse,
    ExecutiveDecisionRequest,
    ExecutiveDecisionResponse,
    ExecutiveDecisionsResponse,
    ExecutiveQuestionRequest,
    ExecutiveQuestionResponse,
    ExecutiveReviewRequest,
    ExecutiveScenarioRequest,
    EnterpriseApiKeyRequest,
    EnterpriseMemberRequest,
    EnterpriseNotificationRequest,
    EnterpriseScheduleRequest,
    ForecastResponse,
    ForecastRunResponse,
    ForecastRunsResponse,
    ForecastTrainingRequest,
    ForecastTrainingResponse,
    InsightsResponse,
    IntelligenceFeedbackRequest,
    IntelligencePreflightResponse,
    IntelligenceRunCreateResponse,
    IntelligenceRunRequest,
    IntelligenceRunResponse,
    IntelligenceRunsResponse,
    JobResponse,
    OptimizationPreflightResponse,
    OptimizationRunCreateResponse,
    OptimizationRunRequest,
    OptimizationRunResponse,
    OptimizationRunsResponse,
    ReportsResponse,
    RisksResponse,
    SimulationRequest,
    UploadResponse,
    ValidationReportResponse,
    WarehouseMetricsResponse,
)
from app.services.audit import record_audit
from app.services.idempotency import find_idempotent_response, store_idempotent_response
from app.services.jobs import create_job, dispatch_job, serialize_job

router = APIRouter(prefix="/api/v1", tags=["v1"])


def serialize_data_source(data_import: DataImport, *, detail: bool = False) -> dict:
    source = {
        "id": data_import.id,
        "job_id": data_import.job_id,
        "provider": data_import.provider,
        "source_name": data_import.source_name,
        "status": data_import.status,
        "byte_size": data_import.byte_size,
        "raw_sha256": data_import.raw_sha256,
        "transformation_version": data_import.transformation_version,
        "canonical_schema_version": data_import.canonical_schema_version,
        "reporting_currency": data_import.reporting_currency,
        "data_quality_score": data_import.data_quality_score,
        "total_rows": data_import.total_rows,
        "accepted_rows": data_import.accepted_rows,
        "rejected_rows": data_import.rejected_rows,
        "duplicate_rows": data_import.duplicate_rows,
        "created_at": data_import.created_at,
        "completed_at": data_import.completed_at,
    }
    if detail:
        source.update(
            {
                "source_profile": data_import.source_profile_json,
                "column_mapping": data_import.column_mapping_json,
                "validation_summary": data_import.validation_summary_json,
            }
        )
    return source


def serialize_metric(metric: MarketingMetric) -> dict:
    return {
        "id": metric.id,
        "source_id": metric.data_import_id,
        "transformation_version": metric.transformation_version,
        "metric_date": metric.metric_date,
        "attribution_date": metric.attribution_date,
        "platform": metric.platform,
        "campaign_id": metric.campaign_id,
        "campaign_name": metric.campaign_name,
        "campaign_key": metric.campaign_key,
        "campaign_group": metric.campaign_group,
        "currency": metric.currency,
        "source_currency": metric.source_currency,
        "exchange_rate": float(metric.exchange_rate),
        "timezone": metric.timezone,
        "spend": float(metric.spend),
        "impressions": metric.impressions,
        "clicks": metric.clicks,
        "conversions": float(metric.conversions),
        "revenue": float(metric.revenue),
        "source_row_number": metric.source_row_number,
    }


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_csv(
    request: Request,
    file: UploadFile = File(...),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> UploadResponse | JSONResponse:
    endpoint = "/api/v1/upload"
    previous = find_idempotent_response(db, context.workspace.id, idempotency_key, endpoint)
    if previous is not None:
        return JSONResponse(status_code=previous.response_status, content=previous.response_json)
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Only CSV uploads are accepted")
    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Upload is empty")
    from app.core.config import get_settings

    if len(payload) > get_settings().max_upload_bytes:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Upload exceeds size limit")
    checksum = content_checksum(payload)
    existing_import = db.scalar(
        select(DataImport).where(
            DataImport.workspace_id == context.workspace.id,
            DataImport.raw_sha256 == checksum,
        )
    )
    if existing_import is not None:
        existing_job = db.get(Job, existing_import.job_id) if existing_import.job_id else None
        if existing_job is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Existing source is missing its job record")
        response = UploadResponse(
            job=JobResponse(**serialize_job(existing_job)),
            source=DataSourceSummary(**serialize_data_source(existing_import)),
            accepted_bytes=len(payload),
            message="Identical source already exists; no duplicate import was created.",
        )
        store_idempotent_response(
            db,
            workspace_id=context.workspace.id,
            key=idempotency_key,
            endpoint=endpoint,
            status=status.HTTP_202_ACCEPTED,
            response=jsonable_encoder(response),
        )
        db.commit()
        return response

    storage_key = store_raw_csv(payload, checksum)
    data_import = DataImport(
        id=str(uuid4()),
        workspace_id=context.workspace.id,
        provider="csv",
        source_name=file.filename,
        content_type=file.content_type,
        raw_sha256=checksum,
        raw_storage_key=storage_key,
        byte_size=len(payload),
        reporting_currency=get_settings().reporting_currency.upper(),
    )
    db.add(data_import)
    db.commit()
    db.refresh(data_import)
    job = create_job(
        db,
        workspace_id=context.workspace.id,
        kind="ingestion",
        payload={"import_id": data_import.id, "filename": file.filename, "content_type": file.content_type, "bytes": len(payload)},
        request_id=request_id(request),
    )
    data_import.job_id = job.id
    record_audit(
        db,
        workspace_id=context.workspace.id,
        action="data_import.created",
        resource_type="data_import",
        resource_id=data_import.id,
        request_id=request_id(request),
        metadata={"filename": file.filename, "raw_sha256": checksum, "bytes": len(payload)},
    )
    db.commit()
    dispatch_job(job.id)
    db.refresh(job)
    db.refresh(data_import)
    response = UploadResponse(
        job=JobResponse(**serialize_job(job)),
        source=DataSourceSummary(**serialize_data_source(data_import)),
        accepted_bytes=len(payload),
        message="CSV received. Validation, normalization, and warehouse writing have started.",
    )
    store_idempotent_response(
        db,
        workspace_id=context.workspace.id,
        key=idempotency_key,
        endpoint=endpoint,
        status=status.HTTP_202_ACCEPTED,
        response=jsonable_encoder(response),
    )
    db.commit()
    return response


@router.get("/connectors", response_model=ConnectorsResponse)
def list_connectors(context: WorkspaceContext = Depends(require_workspace)) -> ConnectorsResponse:
    return ConnectorsResponse(items=[connector.serialize() for connector in CONNECTORS])


@router.get("/data-sources", response_model=DataSourcesResponse)
def list_data_sources(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=1000),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> DataSourcesResponse:
    statement = select(DataImport).where(DataImport.workspace_id == context.workspace.id)
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    imports = db.scalars(
        statement.order_by(DataImport.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return DataSourcesResponse(items=[serialize_data_source(data_import) for data_import in imports], page=page, page_size=page_size, total=total)


@router.get("/data-sources/{source_id}", response_model=DataSourceDetail)
def get_data_source(
    source_id: str,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> DataSourceDetail:
    data_import = db.get(DataImport, source_id)
    if data_import is None or data_import.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data source not found")
    return DataSourceDetail(**serialize_data_source(data_import, detail=True))


@router.get("/data-sources/{source_id}/validation", response_model=ValidationReportResponse)
def get_validation_report(
    source_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ValidationReportResponse:
    data_import = db.get(DataImport, source_id)
    if data_import is None or data_import.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data source not found")
    statement = select(ValidationFinding).where(
        ValidationFinding.workspace_id == context.workspace.id,
        ValidationFinding.data_import_id == source_id,
    )
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    findings = db.scalars(
        statement.order_by(ValidationFinding.row_number.asc(), ValidationFinding.created_at.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return ValidationReportResponse(
        source=DataSourceDetail(**serialize_data_source(data_import, detail=True)),
        findings=[
            {
                "id": finding.id,
                "row_number": finding.row_number,
                "severity": finding.severity,
                "field": finding.field,
                "code": finding.code,
                "message": finding.message,
                "decision": finding.decision,
                "metadata": finding.metadata_json,
                "created_at": finding.created_at,
            }
            for finding in findings
        ],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get("/warehouse/metrics", response_model=WarehouseMetricsResponse)
def list_warehouse_metrics(
    source_id: str | None = None,
    platform: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> WarehouseMetricsResponse:
    statement = select(MarketingMetric).where(MarketingMetric.workspace_id == context.workspace.id)
    if source_id:
        statement = statement.where(MarketingMetric.data_import_id == source_id)
    if platform:
        statement = statement.where(MarketingMetric.platform == platform.lower())
    if start_date:
        statement = statement.where(MarketingMetric.metric_date >= start_date)
    if end_date:
        statement = statement.where(MarketingMetric.metric_date <= end_date)
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    metrics = db.scalars(
        statement.order_by(MarketingMetric.metric_date.desc(), MarketingMetric.source_row_number.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return WarehouseMetricsResponse(items=[serialize_metric(metric) for metric in metrics], page=page, page_size=page_size, total=total)


@router.get("/jobs/{job_id}", response_model=JobResponse)
def get_job(
    job_id: str,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> JobResponse:
    job = db.get(Job, job_id)
    if job is None or job.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return JobResponse(**serialize_job(job))


@router.post("/forecast/runs", response_model=ForecastTrainingResponse, status_code=status.HTTP_202_ACCEPTED)
def create_forecast_run(
    request: Request,
    body: ForecastTrainingRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ForecastTrainingResponse | JSONResponse:
    endpoint = "/api/v1/forecast/runs"
    previous = find_idempotent_response(db, context.workspace.id, idempotency_key, endpoint)
    if previous is not None:
        return JSONResponse(status_code=previous.response_status, content=previous.response_json)
    run = ForecastRun(
        id=str(uuid4()),
        workspace_id=context.workspace.id,
        status="queued",
        forecast_horizon_days=body.forecast_horizon_days,
        training_config_json={"source_ids": body.source_ids, "forecast_horizon_days": body.forecast_horizon_days},
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    job = create_job(
        db,
        workspace_id=context.workspace.id,
        kind="forecast_training",
        payload={"forecast_run_id": run.id},
        request_id=request_id(request),
    )
    run.job_id = job.id
    record_audit(
        db,
        workspace_id=context.workspace.id,
        action="forecast.training_requested",
        resource_type="forecast_run",
        resource_id=run.id,
        request_id=request_id(request),
        metadata=body.model_dump(),
    )
    db.commit()
    dispatch_job(job.id)
    db.refresh(job)
    db.refresh(run)
    response = ForecastTrainingResponse(
        job=JobResponse(**serialize_job(job)),
        run=ForecastRunResponse(**serialize_forecast_run(run)),
        message="Forecast training queued. The selected source will be quality-gated, backtested, and simulated before calibrated percentile bands are stored.",
    )
    store_idempotent_response(
        db,
        workspace_id=context.workspace.id,
        key=idempotency_key,
        endpoint=endpoint,
        status=status.HTTP_202_ACCEPTED,
        response=jsonable_encoder(response),
    )
    db.commit()
    return response


@router.get("/forecast/runs", response_model=ForecastRunsResponse)
def list_forecast_runs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ForecastRunsResponse:
    statement = select(ForecastRun).where(ForecastRun.workspace_id == context.workspace.id)
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    runs = db.scalars(
        statement.order_by(ForecastRun.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return ForecastRunsResponse(
        items=[serialize_forecast_run(run) for run in runs], page=page, page_size=page_size, total=total
    )


@router.get("/forecast/runs/{run_id}", response_model=ForecastRunResponse)
def get_forecast_run(
    run_id: str,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ForecastRunResponse:
    run = db.get(ForecastRun, run_id)
    if run is None or run.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Forecast run not found")
    return ForecastRunResponse(**serialize_forecast_run(run))


@router.get("/forecast", response_model=ForecastResponse)
def get_forecast(
    run_id: str | None = None,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ForecastResponse:
    try:
        response = trained_forecast(db, context.workspace.id, run_id)
    except ForecastDataError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    record_audit(db, workspace_id=context.workspace.id, action="forecast.read", resource_type="forecast", resource_id=str(uuid4()), request_id=None)
    db.commit()
    return response


@router.post("/simulate", response_model=BaselineForecastResponse)
def run_simulation(
    body: SimulationRequest,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> BaselineForecastResponse:
    response = simulate(body)
    record_audit(db, workspace_id=context.workspace.id, action="simulation.created", resource_type="simulation", resource_id=str(uuid4()), request_id=None, metadata=body.model_dump())
    db.commit()
    return response


@router.get("/optimization/preflight", response_model=OptimizationPreflightResponse)
def get_optimization_preflight(
    forecast_run_id: str,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> OptimizationPreflightResponse:
    try:
        return OptimizationPreflightResponse(**optimization_preflight(db, context.workspace.id, forecast_run_id))
    except OptimizationDataError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/optimization/runs", response_model=OptimizationRunCreateResponse, status_code=status.HTTP_202_ACCEPTED)
def create_optimization_run(
    request: Request,
    body: OptimizationRunRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> OptimizationRunCreateResponse | JSONResponse:
    endpoint = "/api/v1/optimization/runs"
    previous = find_idempotent_response(db, context.workspace.id, idempotency_key, endpoint)
    if previous is not None:
        return JSONResponse(status_code=previous.response_status, content=previous.response_json)
    try:
        preflight = optimization_preflight(db, context.workspace.id, body.forecast_run_id)
    except OptimizationDataError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    constraint_config = {
        "pacing_limit_pct": body.pacing_limit_pct,
        "channel_constraints": [item.model_dump() for item in body.channel_constraints],
    }
    run = OptimizationRun(
        id=str(uuid4()),
        workspace_id=context.workspace.id,
        forecast_run_id=body.forecast_run_id,
        data_snapshot_id=preflight["data_snapshot_id"],
        status="queued",
        objective=body.objective,
        total_budget=Decimal(str(body.total_budget)),
        constraint_config_json=constraint_config,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    job = create_job(
        db,
        workspace_id=context.workspace.id,
        kind="optimization",
        payload={"optimization_run_id": run.id},
        request_id=request_id(request),
    )
    run.job_id = job.id
    record_audit(
        db,
        workspace_id=context.workspace.id,
        action="optimization.requested",
        resource_type="optimization_run",
        resource_id=run.id,
        request_id=request_id(request),
        metadata={"forecast_run_id": body.forecast_run_id, **body.model_dump()},
    )
    db.commit()
    dispatch_job(job.id)
    db.refresh(job)
    db.refresh(run)
    response = OptimizationRunCreateResponse(
        job=JobResponse(**serialize_job(job)),
        run=OptimizationRunResponse(**serialize_optimization_run(run)),
        message="Budget optimization queued. It will learn channel response curves from the forecast's immutable source snapshot and solve the requested hard constraints.",
    )
    store_idempotent_response(
        db,
        workspace_id=context.workspace.id,
        key=idempotency_key,
        endpoint=endpoint,
        status=status.HTTP_202_ACCEPTED,
        response=jsonable_encoder(response),
    )
    db.commit()
    return response


@router.get("/optimization/runs", response_model=OptimizationRunsResponse)
def list_optimization_runs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> OptimizationRunsResponse:
    statement = select(OptimizationRun).where(OptimizationRun.workspace_id == context.workspace.id)
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    runs = db.scalars(
        statement.order_by(OptimizationRun.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return OptimizationRunsResponse(
        items=[OptimizationRunResponse(**serialize_optimization_run(run)) for run in runs],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get("/optimization/runs/{optimization_run_id}", response_model=OptimizationRunResponse)
def get_optimization_run(
    optimization_run_id: str,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> OptimizationRunResponse:
    run = db.get(OptimizationRun, optimization_run_id)
    if run is None or run.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found")
    return OptimizationRunResponse(**serialize_optimization_run(run))


@router.post("/optimization/runs/{optimization_run_id}/approve", response_model=OptimizationRunResponse)
def approve_optimization_run(
    optimization_run_id: str,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> OptimizationRunResponse | JSONResponse:
    endpoint = f"/api/v1/optimization/runs/{optimization_run_id}/approve"
    previous = find_idempotent_response(db, context.workspace.id, idempotency_key, endpoint)
    if previous is not None:
        return JSONResponse(status_code=previous.response_status, content=previous.response_json)
    run = db.get(OptimizationRun, optimization_run_id)
    if run is None or run.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found")
    if run.status != "completed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only a completed optimization can be approved.")
    run.approval_status = "approved"
    run.approved_at = datetime.now(timezone.utc)
    record_audit(
        db,
        workspace_id=context.workspace.id,
        action="optimization.approved",
        resource_type="optimization_run",
        resource_id=run.id,
        request_id=request_id(request),
        metadata={"external_action": "none", "approval_status": run.approval_status},
    )
    db.commit()
    db.refresh(run)
    response = OptimizationRunResponse(**serialize_optimization_run(run))
    store_idempotent_response(
        db,
        workspace_id=context.workspace.id,
        key=idempotency_key,
        endpoint=endpoint,
        status=status.HTTP_200_OK,
        response=jsonable_encoder(response),
    )
    db.commit()
    return response


@router.get("/optimization/runs/{optimization_run_id}/export")
def export_optimization_run(
    optimization_run_id: str,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> Response:
    run = db.get(OptimizationRun, optimization_run_id)
    if run is None or run.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Optimization run not found")
    if run.status != "completed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only a completed optimization can be exported.")
    if run.approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approve the local recommendation before exporting. ForecastOS never changes an ad-platform budget.",
        )
    output = StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=[
            "channel",
            "recommended_budget",
            "baseline_budget",
            "change",
            "share",
            "marginal_revenue_per_100",
            "marginal_conversions_per_100",
            "bound_min",
            "bound_max",
        ],
    )
    writer.writeheader()
    writer.writerows(run.recommendation_json.get("allocation", []))
    record_audit(
        db,
        workspace_id=context.workspace.id,
        action="optimization.exported",
        resource_type="optimization_run",
        resource_id=run.id,
        request_id=None,
        metadata={"format": "csv", "external_action": "none"},
    )
    db.commit()
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="forecastos-optimization-{run.id}.csv"'},
    )


@router.post("/optimize", include_in_schema=False, status_code=status.HTTP_410_GONE)
def retired_optimization_endpoint() -> None:
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="The Phase 2 optimizer was retired. Create a versioned optimization through /api/v1/optimization/runs.",
    )


@router.get("/intelligence/preflight", response_model=IntelligencePreflightResponse)
def get_intelligence_preflight(
    forecast_run_id: str,
    optimization_run_id: str,
    provider: str | None = None,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> IntelligencePreflightResponse:
    try:
        return IntelligencePreflightResponse(
            **intelligence_preflight(db, context.workspace.id, forecast_run_id, optimization_run_id, provider)
        )
    except IntelligenceDataError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/intelligence/runs", response_model=IntelligenceRunCreateResponse, status_code=status.HTTP_202_ACCEPTED)
def create_intelligence_run(
    request: Request,
    body: IntelligenceRunRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> IntelligenceRunCreateResponse | JSONResponse:
    endpoint = "/api/v1/intelligence/runs"
    previous = find_idempotent_response(db, context.workspace.id, idempotency_key, endpoint)
    if previous is not None:
        return JSONResponse(status_code=previous.response_status, content=previous.response_json)
    try:
        preflight = intelligence_preflight(
            db, context.workspace.id, body.forecast_run_id, body.optimization_run_id, body.provider
        )
        evidence_bundle = build_evidence_bundle(
            db, context.workspace.id, body.forecast_run_id, body.optimization_run_id
        )
    except IntelligenceDataError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    provider = preflight["provider"]
    run = IntelligenceRun(
        id=str(uuid4()),
        workspace_id=context.workspace.id,
        forecast_run_id=body.forecast_run_id,
        optimization_run_id=body.optimization_run_id,
        data_snapshot_id=preflight["data_snapshot_id"],
        status="queued",
        provider=provider,
        model=configured_model(provider),
        prompt_version=PROMPT_VERSION,
        evidence_bundle_json=evidence_bundle,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    job = create_job(
        db,
        workspace_id=context.workspace.id,
        kind="intelligence",
        payload={"intelligence_run_id": run.id},
        request_id=request_id(request),
    )
    run.job_id = job.id
    record_audit(
        db,
        workspace_id=context.workspace.id,
        action="intelligence.requested",
        resource_type="intelligence_run",
        resource_id=run.id,
        request_id=request_id(request),
        metadata={
            "forecast_run_id": body.forecast_run_id,
            "optimization_run_id": body.optimization_run_id,
            "provider": provider,
            "model": run.model,
            "evidence_version": INTELLIGENCE_VERSION,
        },
    )
    db.commit()
    dispatch_job(job.id)
    db.refresh(job)
    db.refresh(run)
    response = IntelligenceRunCreateResponse(
        job=JobResponse(**serialize_job(job)),
        run=IntelligenceRunResponse(**serialize_intelligence_run(run)),
        message="Grounded specialist and supervisor brief queued. Every recommendation will retain citations to the frozen forecast, optimization, snapshot, and source-quality evidence.",
    )
    store_idempotent_response(
        db,
        workspace_id=context.workspace.id,
        key=idempotency_key,
        endpoint=endpoint,
        status=status.HTTP_202_ACCEPTED,
        response=jsonable_encoder(response),
    )
    db.commit()
    return response


@router.get("/intelligence/runs", response_model=IntelligenceRunsResponse)
def list_intelligence_runs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> IntelligenceRunsResponse:
    statement = select(IntelligenceRun).where(IntelligenceRun.workspace_id == context.workspace.id)
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    runs = db.scalars(
        statement.order_by(IntelligenceRun.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return IntelligenceRunsResponse(
        items=[IntelligenceRunResponse(**serialize_intelligence_run(run)) for run in runs],
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get("/intelligence/runs/{intelligence_run_id}", response_model=IntelligenceRunResponse)
def get_intelligence_run(
    intelligence_run_id: str,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> IntelligenceRunResponse:
    run = db.get(IntelligenceRun, intelligence_run_id)
    if run is None or run.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intelligence run not found")
    return IntelligenceRunResponse(**serialize_intelligence_run(run))


@router.post("/intelligence/runs/{intelligence_run_id}/feedback", response_model=IntelligenceRunResponse)
def add_intelligence_feedback(
    intelligence_run_id: str,
    body: IntelligenceFeedbackRequest,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> IntelligenceRunResponse | JSONResponse:
    endpoint = f"/api/v1/intelligence/runs/{intelligence_run_id}/feedback"
    previous = find_idempotent_response(db, context.workspace.id, idempotency_key, endpoint)
    if previous is not None:
        return JSONResponse(status_code=previous.response_status, content=previous.response_json)
    run = db.get(IntelligenceRun, intelligence_run_id)
    if run is None or run.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intelligence run not found")
    if run.status != "completed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Feedback can be recorded only after the brief completes.")
    feedback = list(run.feedback_json or [])
    feedback.append(
        {
            "rating": body.rating,
            "comment": body.comment,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    run.feedback_json = feedback
    record_audit(
        db,
        workspace_id=context.workspace.id,
        action="intelligence.feedback_recorded",
        resource_type="intelligence_run",
        resource_id=run.id,
        request_id=request_id(request),
        metadata={"rating": body.rating},
    )
    db.commit()
    db.refresh(run)
    response = IntelligenceRunResponse(**serialize_intelligence_run(run))
    store_idempotent_response(
        db,
        workspace_id=context.workspace.id,
        key=idempotency_key,
        endpoint=endpoint,
        status=status.HTTP_200_OK,
        response=jsonable_encoder(response),
    )
    db.commit()
    return response


def _decision_detail(db: Session, record: ExecutiveDecisionRecord) -> dict:
    scenarios = db.scalars(
        select(SavedScenario)
        .where(SavedScenario.executive_decision_record_id == record.id)
        .order_by(SavedScenario.created_at.desc())
    ).all()
    reports = db.scalars(
        select(BoardReport)
        .where(BoardReport.executive_decision_record_id == record.id)
        .order_by(BoardReport.generated_at.desc())
    ).all()
    return serialize_decision_record(record, scenarios, reports)


def _workspace_decision(db: Session, workspace_id: str, decision_record_id: str) -> ExecutiveDecisionRecord:
    record = db.get(ExecutiveDecisionRecord, decision_record_id)
    if record is None or record.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Executive decision record not found")
    return record


@router.post("/executive/records", response_model=ExecutiveDecisionResponse, status_code=status.HTTP_201_CREATED)
def create_executive_decision_record(
    body: ExecutiveDecisionRequest,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ExecutiveDecisionResponse | JSONResponse:
    endpoint = "/api/v1/executive/records"
    previous = find_idempotent_response(db, context.workspace.id, idempotency_key, endpoint)
    if previous is not None:
        return JSONResponse(status_code=previous.response_status, content=previous.response_json)
    try:
        record = create_decision_record(db, context.workspace.id, body.intelligence_run_id, body.title)
    except ExecutiveDataError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.add(record)
    record_audit(
        db,
        workspace_id=context.workspace.id,
        action="executive.decision_record_created",
        resource_type="executive_decision_record",
        resource_id=record.id,
        request_id=request_id(request),
        metadata={"intelligence_run_id": record.intelligence_run_id, "forecast_run_id": record.forecast_run_id, "optimization_run_id": record.optimization_run_id},
    )
    db.commit()
    db.refresh(record)
    response = ExecutiveDecisionResponse(**_decision_detail(db, record))
    store_idempotent_response(db, workspace_id=context.workspace.id, key=idempotency_key, endpoint=endpoint, status=status.HTTP_201_CREATED, response=jsonable_encoder(response))
    db.commit()
    return response


@router.get("/executive/records", response_model=ExecutiveDecisionsResponse)
def list_executive_decision_records(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ExecutiveDecisionsResponse:
    statement = select(ExecutiveDecisionRecord).where(ExecutiveDecisionRecord.workspace_id == context.workspace.id)
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    records = db.scalars(statement.order_by(ExecutiveDecisionRecord.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return ExecutiveDecisionsResponse(items=[ExecutiveDecisionResponse(**_decision_detail(db, record)) for record in records], page=page, page_size=page_size, total=total)


@router.get("/executive/records/{decision_record_id}", response_model=ExecutiveDecisionResponse)
def get_executive_decision_record(
    decision_record_id: str,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ExecutiveDecisionResponse:
    return ExecutiveDecisionResponse(**_decision_detail(db, _workspace_decision(db, context.workspace.id, decision_record_id)))


@router.get("/executive/records/{decision_record_id}/replay")
def replay_executive_decision_record(
    decision_record_id: str,
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> dict:
    record = _workspace_decision(db, context.workspace.id, decision_record_id)
    return {
        "decision_record_id": record.id,
        "replay_version": "phase-8.0.0",
        "frozen_decision_bundle": record.decision_bundle_json,
        "health_score": record.health_score_json,
        "assumptions": record.assumptions_json,
        "model_performance": record.model_performance_json,
        "scope": "This replay reads the retained decision package and never substitutes current dashboard data or live provider data.",
    }


@router.post("/executive/records/{decision_record_id}/scenarios", response_model=ExecutiveDecisionResponse)
def save_executive_scenario(
    decision_record_id: str,
    body: ExecutiveScenarioRequest,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ExecutiveDecisionResponse | JSONResponse:
    endpoint = f"/api/v1/executive/records/{decision_record_id}/scenarios"
    previous = find_idempotent_response(db, context.workspace.id, idempotency_key, endpoint)
    if previous is not None:
        return JSONResponse(status_code=previous.response_status, content=previous.response_json)
    record = _workspace_decision(db, context.workspace.id, decision_record_id)
    optimization = db.get(OptimizationRun, record.optimization_run_id)
    if optimization is None or optimization.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Frozen optimization evidence is unavailable.")
    try:
        scenario = scenario_from_optimization(record, optimization, body.name, float(body.budget_change_pct))
    except ExecutiveDataError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.add(scenario)
    record_audit(db, workspace_id=context.workspace.id, action="executive.scenario_saved", resource_type="saved_scenario", resource_id=scenario.id, request_id=request_id(request), metadata={"decision_record_id": record.id, "budget_change_pct": float(body.budget_change_pct)})
    db.commit()
    response = ExecutiveDecisionResponse(**_decision_detail(db, record))
    store_idempotent_response(db, workspace_id=context.workspace.id, key=idempotency_key, endpoint=endpoint, status=status.HTTP_200_OK, response=jsonable_encoder(response))
    db.commit()
    return response


@router.post("/executive/records/{decision_record_id}/ask", response_model=ExecutiveQuestionResponse)
def ask_executive_decision_question(
    decision_record_id: str,
    body: ExecutiveQuestionRequest,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ExecutiveQuestionResponse | JSONResponse:
    endpoint = f"/api/v1/executive/records/{decision_record_id}/ask"
    previous = find_idempotent_response(db, context.workspace.id, idempotency_key, endpoint)
    if previous is not None:
        return JSONResponse(status_code=previous.response_status, content=previous.response_json)
    record = _workspace_decision(db, context.workspace.id, decision_record_id)
    answer = ask_decision_question(record, body.question)
    history = list(record.query_history_json or [])
    history.append({"question": body.question, **answer, "created_at": datetime.now(timezone.utc).isoformat()})
    record.query_history_json = history[-20:]
    record_audit(db, workspace_id=context.workspace.id, action="executive.question_answered", resource_type="executive_decision_record", resource_id=record.id, request_id=request_id(request), metadata={"citations": answer["citations"]})
    db.commit()
    response = ExecutiveQuestionResponse(**answer)
    store_idempotent_response(db, workspace_id=context.workspace.id, key=idempotency_key, endpoint=endpoint, status=status.HTTP_200_OK, response=jsonable_encoder(response))
    db.commit()
    return response


@router.post("/executive/records/{decision_record_id}/review", response_model=ExecutiveDecisionResponse)
def review_executive_decision_record(
    decision_record_id: str,
    body: ExecutiveReviewRequest,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ExecutiveDecisionResponse | JSONResponse:
    endpoint = f"/api/v1/executive/records/{decision_record_id}/review"
    previous = find_idempotent_response(db, context.workspace.id, idempotency_key, endpoint)
    if previous is not None:
        return JSONResponse(status_code=previous.response_status, content=previous.response_json)
    record = _workspace_decision(db, context.workspace.id, decision_record_id)
    record.review_status = "reviewed"
    record.review_note = body.note
    record.reviewed_at = datetime.now(timezone.utc)
    record_audit(db, workspace_id=context.workspace.id, action="executive.decision_record_reviewed", resource_type="executive_decision_record", resource_id=record.id, request_id=request_id(request), metadata={"note_length": len(body.note)})
    db.commit()
    response = ExecutiveDecisionResponse(**_decision_detail(db, record))
    store_idempotent_response(db, workspace_id=context.workspace.id, key=idempotency_key, endpoint=endpoint, status=status.HTTP_200_OK, response=jsonable_encoder(response))
    db.commit()
    return response


@router.post("/executive/records/{decision_record_id}/reports", response_model=ExecutiveDecisionResponse)
def generate_executive_board_report(
    decision_record_id: str,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> ExecutiveDecisionResponse | JSONResponse:
    endpoint = f"/api/v1/executive/records/{decision_record_id}/reports"
    previous = find_idempotent_response(db, context.workspace.id, idempotency_key, endpoint)
    if previous is not None:
        return JSONResponse(status_code=previous.response_status, content=previous.response_json)
    record = _workspace_decision(db, context.workspace.id, decision_record_id)
    try:
        report = create_board_report(record)
    except ExecutiveDataError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    db.add(report)
    record_audit(db, workspace_id=context.workspace.id, action="executive.board_report_generated", resource_type="board_report", resource_id=report.id, request_id=request_id(request), metadata={"decision_record_id": record.id, "content_hash": report.content_hash})
    db.commit()
    response = ExecutiveDecisionResponse(**_decision_detail(db, record))
    store_idempotent_response(db, workspace_id=context.workspace.id, key=idempotency_key, endpoint=endpoint, status=status.HTTP_200_OK, response=jsonable_encoder(response))
    db.commit()
    return response


@router.get("/executive/reports/{board_report_id}/download")
def download_executive_board_report(
    board_report_id: str,
    format: str = Query(default="pdf", pattern="^(pdf|pptx)$"),
    context: WorkspaceContext = Depends(require_workspace),
    db: Session = Depends(get_db),
) -> Response:
    report = db.get(BoardReport, board_report_id)
    if report is None or report.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Board report not found")
    payload = render_board_pdf(report) if format == "pdf" else render_board_pptx(report)
    content_type = "application/pdf" if format == "pdf" else "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    return Response(content=payload, media_type=content_type, headers={"Content-Disposition": f'attachment; filename="forecastos-board-{report.id}.{format}"'})


@router.get("/risks", response_model=RisksResponse)
def get_risks(context: WorkspaceContext = Depends(require_workspace)) -> RisksResponse:
    return RisksResponse(score=24, source="phase_2_baseline", items=[{"title": "Meta frequency climbing", "severity": "medium", "signal": "+12% above baseline"}, {"title": "Google CPC variance", "severity": "low", "signal": "+8% above baseline"}])


@router.get("/insights", response_model=InsightsResponse)
def get_insights(context: WorkspaceContext = Depends(require_workspace)) -> InsightsResponse:
    return InsightsResponse(source="phase_2_baseline", items=[{"category": "Growth", "title": "Scale Shopping campaigns", "evidence": "Baseline scenario favors higher-intent allocation."}, {"category": "Risk", "title": "Monitor Meta frequency", "evidence": "Baseline signal remains above the local threshold."}])


@router.get("/reports", response_model=ReportsResponse)
def get_reports(context: WorkspaceContext = Depends(require_workspace)) -> ReportsResponse:
    return ReportsResponse(reports=[{"id": "board-brief", "name": "Board Revenue Outlook", "status": "not_generated"}, {"id": "risk-watch", "name": "Risk Watchlist", "status": "not_generated"}])


@router.get("/enterprise/status")
def enterprise_status(context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    return {"workspace": {"id": context.workspace.id, "name": context.workspace.name}, "current_key": {"role": context.role, "name": context.api_key_name, "managed": context.api_key_id is not None}, "roles": list(ROLES), "notification_events": list(NOTIFICATION_EVENTS), "monitoring": monitoring_snapshot(db, context.workspace.id)}


@router.get("/enterprise/members")
def list_enterprise_members(context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    members = db.scalars(select(WorkspaceMember).where(WorkspaceMember.workspace_id == context.workspace.id).order_by(WorkspaceMember.created_at.asc())).all()
    return {"items": [serialize_member(member) for member in members]}


@router.post("/enterprise/members")
def upsert_enterprise_member(body: EnterpriseMemberRequest, request: Request, context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A valid member email is required.")
    member = db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == context.workspace.id, WorkspaceMember.email == email))
    action = "enterprise.member_updated" if member else "enterprise.member_added"
    if member is None:
        member = WorkspaceMember(id=str(uuid4()), workspace_id=context.workspace.id, email=email, display_name=body.display_name, role=body.role)
        db.add(member)
    else:
        member.display_name, member.role, member.status = body.display_name, body.role, "active"
    record_audit(db, workspace_id=context.workspace.id, action=action, resource_type="workspace_member", resource_id=member.id, request_id=request_id(request), metadata={"email": email, "role": body.role})
    db.commit()
    db.refresh(member)
    return serialize_member(member)


@router.get("/enterprise/api-keys")
def list_enterprise_api_keys(context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    keys = db.scalars(select(WorkspaceApiKey).where(WorkspaceApiKey.workspace_id == context.workspace.id).order_by(WorkspaceApiKey.created_at.desc())).all()
    return {"items": [serialize_api_key(key) for key in keys]}


@router.post("/enterprise/api-keys")
def create_enterprise_api_key(body: EnterpriseApiKeyRequest, request: Request, context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    if body.expires_at is not None and body.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="An API key expiry must be in the future.")
    try:
        key, raw_secret = issue_api_key(db, workspace_id=context.workspace.id, name=body.name, role=body.role, expires_at=body.expires_at)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    record_audit(db, workspace_id=context.workspace.id, action="enterprise.api_key_created", resource_type="workspace_api_key", resource_id=key.id, request_id=request_id(request), metadata={"name": key.name, "role": key.role, "prefix": key.key_prefix})
    db.commit()
    db.refresh(key)
    return {**serialize_api_key(key), "secret": raw_secret, "secret_notice": "Copy this secret now. ForecastOS stores only its hash and cannot display it again."}


@router.post("/enterprise/api-keys/{api_key_id}/revoke")
def revoke_enterprise_api_key(api_key_id: str, request: Request, context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    key = db.get(WorkspaceApiKey, api_key_id)
    if key is None or key.workspace_id != context.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    key.revoked_at = datetime.now(timezone.utc)
    record_audit(db, workspace_id=context.workspace.id, action="enterprise.api_key_revoked", resource_type="workspace_api_key", resource_id=key.id, request_id=request_id(request), metadata={"name": key.name, "prefix": key.key_prefix})
    db.commit()
    return serialize_api_key(key)


@router.get("/enterprise/audit")
def list_enterprise_audit(limit: int = Query(default=50, ge=1, le=200), context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    return {"items": audit_events(db, context.workspace.id, limit)}


@router.get("/enterprise/model-registry")
def list_model_registry(context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    completed_runs = db.scalars(select(ForecastRun).where(ForecastRun.workspace_id == context.workspace.id, ForecastRun.status == "completed")).all()
    for run in completed_runs:
        sync_model_registry(db, run)
    db.commit()
    entries = db.scalars(select(ModelRegistryEntry).where(ModelRegistryEntry.workspace_id == context.workspace.id).order_by(ModelRegistryEntry.registered_at.desc())).all()
    return {"items": [{"id": entry.id, "forecast_run_id": entry.forecast_run_id, "model_name": entry.model_name, "model_version": entry.model_version, "feature_set_version": entry.feature_set_version, "evaluation_metrics": entry.evaluation_metrics_json, "calibration": entry.calibration_json, "lifecycle_status": entry.lifecycle_status, "registered_at": entry.registered_at} for entry in entries]}


@router.post("/enterprise/scheduled-reports")
def create_scheduled_report(body: EnterpriseScheduleRequest, request: Request, context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    recipients = sorted({recipient.strip().lower() for recipient in body.recipients if "@" in recipient})
    if not recipients:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="At least one valid report recipient is required.")
    if body.decision_record_id:
        _workspace_decision(db, context.workspace.id, body.decision_record_id)
    schedule = ScheduledReport(id=str(uuid4()), workspace_id=context.workspace.id, executive_decision_record_id=body.decision_record_id, name=body.name.strip(), schedule=body.schedule.strip(), recipients_json=recipients)
    db.add(schedule)
    record_audit(db, workspace_id=context.workspace.id, action="enterprise.scheduled_report_created", resource_type="scheduled_report", resource_id=schedule.id, request_id=request_id(request), metadata={"schedule": schedule.schedule, "recipient_count": len(recipients), "delivery_status": schedule.delivery_status})
    db.commit()
    db.refresh(schedule)
    return {**serialize_schedule(schedule), "delivery_note": "The schedule is stored and auditable. Delivery remains disabled until a production notification provider is configured."}


@router.get("/enterprise/scheduled-reports")
def list_scheduled_reports(context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    schedules = db.scalars(select(ScheduledReport).where(ScheduledReport.workspace_id == context.workspace.id).order_by(ScheduledReport.created_at.desc())).all()
    return {"items": [serialize_schedule(schedule) for schedule in schedules]}


@router.post("/enterprise/notifications")
def create_notification_subscription(body: EnterpriseNotificationRequest, request: Request, context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="A valid notification email is required.")
    subscription = db.scalar(select(NotificationSubscription).where(NotificationSubscription.workspace_id == context.workspace.id, NotificationSubscription.email == email, NotificationSubscription.event_type == body.event_type))
    if subscription is None:
        subscription = NotificationSubscription(id=str(uuid4()), workspace_id=context.workspace.id, email=email, event_type=body.event_type)
        db.add(subscription)
    else:
        subscription.enabled = True
    record_audit(db, workspace_id=context.workspace.id, action="enterprise.notification_subscribed", resource_type="notification_subscription", resource_id=subscription.id, request_id=request_id(request), metadata={"email": email, "event_type": body.event_type})
    db.commit()
    db.refresh(subscription)
    return {**serialize_subscription(subscription), "delivery_note": "Subscription is retained; external email dispatch requires production provider configuration."}


@router.get("/enterprise/notifications")
def list_notification_subscriptions(context: WorkspaceContext = Depends(require_workspace), db: Session = Depends(get_db)) -> dict:
    subscriptions = db.scalars(select(NotificationSubscription).where(NotificationSubscription.workspace_id == context.workspace.id).order_by(NotificationSubscription.created_at.desc())).all()
    return {"items": [serialize_subscription(subscription) for subscription in subscriptions]}
