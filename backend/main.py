"""
FastAPI Backend Entrypoint: ROADWISE — Integrated Urban Risk Analytics System
(US Accidents Dataset + Role-Based Access Control for Traffic Police & Emergency Services).
"""

from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

for _blas_var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_blas_var, "1")

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

from backend.database import (  # noqa: E402
    check_database_connection,
    get_database_version,
    is_database_configured,
)
from backend.routes import analytics, auth, dashboards, prediction, reports  # noqa: E402
from backend.schemas import HealthResponse  # noqa: E402
from backend.state import initialize_application_state, state  # noqa: E402


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_application_state()
    yield


app = FastAPI(
    title="ROADWISE — Integrated Urban Risk Analytics System",
    description=(
        "Full-stack RBAC Machine Learning API for 2-input (US Place + Date/Time) accident severity "
        "prediction (1-4), K-Means risk profiling, spatial hotspot analytics, downloadable PDF reports, "
        "and Traffic Police / Emergency Services dashboards."
    ),
    version="2.2.0",
    lifespan=lifespan,
)


@app.exception_handler(OperationalError)
def handle_mysql_operational_error(_request: Request, _exc: OperationalError) -> JSONResponse:
    """Return HTTP 503 cleanly whenever remote MySQL is unreachable during a request."""
    return JSONResponse(
        status_code=503,
        content={
            "detail": "MySQL database is currently unreachable. Verify DATABASE_URL and database availability."
        },
    )

cors_origins_env = os.getenv("CORS_ORIGINS", "*")
allow_origins = (
    ["*"]
    if cors_origins_env.strip() == "*"
    else [o.strip() for o in cors_origins_env.split(",") if o.strip()]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(dashboards.router)
app.include_router(prediction.router)
app.include_router(reports.router)
app.include_router(analytics.router)

FRONTEND_DIR = PROJECT_ROOT / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/app", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")


@app.get("/")
def root() -> dict[str, Any]:
    """API root status summary."""
    return {
        "application": "ROADWISE — Integrated Urban Risk Analytics System",
        "dataset": "US Accidents (sobhanmoosavi/us-accidents)",
        "status": "online",
        "rbac_enabled": True,
        "best_model": state.best_model_metadata.get("best_model_name"),
        "model_version": state.best_model_metadata.get("model_version"),
        "calibration_verified": state.calibration_verified,
        "public_endpoints": [
            "/api/health",
            "/api/public-summary",
            "/api/auth/register",
            "/api/auth/login",
            "/api/auth/logout",
            "/api/geocode",
            "/api/predict",
            "/api/stakeholder-guidance",
        ],
        "protected_endpoints": [
            "/api/auth/me",
            "/api/public/dashboard",
            "/api/police/dashboard",
            "/api/ems/dashboard",
            "/api/admin/dashboard",
            "/api/admin/activity-logs",
            "/api/admin/users",
            "/api/predictions/{prediction_id}",
            "/api/predictions/{prediction_id}/report.pdf",
            "/api/reports",
            "/api/model-comparison",
            "/api/clusters",
            "/api/hotspots",
            "/api/analytics",
            "/api/history",
        ],
        "docs_url": "/docs",
        "register_url": "/app/register.html",
        "login_url": "/app/login.html",
        "frontend_url": "/app/index.html",
    }


@app.get("/login")
def redirect_to_login() -> RedirectResponse:
    return RedirectResponse(url="/app/login.html")


@app.get("/api/public-summary")
def public_landing_summary() -> dict[str, Any]:
    """Non-sensitive high-level overview stats for the public ROADWISE landing page."""
    ov = state.analytics_summary.get("overview", {})
    return {
        "full_valid_rows": ov.get("full_valid_rows", 0),
        "unique_states": ov.get("unique_states", 49),
        "modeling_sample_rows": ov.get("modeling_sample_rows", 0),
        "full_high_severity_pct": ov.get("full_high_severity_pct", 0.0),
        "best_model_name": state.best_model_metadata.get("best_model_name"),
        "n_clusters": state.cluster_summary.get("n_clusters"),
        "total_hotspots": ov.get("total_hotspots", 0),
    }


@app.get("/api/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Return backend, MySQL database, best model, calibration, and clustering status."""
    db_configured = is_database_configured()
    db_ok = check_database_connection()
    db_ver = get_database_version() if db_ok else ("MySQL (not configured)" if not db_configured else "MySQL (unreachable)")
    best_ok = state.best_model_loaded
    cluster_ok = state.clustering_model_loaded

    overall = "healthy" if (db_ok and best_ok and cluster_ok) else "degraded"
    return HealthResponse(
        status=overall,
        database_connected=db_ok,
        database_backend=db_ver or "MySQL",
        best_model_loaded=best_ok,
        best_model_name=state.best_model_metadata.get("best_model_name"),
        best_model_version=state.best_model_metadata.get("model_version"),
        calibration_verified=state.calibration_verified,
        clustering_model_loaded=cluster_ok,
        n_clusters=state.cluster_summary.get("n_clusters"),
        dataset_rows_loaded=state.dataset_rows_loaded,
        full_dataset_rows=state.full_dataset_rows,
        details={
            "dataset": "US Accidents (sobhanmoosavi/us-accidents)",
            "rbac_enabled": True,
            "best_model_file": "models/best_model.pkl",
            "calibrated_model_file": "models/calibrated_model.pkl",
            "clustering_model_file": "models/clustering_model.pkl",
            "startup_errors": state.errors,
        },
    )
