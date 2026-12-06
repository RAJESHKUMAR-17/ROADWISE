"""
MySQL 8.0 database configuration and SQLAlchemy session management.
Reads DATABASE_URL from environment variables or `.env` without hardcoding
database credentials.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Generator

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def resolve_database_url() -> str:
    """Resolve and validate the MySQL SQLAlchemy connection URL from environment."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        user = os.getenv("MYSQL_USER", "").strip()
        password = os.getenv("MYSQL_PASSWORD", "")
        host = os.getenv("MYSQL_HOST", "localhost").strip()
        port = os.getenv("MYSQL_PORT", "3306").strip()
        db_name = os.getenv("MYSQL_DB", "urban_risk_analytics").strip()
        if user and password:
            url = f"mysql+pymysql://{user}:{password}@{host}:{port}/{db_name}"

    if not url:
        raise RuntimeError(
            "MySQL DATABASE_URL is not configured. Copy .env.example to .env and set "
            "DATABASE_URL=mysql+pymysql://root:YOUR_PASSWORD@localhost:3306/urban_risk_analytics"
        )
    if not url.startswith("mysql"):
        raise RuntimeError(
            f"Unsupported database dialect in DATABASE_URL ({url.split(':', 1)[0]}). "
            "This application requires MySQL (mysql+pymysql://...)."
        )
    if "YOUR_PASSWORD" in url:
        raise RuntimeError(
            "Replace YOUR_PASSWORD in .env DATABASE_URL with your MySQL password."
        )
    return url


DATABASE_URL = resolve_database_url()


def _build_connect_args() -> dict[str, object]:
    """Build PyMySQL connect_args supporting remote MySQL timeouts and optional TLS/SSL."""
    args: dict[str, object] = {"connect_timeout": 10}
    ssl_ca = os.getenv("MYSQL_SSL_CA", "").strip()
    ssl_enabled = os.getenv("MYSQL_SSL", "").strip().lower() in {"1", "true", "yes", "required"}
    if ssl_ca:
        args["ssl"] = {"ca": ssl_ca}
    elif ssl_enabled:
        args["ssl"] = {}
    return args


engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=300,
    pool_size=2,
    max_overflow=3,
    connect_args=_build_connect_args(),
    echo=False,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Base SQLAlchemy declarative class."""


def get_db() -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy session per FastAPI request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_connection() -> bool:
    """Verify live MySQL 8.0 database connectivity."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def get_database_version() -> str | None:
    """Return active MySQL server version string if connected."""
    try:
        with engine.connect() as conn:
            ver = conn.execute(text("SELECT VERSION()")).scalar()
            return f"MySQL {ver}" if ver else "MySQL"
    except Exception:
        return None
