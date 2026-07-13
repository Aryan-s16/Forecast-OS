import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import SessionLocal, initialize_database
from app.core.rate_limit import rate_limiter
from app.schemas.api import HealthResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("forecastos.api")
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.validate_production_security()
    initialize_database()
    logger.info("forecastos_api_started environment=%s", settings.environment)
    yield


app = FastAPI(
    title="ForecastOS API",
    version="0.10.0",
    description="Governed ForecastOS decision intelligence with workspace RBAC, revocable API keys, auditability, model monitoring, and operational controls.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Idempotency-Key", "X-API-Key", "X-Workspace-ID", "X-Request-ID"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    if request.url.path not in {"/healthz", "/readyz", "/docs", "/openapi.json"}:
        rate_limiter.check(request)
    request.state.request_id = request.headers.get("X-Request-ID", str(uuid4()))
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("request_failed request_id=%s path=%s", request.state.request_id, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": request.state.request_id})
    response.headers["X-Request-ID"] = request.state.request_id
    return response


@app.get("/healthz", response_model=HealthResponse, tags=["health"])
def healthz() -> HealthResponse:
    return HealthResponse(status="ok")


@app.get("/readyz", response_model=HealthResponse, tags=["health"])
def readyz() -> HealthResponse:
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return HealthResponse(status="ok")


app.include_router(api_router)
