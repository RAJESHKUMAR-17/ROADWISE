"""
Non-Destructive MySQL 8.0 / TiDB Cloud Schema Migration for Multi-Role RBAC
(`general_public`, `traffic_police`, `emergency_services`, `administrator`) + all 6 tables.

Creates any missing tables safely and upgrades legacy constraints/indexes without dropping
tables or overwriting existing data.
"""

from __future__ import annotations

import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

from backend.database import Base, engine, require_database_configured  # noqa: E402
from backend.models_db import (  # noqa: F401, E402
    ActivityLog,
    ClusterProfile,
    ModelMetric,
    PredictionHistory,
    RevokedToken,
    User,
)


def run_safe_migration() -> None:
    require_database_configured()
    assert engine is not None

    # 1. Safely create any missing tables first (works cleanly on empty TiDB / MySQL DB)
    Base.metadata.create_all(bind=engine)

    with engine.connect() as conn:
        # 2. Ensure `users.ck_users_valid_role` supports all 4 roles (MySQL + TiDB syntax compatible)
        create_sql = conn.execute(text("SHOW CREATE TABLE `users`")).fetchone()[1]
        if "administrator" not in create_sql or "general_public" not in create_sql:
            chk_exists = conn.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS "
                    "WHERE CONSTRAINT_SCHEMA = DATABASE() "
                    "AND TABLE_NAME = 'users' "
                    "AND CONSTRAINT_NAME = 'ck_users_valid_role'"
                )
            ).scalar()
            if chk_exists:
                try:
                    conn.execute(text("ALTER TABLE `users` DROP CHECK `ck_users_valid_role`"))
                except Exception:
                    conn.execute(text("ALTER TABLE `users` DROP CONSTRAINT `ck_users_valid_role`"))
            conn.execute(
                text(
                    "ALTER TABLE `users` ADD CONSTRAINT `ck_users_valid_role` "
                    "CHECK (`role` IN ('general_public', 'traffic_police', 'emergency_services', 'administrator'))"
                )
            )

        # 3. Ensure composite index on `prediction_history(requested_by_role, user_id)` exists
        idx_exists = conn.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.STATISTICS "
                "WHERE TABLE_SCHEMA = DATABASE() "
                "AND TABLE_NAME = 'prediction_history' "
                "AND INDEX_NAME = 'ix_prediction_history_role_user'"
            )
        ).scalar()
        if not idx_exists:
            conn.execute(
                text(
                    "CREATE INDEX `ix_prediction_history_role_user` "
                    "ON `prediction_history` (`requested_by_role`, `user_id`)"
                )
            )
        conn.commit()

        print("Verified `users` schema constraint and all 6 tables:")
        for tbl in (
            "users",
            "revoked_tokens",
            "activity_logs",
            "model_metrics",
            "cluster_profiles",
            "prediction_history",
        ):
            cnt = conn.execute(text(f"SELECT COUNT(*) FROM `{tbl}`")).scalar()
            print(f"  `{tbl}` row count: {cnt}")


if __name__ == "__main__":
    run_safe_migration()
