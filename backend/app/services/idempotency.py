from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tables import IdempotencyRecord


def find_idempotent_response(db: Session, workspace_id: str, key: str, endpoint: str) -> IdempotencyRecord | None:
    return db.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.workspace_id == workspace_id,
            IdempotencyRecord.key == key,
            IdempotencyRecord.endpoint == endpoint,
        )
    )


def store_idempotent_response(
    db: Session, *, workspace_id: str, key: str, endpoint: str, status: int, response: dict
) -> None:
    db.add(
        IdempotencyRecord(
            id=str(uuid4()),
            workspace_id=workspace_id,
            key=key,
            endpoint=endpoint,
            response_status=status,
            response_json=response,
        )
    )
