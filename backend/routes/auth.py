"""
Authentication, Public Self-Registration (general_public ONLY), & Admin User CRUD Routes:
    POST   /api/auth/register   (Strictly assigns `general_public`; forbids role selection)
    POST   /api/auth/login      (All active roles: general_public, traffic_police, emergency_services, administrator)
    POST   /api/auth/logout     (Revokes JWT in MySQL `revoked_tokens` and clears cookie)
    GET    /api/auth/me         (Current authenticated user profile)

Administrative User CRUD (`administrator` JWT OR `X-Admin-Key` required):
    POST   /api/admin/users
    GET    /api/admin/users
    GET    /api/admin/users/{user_id}
    PATCH  /api/admin/users/{user_id}
    DELETE /api/admin/users/{user_id}
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models_db import User
from backend.schemas import (
    AdminUserCreate,
    AdminUserUpdate,
    LoginRequest,
    LoginResponse,
    PublicRegisterRequest,
    UserPublic,
)
from backend.services.auth import (
    ACCESS_COOKIE_NAME,
    create_access_token,
    extract_token_from_request,
    get_current_user,
    hash_password,
    log_activity,
    require_role,
    revoke_token,
    user_to_public,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["Authentication & Admin RBAC"])


@router.post("/auth/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def register_general_public_user(
    payload: PublicRegisterRequest,
    db: Session = Depends(get_db),
) -> UserPublic:
    """
    Public self-registration endpoint:
    - Validates full_name, unique email, matching strong passwords.
    - Hashes password with Argon2id.
    - Hardcodes role='general_public' on the server (`extra='forbid'` blocks client role fields).
    """
    existing = db.query(User).filter(User.email == payload.email).first()
    if existing is not None:
        log_activity(
            db,
            action="public_register",
            actor_email=payload.email,
            actor_role="guest",
            log_status="rejected",
            detail="Duplicate email rejected during public registration.",
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An account with email '{payload.email}' already exists.",
        )

    user = User(
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role="general_public",  # Unconditionally assigned server-side
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered.") from exc
    db.refresh(user)

    log_activity(
        db,
        action="public_register",
        actor=user,
        target_resource=f"user:{user.user_id}",
        detail="Public user registered with general_public role.",
    )
    return user_to_public(user)


def _is_https_request(request: Request) -> bool:
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or proto == "https"


@router.post("/auth/login", response_model=LoginResponse)
def login_user(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LoginResponse:
    """Authenticate any active user across the 4 roles and issue signed HS256 JWT."""
    user = db.query(User).filter(User.email == payload.email).first()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        log_activity(
            db,
            action="login_failed",
            actor_email=payload.email,
            actor_role="guest",
            log_status="denied",
            detail="Invalid email/password or inactive account.",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password, or account disabled.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, _jti, expires_in, _exp_dt = create_access_token(user)
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=token,
        max_age=expires_in,
        httponly=True,
        secure=_is_https_request(request),
        samesite="lax",
        path="/",
    )
    log_activity(
        db,
        action="login_success",
        actor=user,
        target_resource=f"user:{user.user_id}",
        detail=f"Authenticated session started for {user.role}.",
    )
    return LoginResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        user=user_to_public(user),
    )


@router.post("/auth/logout")
def logout_user_route(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Revoke active JWT (`jti`) in MySQL and clear HttpOnly session cookie."""
    tok = extract_token_from_request(request)
    uid = None
    if tok:
        _ok, uid = revoke_token(db, tok)
    if uid is not None:
        actor = db.query(User).filter(User.user_id == uid).first()
        if actor:
            log_activity(
                db,
                action="logout",
                actor=actor,
                target_resource=f"user:{actor.user_id}",
                detail="Token revoked on logout.",
            )
    response.delete_cookie(
        key=ACCESS_COOKIE_NAME,
        path="/",
        secure=_is_https_request(request),
        samesite="lax",
    )
    return {"status": "logged_out", "message": "Session terminated securely."}


@router.get("/auth/me", response_model=UserPublic)
def get_authenticated_profile(current_user: User = Depends(get_current_user)) -> UserPublic:
    """Return authenticated user profile and server-enforced role."""
    return user_to_public(current_user)


# ---------------------------------------------------------------------------
# Administrative User CRUD (Strictly `require_role("administrator")`)
# ---------------------------------------------------------------------------


@router.post(
    "/admin/users",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
)
def admin_create_user(
    payload: AdminUserCreate,
    current_admin: User = Depends(require_role("administrator")),
    db: Session = Depends(get_db),
) -> UserPublic:
    existing = db.query(User).filter(User.email == payload.email).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"User with email '{payload.email}' already exists.",
        )

    new_user = User(
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
    )
    db.add(new_user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Duplicate email.") from exc
    db.refresh(new_user)

    log_activity(
        db,
        action="admin_create_user",
        actor=current_admin,
        target_resource=f"user:{new_user.user_id}",
        detail=f"Provisioned {new_user.email} with role {new_user.role}.",
    )
    return user_to_public(new_user)


@router.get("/admin/users", response_model=list[UserPublic])
def admin_list_users(
    role: str | None = None,
    _current_admin: User = Depends(require_role("administrator")),
    db: Session = Depends(get_db),
) -> list[UserPublic]:
    query = db.query(User)
    if role and role.lower() != "all":
        query = query.filter(User.role == role.lower())
    rows = query.order_by(User.user_id.asc()).all()
    return [user_to_public(r) for r in rows]


@router.get("/admin/users/{user_id}", response_model=UserPublic)
def admin_get_user(
    user_id: int,
    _current_admin: User = Depends(require_role("administrator")),
    db: Session = Depends(get_db),
) -> UserPublic:
    user = db.query(User).filter(User.user_id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user_to_public(user)


@router.patch("/admin/users/{user_id}", response_model=UserPublic)
def admin_update_user(
    user_id: int,
    payload: AdminUserUpdate,
    current_admin: User = Depends(require_role("administrator")),
    db: Session = Depends(get_db),
) -> UserPublic:
    user = db.query(User).filter(User.user_id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if current_admin.user_id == user.user_id and payload.is_active is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrator cannot deactivate their own active account.",
        )
    if current_admin.user_id == user.user_id and payload.role is not None and payload.role != "administrator":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrator cannot downgrade their own active role.",
        )

    changes: list[str] = []
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
        changes.append("full_name")
    if payload.role is not None:
        user.role = payload.role
        changes.append(f"role={payload.role}")
    if payload.is_active is not None:
        user.is_active = bool(payload.is_active)
        changes.append(f"is_active={user.is_active}")
    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
        changes.append("password_reset")

    db.commit()
    db.refresh(user)

    log_activity(
        db,
        action="admin_update_user",
        actor=current_admin,
        target_resource=f"user:{user.user_id}",
        detail=f"Updated {user.email}: {', '.join(changes) or 'no-op'}",
    )
    return user_to_public(user)


@router.delete("/admin/users/{user_id}")
def admin_delete_user(
    user_id: int,
    current_admin: User = Depends(require_role("administrator")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    user = db.query(User).filter(User.user_id == user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if current_admin.user_id == user.user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrator cannot delete their own logged-in account.",
        )

    email = user.email
    db.delete(user)
    db.commit()

    log_activity(
        db,
        action="admin_delete_user",
        actor=current_admin,
        target_resource=f"user:{user_id}",
        detail=f"Deleted account {email}.",
    )
    return {"status": "deleted", "deleted_email": email}
