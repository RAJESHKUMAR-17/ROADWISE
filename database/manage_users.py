"""
Administrative Stakeholder Account Provisioning & CRUD Utility (`users` table).

Usage examples:
    python database/manage_users.py ensure-schema
    python database/manage_users.py create --name "System Administrator" --email "admin@roadwise.gov" --role administrator --password-env INIT_ADMIN_PW --if-not-exists
    python database/manage_users.py create --name "Traffic Police Command" --email "police@roadwise.gov" --role traffic_police --password-env INIT_POLICE_PW --if-not-exists
    python database/manage_users.py list
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

from backend.database import Base, SessionLocal, engine, require_database_configured  # noqa: E402
from backend.models_db import ALLOWED_USER_ROLES, User  # noqa: E402
from backend.services.auth import hash_password  # noqa: E402


def ensure_tables() -> None:
    require_database_configured()
    assert engine is not None
    Base.metadata.create_all(bind=engine)


def upsert_user(
    full_name: str,
    email: str,
    password: str,
    role: str,
    is_active: bool = True,
    if_not_exists: bool = False,
) -> User:
    ensure_tables()
    assert SessionLocal is not None
    norm_email = email.strip().lower()
    if role not in ALLOWED_USER_ROLES:
        raise ValueError(f"Role must be one of {ALLOWED_USER_ROLES}")
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == norm_email).first()
        if user is None:
            user = User(
                full_name=full_name.strip(),
                email=norm_email,
                password_hash=hash_password(password),
                role=role,
                is_active=is_active,
            )
            db.add(user)
            action = "Created"
        elif if_not_exists:
            print(f"Preserved existing user #{user.user_id}: {user.email} [{user.role}] (password unchanged)")
            return user
        else:
            user.full_name = full_name.strip()
            user.password_hash = hash_password(password)
            user.role = role
            user.is_active = is_active
            action = "Updated"
        db.commit()
        db.refresh(user)
        print(f"{action} user #{user.user_id}: {user.email} [{user.role}] active={user.is_active}")
        return user
    finally:
        db.close()


def list_users() -> None:
    ensure_tables()
    assert SessionLocal is not None
    db = SessionLocal()
    try:
        rows = db.query(User).order_by(User.user_id.asc()).all()
        for r in rows:
            print(f"  #{r.user_id} | {r.email:28s} | {r.role:18s} | active={r.is_active} | {r.full_name}")
        if not rows:
            print("  (no users in `users` table)")
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage ROADWISE MySQL/TiDB stakeholder accounts.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("ensure-schema", help="Create missing RBAC tables in MySQL/TiDB")
    sub.add_parser("list", help="List provisioned users (excluding password hashes)")

    p_create = sub.add_parser("create", help="Create or update a stakeholder user")
    p_create.add_argument("--name", required=True)
    p_create.add_argument("--email", required=True)
    p_create.add_argument("--role", required=True, choices=ALLOWED_USER_ROLES)
    p_create.add_argument("--password-env", required=False, default=None)
    p_create.add_argument("--password", required=False, default=None)
    p_create.add_argument("--inactive", action="store_true")
    p_create.add_argument(
        "--if-not-exists",
        action="store_true",
        help="Skip updating password/fields if user email already exists",
    )

    args = parser.parse_args()
    if args.cmd == "ensure-schema":
        ensure_tables()
        print("Verified MySQL/TiDB RBAC schema (`users`, `revoked_tokens`, `activity_logs`, etc.).")
    elif args.cmd == "list":
        list_users()
    elif args.cmd == "create":
        pw = (
            os.getenv(args.password_env, "").strip()
            if args.password_env
            else (args.password or "").strip()
        )
        if not pw:
            raise SystemExit("Supply --password or --password-env with a non-empty password.")
        upsert_user(
            full_name=args.name,
            email=args.email,
            password=pw,
            role=args.role,
            is_active=not args.inactive,
            if_not_exists=bool(args.if_not_exists),
        )


if __name__ == "__main__":
    main()
