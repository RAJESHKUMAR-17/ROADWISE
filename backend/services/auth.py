"""
ROADWISE Multi-Role Authentication, Argon2id Password Hashing, Signed JWT Tokens,
Session Revocation, Audit Logging, and RBAC Dependencies.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.database import DATABASE_CONFIG_ERROR, get_db, get_optional_db
from backend.models_db import ActivityLog, RevokedToken, User
from backend.schemas import UserPublic

ACCESS_COOKIE_NAME = "roadwise_access_token"
ROLE_DISPLAY: dict[str, str] = {
    "general_public": "General Public",
    "traffic_police": "Traffic Police",
    "emergency_services": "Emergency Services",
    "administrator": "Administrator",
}
ROLE_DASHBOARDS: dict[str, str] = {
    "general_public": "public-dashboard.html",
    "traffic_police": "police-dashboard.html",
    "emergency_services": "ems-dashboard.html",
    "administrator": "admin-dashboard.html",
}

_PASSWORD_HASHER = PasswordHasher()
_EPHEMERAL_FALLBACK_KEY = secrets.token_hex(32)


def _get_jwt_secret() -> bytes:
    secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if not secret or "REPLACE_WITH" in secret:
        secret = _EPHEMERAL_FALLBACK_KEY
    return secret.encode("utf-8")


def _get_token_ttl_minutes() -> int:
    raw = os.getenv("JWT_EXPIRE_MINUTES", "60").strip()
    try:
        val = int(raw)
        return max(1, min(val, 1440))
    except ValueError:
        return 60


def hash_password(plain_password: str) -> str:
    """Hash a password with per-user salted Argon2id."""
    if not plain_password or len(plain_password) < 4:
        raise ValueError("Password cannot be empty.")
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify plaintext password against stored Argon2id hash in constant time."""
    if not plain_password or not password_hash:
        return False
    try:
        return bool(_PASSWORD_HASHER.verify(password_hash, plain_password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    pad_len = (-len(segment)) % 4
    return base64.urlsafe_b64decode(segment + ("=" * pad_len))


def create_access_token(
    user: User,
    expires_seconds: int | None = None,
) -> tuple[str, str, int, datetime]:
    """Create a signed HS256 JWT token for an authenticated user."""
    now = datetime.now(timezone.utc)
    ttl_seconds = (
        int(expires_seconds)
        if expires_seconds is not None
        else _get_token_ttl_minutes() * 60
    )
    exp_dt = now + timedelta(seconds=ttl_seconds)
    jti = secrets.token_hex(16)

    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user.user_id),
        "email": user.email,
        "role": user.role,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(exp_dt.timestamp()),
    }

    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(_get_jwt_secret(), signing_input, hashlib.sha256).digest()
    token = f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"
    return token, jti, ttl_seconds, exp_dt


def decode_and_verify_token(token: str) -> dict[str, Any]:
    """Verify HS256 signature and expiration claim (`exp`). Raises 401 on failure."""
    parts = (token or "").strip().split(".")
    if len(parts) != 3:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    h_b64, p_b64, sig_b64 = parts
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    expected_sig = _b64url_encode(
        hmac.new(_get_jwt_secret(), signing_input, hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication signature.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = json.loads(_b64url_decode(p_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Corrupted authentication token payload.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    now_ts = int(datetime.now(timezone.utc).timestamp())
    exp_ts = payload.get("exp")
    if not isinstance(exp_ts, int) or exp_ts <= now_ts:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session token has expired. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def extract_token_from_request(request: Request) -> str | None:
    """Read Bearer token from Authorization header or HttpOnly session cookie."""
    auth_header = request.headers.get("Authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        tok = auth_header[7:].strip()
        if tok:
            return tok
    cookie_tok = request.cookies.get(ACCESS_COOKIE_NAME, "").strip()
    return cookie_tok or None


def revoke_token(db: Session, token: str) -> tuple[bool, int | None]:
    """Record a token's `jti` as revoked in MySQL until expiry (best-effort on logout)."""
    try:
        payload = decode_and_verify_token(token)
        jti = str(payload.get("jti") or "")
        user_id = int(payload["sub"])
        exp_ts = int(payload["exp"])
    except Exception:
        return False, None

    if not jti:
        return False, None

    existing = db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
    if existing is None:
        db.add(
            RevokedToken(
                jti=jti,
                user_id=user_id,
                expires_at=datetime.fromtimestamp(exp_ts, tz=timezone.utc),
            )
        )
        db.commit()
    return True, user_id


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """Authenticate current user via JWT + MySQL revocation & active-user check."""
    token = extract_token_from_request(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in to access ROADWISE resources.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_and_verify_token(token)
    jti = str(payload.get("jti") or "")
    if jti:
        revoked = db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
        if revoked is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been logged out. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )

    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user subject in token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = db.query(User).filter(User.user_id == user_id).first()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_optional_current_user(
    request: Request,
    db: Session | None = Depends(get_optional_db),
) -> User | None:
    """
    Allow Guest (`None`) requests cleanly when no token is provided, while
    still rejecting invalid/expired/revoked tokens with `401 Unauthorized`
    (or `503` if a token is provided while MySQL is unconfigured).
    """
    if extract_token_from_request(request) is None:
        return None
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=DATABASE_CONFIG_ERROR or "MySQL database is not configured.",
        )
    return get_current_user(request, db)


def require_role(*allowed_roles: str) -> Callable[..., User]:
    """Dependency factory enforcing server-verified role membership (`403 Forbidden` otherwise)."""

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            allowed_labels = ", ".join(ROLE_DISPLAY.get(r, r) for r in allowed_roles)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Access denied for role '{ROLE_DISPLAY.get(current_user.role, current_user.role)}'. "
                    f"This resource is restricted to: {allowed_labels}."
                ),
            )
        return current_user

    return _checker


def log_activity(
    db: Session | None,
    action: str,
    actor: User | None = None,
    actor_role: str | None = None,
    actor_email: str | None = None,
    target_resource: str | None = None,
    log_status: str = "success",
    detail: str | None = None,
) -> None:
    """Persist auditable application security & operational activity in MySQL."""
    if db is None:
        return
    try:
        entry = ActivityLog(
            user_id=actor.user_id if actor else None,
            actor_email=actor.email if actor else actor_email,
            actor_role=(actor.role if actor else (actor_role or "guest")),
            action=action[:64],
            target_resource=target_resource[:180] if target_resource else None,
            status=log_status[:24],
            detail=detail[:500] if detail else None,
        )
        db.add(entry)
        db.commit()
    except Exception:
        db.rollback()


def user_to_public(user: User) -> UserPublic:
    return UserPublic(
        user_id=user.user_id,
        full_name=user.full_name,
        email=user.email,
        role=user.role,  # type: ignore[arg-type]
        role_display=ROLE_DISPLAY.get(user.role, user.role),
        dashboard_url=ROLE_DASHBOARDS.get(user.role, "index.html"),
        is_active=user.is_active,
        created_at=user.created_at.isoformat() if user.created_at else "",
    )
