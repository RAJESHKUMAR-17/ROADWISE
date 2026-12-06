"""
MySQL 8.0 / TiDB Cloud database configuration and SQLAlchemy session management.
Reads DATABASE_URL (or TIDB_* / MYSQL_* variables) from environment variables or `.env`
without hardcoding credentials, configures TLS/SSL cleanly, and degrades safely when
database configuration is not present yet.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Generator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import certifi
from dotenv import load_dotenv
from fastapi import HTTPException, status
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DATABASE_CONFIG_ERROR: str | None = None
_URL_REQUESTED_SSL: bool = False
_URL_SSL_CA: str | None = None
_TARGET_HOST: str = ""


def _resolve_ca_bundle(explicit_ca: str | None = None) -> str:
    """Resolve the best available TLS CA bundle path across Windows and Linux/Render."""
    if explicit_ca and Path(explicit_ca).exists():
        return explicit_ca
    for candidate in (
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/cert.pem",
    ):
        if Path(candidate).exists():
            return candidate
    return certifi.where()


def resolve_database_url() -> str | URL | None:
    """Resolve and validate the MySQL/TiDB SQLAlchemy connection URL from environment."""
    global DATABASE_CONFIG_ERROR, _URL_REQUESTED_SSL, _URL_SSL_CA, _TARGET_HOST
    DATABASE_CONFIG_ERROR = None
    _URL_REQUESTED_SSL = False
    _URL_SSL_CA = None
    _TARGET_HOST = ""

    raw_url = os.getenv("DATABASE_URL", "").strip()
    if raw_url:
        url = raw_url
        if url.startswith("mysql://"):
            url = "mysql+pymysql://" + url[len("mysql://") :]
        if not url.startswith("mysql"):
            DATABASE_CONFIG_ERROR = (
                f"Unsupported database dialect in DATABASE_URL ({url.split(':', 1)[0]}). "
                "This application requires MySQL / TiDB (mysql+pymysql://...)."
            )
            return None
        if "YOUR_PASSWORD" in url:
            DATABASE_CONFIG_ERROR = (
                "Replace YOUR_PASSWORD in DATABASE_URL with your MySQL/TiDB password."
            )
            return None

        parsed = urlsplit(url)
        if not parsed.hostname:
            DATABASE_CONFIG_ERROR = (
                "Invalid DATABASE_URL hostname. If your password contains special characters (@, #, :, /), "
                "URL-encode them (e.g. @ -> %40) or use TIDB_HOST/TIDB_USER/TIDB_PASSWORD/TIDB_DB."
            )
            return None
        _TARGET_HOST = parsed.hostname.lower()
        if parsed.query:
            kept_params: list[tuple[str, str]] = []
            for k, v in parse_qsl(parsed.query, keep_blank_values=True):
                kl = k.lower()
                if kl in {"ssl", "ssl-mode", "sslmode"}:
                    if v.lower() not in {"0", "false", "disabled", "disable", "off"}:
                        _URL_REQUESTED_SSL = True
                elif kl in {"ssl_ca", "ssl-ca"}:
                    if v.strip():
                        _URL_REQUESTED_SSL = True
                        _URL_SSL_CA = v.strip()
                else:
                    kept_params.append((k, v))
            url = urlunsplit(
                (parsed.scheme, parsed.netloc, parsed.path, urlencode(kept_params), parsed.fragment)
            )
        return url

    # Component-based fallback supporting TIDB_* or MYSQL_* environment variables
    host = (os.getenv("TIDB_HOST") or os.getenv("MYSQL_HOST") or "").strip()
    user = (os.getenv("TIDB_USER") or os.getenv("MYSQL_USER") or "").strip()
    password = os.getenv("TIDB_PASSWORD") if os.getenv("TIDB_PASSWORD") is not None else os.getenv("MYSQL_PASSWORD", "")
    port_str = (os.getenv("TIDB_PORT") or os.getenv("MYSQL_PORT") or ("4000" if os.getenv("TIDB_HOST") else "3306")).strip()
    db_name = (os.getenv("TIDB_DB") or os.getenv("MYSQL_DB") or "urban_risk_analytics").strip()

    if user and password and host:
        _TARGET_HOST = host.lower()
        try:
            port = int(port_str)
        except ValueError:
            port = 4000 if "tidbcloud.com" in _TARGET_HOST else 3306
        if "tidbcloud.com" in _TARGET_HOST or os.getenv("TIDB_HOST"):
            _URL_REQUESTED_SSL = True
        return URL.create(
            drivername="mysql+pymysql",
            username=user,
            password=password,
            host=host,
            port=port,
            database=db_name,
        )

    DATABASE_CONFIG_ERROR = (
        "MySQL/TiDB DATABASE_URL is not configured. Set DATABASE_URL "
        "(mysql+pymysql://USER:PASSWORD@HOST:4000/urban_risk_analytics) in environment variables."
    )
    return None


def get_pymysql_connect_args() -> dict[str, Any]:
    """Build PyMySQL connect_args supporting timeouts and verified TLS/SSL for TiDB Cloud."""
    args: dict[str, Any] = {"connect_timeout": 10}
    ssl_ca_env = os.getenv("MYSQL_SSL_CA", "").strip() or os.getenv("TIDB_SSL_CA", "").strip() or _URL_SSL_CA
    ssl_flag = os.getenv("MYSQL_SSL", "").strip().lower()
    is_tidb = "tidbcloud.com" in _TARGET_HOST
    ssl_enabled = (
        _URL_REQUESTED_SSL
        or is_tidb
        or bool(ssl_ca_env)
        or ssl_flag in {"1", "true", "yes", "required"}
    )
    if ssl_flag in {"0", "false", "disabled", "off"} and not is_tidb:
        ssl_enabled = False

    if ssl_enabled:
        ca_path = _resolve_ca_bundle(ssl_ca_env)
        args["ssl_ca"] = ca_path
        args["ssl_verify_cert"] = True
        args["ssl_verify_identity"] = True
    return args


DATABASE_URL = resolve_database_url()

engine = (
    create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=2,
        max_overflow=3,
        connect_args=get_pymysql_connect_args(),
        echo=False,
    )
    if DATABASE_URL is not None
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
    """Return True when MySQL/TiDB engine and sessionmaker are initialized."""
    return engine is not None and SessionLocal is not None


def require_database_configured() -> None:
    """Raise a clear RuntimeError for CLI scripts if DATABASE_URL is not configured."""
    if not is_database_configured():
        raise RuntimeError(
            DATABASE_CONFIG_ERROR
            or "MySQL/TiDB DATABASE_URL is not configured."
        )


def get_db() -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy session per FastAPI request (503 if DB unconfigured)."""
    if SessionLocal is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=DATABASE_CONFIG_ERROR or "MySQL/TiDB database is not configured.",
        )
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_optional_db() -> Generator[Session | None, None, None]:
    """Yield a SQLAlchemy session if MySQL/TiDB is configured, or None for stateless guest operations."""
    if SessionLocal is None:
        yield None
        return
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_connection() -> bool:
    """Verify live MySQL/TiDB database connectivity."""
    if engine is None:
        return False
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def get_database_version() -> str | None:
    """Return active MySQL/TiDB server version string if connected."""
    if engine is None:
        return None
    try:
        with engine.connect() as conn:
            ver = conn.execute(text("SELECT VERSION()")).scalar()
            if not ver:
                return "MySQL"
            label = "TiDB" if "tidb" in str(ver).lower() else "MySQL"
            return f"{label} {ver}"
    except Exception:
        return None
