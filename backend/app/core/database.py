from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()
engine_options: dict = {"pool_pre_ping": True}
if settings.database_url.startswith("sqlite"):
    engine_options["connect_args"] = {"check_same_thread": False}
engine = create_engine(settings.database_url, **engine_options)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def initialize_database() -> None:
    from app.models.tables import Organization, Workspace

    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        organization = db.get(Organization, "00000000-0000-0000-0000-000000000001")
        if organization is None:
            organization = Organization(
                id="00000000-0000-0000-0000-000000000001", name="Northstar Commerce"
            )
            db.add(organization)
        workspace = db.get(Workspace, "00000000-0000-0000-0000-000000000002")
        if workspace is None:
            db.add(
                Workspace(
                    id="00000000-0000-0000-0000-000000000002",
                    organization_id=organization.id,
                    name="Northstar Growth",
                )
            )
        db.commit()
