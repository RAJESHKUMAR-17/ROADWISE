"""
MySQL 8.0 database configuration and SQLAlchemy session management.
Reads DATABASE_URL from environment variables or `.env` without hardcoding
database credentials, and degrades cleanly when MySQL is not configured yet.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Generator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dotenv import load_dotenv
from fastapi import HTTPException, status
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DATABASE_CONFIG_ERROR: str | None = None
_URL_REQUESTED_SSL: bool = False


def resolve_database_url() -> str | None:
    """Resolve and validate the MySQL SQLAlchemy connection URL from environment."""
    global DATABASE_CONFIG_ERROR, _URL_REQUESTED_SSL
    DATABASE_CONFIG_ERROR = None
    _URL_REQUESTED_SSL = False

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
        DATABASE_CONFIG_ERROR = (
            "MySQL DATABASE_URL is not configured. Set DATABASE_URL "
            "(mysql+pymysql://USER:PASSWORD@HOST:3306/urban_risk_analytics) in environment variables."
        )
        return None
    if url.startswith("mysql://"):
        url = "mysql+pymysql://" + url[len("mysql://") :]
    if not url.startswith("mysql"):
        DATABASE_CONFIG_ERROR = (
            f"Unsupported database dialect in DATABASE_URL ({url.split(':', 1)[0]}). "
            "This application requires MySQL (mysql+pymysql://...)."
        )
        return None
    if "YOUR_PASSWORD" in url:
        DATABASE_CONFIG_ERROR = (
            "Replace YOUR_PASSWORD in DATABASE_URL with your MySQL password."
        )
        return None

    # Normalize cloud provider SSL query params (e.g. ?ssl-mode=REQUIRED or ?ssl=true)
    # so PyMySQL receives TLS settings via connect_args rather than invalid URL kwargs.
    parsed = urlsplit(url)
    if parsed.query:
        kept_params: list[tuple[str, str]] = []
        for k, v in parse_qsl(parsed.query, keep_blank_values=True):
            kl = k.lower()
            if kl in {"ssl", "ssl-mode", "sslmode"}:
                if v.lower() not in {"0", "false", "disabled", "disable", "off"}:
                    _URL_REQUESTED_SSL = True
            else:
                kept_params.append((k, v))
        url = urlunsplit(
            (parsed.scheme, parsed.netloc, parsed.path, urlencode(kept_params), parsed.fragment)
        )

    return url


def _build_connect_args() -> dict[str, object]:
    """Build PyMySQL connect_args supporting remote MySQL timeouts and optional TLS/SSL."""
    args: dict[str, object] = {"connect_timeout": 10}
    ssl_ca = os.getenv("MYSQL_SSL_CA", "").strip()
    ssl_enabled = _URL_REQUESTED_SSL or (
        os.getenv("MYSQL_SSL", "").strip().lower() in {"1", "true", "yes", "required"}
    )
    if ssl_ca:
        args["ssl"] = {"ca": ssl_ca}
    elif ssl_enabled:
        args["ssl"] = {}
    return args


DATABASE_URL = resolve_database_url()

engine = (
    create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=2,
        max_overflow=3,
        connect_args=_build_connect_args(),
        echo=False,
    )
    if DATABASE_URL
    else None
)
SessionLocal = (
    sessionmaker(autocommit=False, autoflush=False, bind=engine)
    if engine is not None
    else None
)


class Base(DeclarativeBase):
    """Base SQLAlchemy declarative class."""


def is_database_configured() -> bool:
    """Return True when MySQL engine and sessionmaker are initialized."""
    return engine is not None and SessionLocal is not None


def get_db() -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy session per FastAPI request (503 if DB unconfigured)."""
    if SessionLocal is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=DATABASE_CONFIG_ERROR or "MySQL database is not configured.",
        )
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_optional_db() -> Generator[Session | None, None, None]:
    """Yield a SQLAlchemy session if MySQL is configured, or None for stateless guest operations."""
    if SessionLocal is None:
        yield None
        return
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_connection() -> bool:
    """Verify live MySQL 8.0 database connectivity."""
    if engine is None:
        return False
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def get_database_version() -> str | None:
    """Return active MySQL server version string if connected."""
    if engine is None:
        return None
    try:
        with engine.connect() as conn:
            ver = conn.execute(text("SELECT VERSION()")).scalar()
            return f"MySQL {ver}" if ver else "MySQL"
    except Exception:
        return None
