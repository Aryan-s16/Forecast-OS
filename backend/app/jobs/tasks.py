from app.core.database import SessionLocal
from app.data.ingestion import process_csv_import
from app.enterprise.service import sync_model_registry
from app.forecast.service import train_forecast_run
from app.agents.service import run_intelligence
from app.optimization.service import optimize_run
from fastapi.encoders import jsonable_encoder
from app.jobs.celery_app import celery_app
from app.models.tables import DataImport, ForecastRun, IntelligenceRun, Job, OptimizationRun
from app.services.audit import record_audit


@celery_app.task(name="forecastos.process_job")
def process_job(job_id: str) -> None:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        if job is None or job.status == "completed":
            return
        try:
            job.status = "running"
            job.progress = 15
            db.commit()
            if job.kind == "ingestion":
                import_id = str(job.input_json.get("import_id", ""))
                if not import_id:
                    raise ValueError("Ingestion job is missing its import id")
                result = process_csv_import(db, import_id)
            elif job.kind == "forecast_training":
                forecast_run_id = str(job.input_json.get("forecast_run_id", ""))
                if not forecast_run_id:
                    raise ValueError("Forecast training job is missing its run id")
                job.progress = 45
                db.commit()
                result = train_forecast_run(db, forecast_run_id)
                forecast_run = db.get(ForecastRun, forecast_run_id)
                if forecast_run is not None:
                    sync_model_registry(db, forecast_run)
            elif job.kind == "optimization":
                optimization_run_id = str(job.input_json.get("optimization_run_id", ""))
                if not optimization_run_id:
                    raise ValueError("Optimization job is missing its run id")
                job.progress = 45
                db.commit()
                result = optimize_run(db, optimization_run_id)
            elif job.kind == "intelligence":
                intelligence_run_id = str(job.input_json.get("intelligence_run_id", ""))
                if not intelligence_run_id:
                    raise ValueError("Intelligence job is missing its run id")
                job.progress = 45
                db.commit()
                result = run_intelligence(db, intelligence_run_id)
            else:
                result = {"message": f"{job.kind} job completed"}
            # Job results and audit metadata are persisted as JSON. Forecast
            # runs include timestamps, so normalise them before either write.
            result = jsonable_encoder(result)
            job.status = "completed"
            job.progress = 100
            job.result_json = result
            record_audit(
                db,
                workspace_id=job.workspace_id,
                action="job.completed",
                resource_type="job",
                resource_id=job.id,
                request_id=None,
                metadata={"kind": job.kind, "result": result},
            )
            db.commit()
        except Exception as exc:
            job.status = "failed"
            job.progress = 100
            job.error = str(exc)[:1000]
            import_id = str(job.input_json.get("import_id", ""))
            data_import = db.get(DataImport, import_id) if import_id else None
            if data_import is not None:
                data_import.status = "failed"
            forecast_run_id = str(job.input_json.get("forecast_run_id", ""))
            forecast_run = db.get(ForecastRun, forecast_run_id) if forecast_run_id else None
            if forecast_run is not None:
                forecast_run.status = "failed"
                forecast_run.error = job.error
            optimization_run_id = str(job.input_json.get("optimization_run_id", ""))
            optimization_run = db.get(OptimizationRun, optimization_run_id) if optimization_run_id else None
            if optimization_run is not None:
                optimization_run.status = "failed"
                optimization_run.error = job.error
            intelligence_run_id = str(job.input_json.get("intelligence_run_id", ""))
            intelligence_run = db.get(IntelligenceRun, intelligence_run_id) if intelligence_run_id else None
            if intelligence_run is not None:
                intelligence_run.status = "failed"
                intelligence_run.error = job.error
            record_audit(
                db,
                workspace_id=job.workspace_id,
                action="job.failed",
                resource_type="job",
                resource_id=job.id,
                request_id=None,
                metadata={"kind": job.kind, "error": job.error},
            )
            db.commit()
