from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.tables import Job
from app.services.audit import record_audit


def create_job(db: Session, *, workspace_id: str, kind: str, payload: dict, request_id: str | None) -> Job:
    job = Job(id=str(uuid4()), workspace_id=workspace_id, kind=kind, input_json=payload)
    db.add(job)
    record_audit(
        db,
        workspace_id=workspace_id,
        action="job.created",
        resource_type="job",
        resource_id=job.id,
        request_id=request_id,
        metadata={"kind": kind},
    )
    db.commit()
    db.refresh(job)
    return job


def dispatch_job(job_id: str) -> None:
    if get_settings().task_mode == "inline":
        from app.jobs.tasks import process_job

        process_job(job_id)
        return
    from app.jobs.tasks import process_job

    process_job.delay(job_id)


def serialize_job(job: Job) -> dict:
    return {
        "id": job.id,
        "kind": job.kind,
        "status": job.status,
        "progress": job.progress,
        "result": job.result_json,
        "error": job.error,
        "created_at": job.created_at,
    }
