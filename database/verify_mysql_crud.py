"""
MySQL 8.0 / TiDB Cloud Schema Initialization & CRUD Verification for `urban_risk_analytics`.
Creates `urban_risk_analytics` if permissions allow, ensures all 6 tables exist, seeds ML
metrics & cluster profiles, and verifies CRUD operations non-destructively.

Usage:
    python database/verify_mysql_crud.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pymysql
from dotenv import load_dotenv
from sqlalchemy.engine import make_url

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

from backend.database import (  # noqa: E402
    Base,
    SessionLocal,
    engine,
    get_pymysql_connect_args,
    require_database_configured,
    resolve_database_url,
)
from backend.models_db import (  # noqa: E402
    ActivityLog,
    ClusterProfile,
    ModelMetric,
    PredictionHistory,
    RevokedToken,
    User,
)
from backend.state import initialize_application_state  # noqa: E402


def ensure_mysql_database_exists(db_url: object) -> str:
    url = make_url(db_url)
    db_name = url.database
    if not db_name:
        raise RuntimeError("DATABASE_URL must specify a database name (e.g. urban_risk_analytics).")
    conn_kwargs = get_pymysql_connect_args()
    conn = pymysql.connect(
        host=url.host or "localhost",
        port=int(url.port or 3306),
        user=url.username or "root",
        password=url.password or "",
        charset="utf8mb4",
        **conn_kwargs,
    )
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        conn.commit()
    finally:
        conn.close()
    return db_name


def initialize_and_verify_mysql() -> None:
    require_database_configured()
    assert engine is not None and SessionLocal is not None

    db_url = resolve_database_url()
    assert db_url is not None
    try:
        db_name = ensure_mysql_database_exists(db_url)
        print(f"Verified database `{db_name}` exists.")
    except Exception as exc:
        print(
            f"Note: Could not execute CREATE DATABASE automatically ({exc}). "
            "If using a restricted TiDB Cloud user, ensure database `urban_risk_analytics` exists."
        )

    Base.metadata.create_all(bind=engine)
    initialize_application_state()

    db = SessionLocal()
    try:
        print(
            "Database table counts -> "
            f"users={db.query(User).count()}, "
            f"revoked_tokens={db.query(RevokedToken).count()}, "
            f"activity_logs={db.query(ActivityLog).count()}, "
            f"model_metrics={db.query(ModelMetric).count()}, "
            f"cluster_profiles={db.query(ClusterProfile).count()}, "
            f"prediction_history={db.query(PredictionHistory).count()}"
        )

        # Verify CRUD (INSERT, SELECT, UPDATE, DELETE) cleanly on PredictionHistory
        probe = PredictionHistory(
            place_query="Los Angeles, CA",
            resolved_address="Los Angeles, Los Angeles County, CA, USA",
            travel_datetime="2025-10-15 17:30",
            timezone="US/Pacific",
            state="CA",
            county="Los Angeles",
            city="Los Angeles",
            start_lat=34.0522,
            start_lng=-118.2437,
            start_hour=17,
            start_dayofweek=2,
            start_month=10,
            predicted_severity=2,
            predicted_high_severity=0,
            prediction_label="Severity 2 — Moderate Roadway Disruption",
            high_severity_probability=0.22,
            confidence_score=0.61,
            calibration_verified=False,
            class_probabilities_json=json.dumps({"1": 0.04, "2": 0.74, "3": 0.21, "4": 0.01}),
            risk_category="LOW RISK",
            model_name="CRUD Probe",
            model_version="v2.1",
            historical_context_json="{}",
            explanation_json="[]",
            stakeholder_guidance_json="{}",
        )
        db.add(probe)
        db.commit()
        db.refresh(probe)
        probe_id = probe.id

        fetched = db.query(PredictionHistory).filter(PredictionHistory.id == probe_id).first()
        assert fetched is not None and fetched.city == "Los Angeles"
        fetched.risk_category = "MEDIUM RISK"
        db.commit()

        updated = db.query(PredictionHistory).filter(PredictionHistory.id == probe_id).first()
        assert updated is not None and updated.risk_category == "MEDIUM RISK"

        db.delete(updated)
        db.commit()
        assert db.query(PredictionHistory).filter(PredictionHistory.id == probe_id).first() is None
        print("Verified MySQL/TiDB CRUD operations (INSERT, SELECT, UPDATE, DELETE) cleanly.")
    finally:
        db.close()


if __name__ == "__main__":
    initialize_and_verify_mysql()
