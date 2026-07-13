from uuid import uuid4

from sqlalchemy.orm import Session

from app.models.tables import AuditLog


def record_audit(
    db: Session,
    *,
    workspace_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    request_id: str | None,
    metadata: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            id=str(uuid4()),
            workspace_id=workspace_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            request_id=request_id,
            metadata_json=metadata or {},
        )
    )
