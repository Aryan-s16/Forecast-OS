from dataclasses import dataclass
from datetime import datetime, timezone
from hmac import compare_digest

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.enterprise.service import hash_api_key
from app.models.tables import Workspace, WorkspaceApiKey


@dataclass(frozen=True)
class WorkspaceContext:
    workspace: Workspace
    role: str
    api_key_id: str | None = None
    api_key_name: str = "local-development-key"


WRITE_ROLES = {"editor", "reviewer", "admin"}
REVIEW_ROLES = {"reviewer", "admin"}


def _required_roles(path: str, method: str) -> set[str] | None:
    if method in {"GET", "HEAD", "OPTIONS"}:
        return None
    if any(token in path for token in ("/approve", "/review", "/reports", "/enterprise/")):
        return REVIEW_ROLES
    return WRITE_ROLES


def require_workspace(
    request: Request,
    x_api_key: str = Header(..., alias="X-API-Key"),
    x_workspace_id: str = Header(..., alias="X-Workspace-ID"),
    db: Session = Depends(get_db),
) -> WorkspaceContext:
    settings = get_settings()
    workspace = db.get(Workspace, x_workspace_id)
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    role = ""
    key_id = None
    key_name = ""
    if settings.environment != "production" and compare_digest(x_api_key, settings.api_key):
        role, key_name = "admin", "local-development-key"
    else:
        key = db.scalar(select(WorkspaceApiKey).where(WorkspaceApiKey.workspace_id == workspace.id, WorkspaceApiKey.key_hash == hash_api_key(x_api_key)))
        if key is None or key.revoked_at is not None or (key.expires_at is not None and key.expires_at <= datetime.now(timezone.utc)):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid, expired, or revoked API key")
        role, key_id, key_name = key.role, key.id, key.name
        key.last_used_at = datetime.now(timezone.utc)
    required = _required_roles(request.url.path, request.method)
    if required is not None and role not in required:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This API key role cannot perform the requested action")
    return WorkspaceContext(workspace=workspace, role=role, api_key_id=key_id, api_key_name=key_name)
