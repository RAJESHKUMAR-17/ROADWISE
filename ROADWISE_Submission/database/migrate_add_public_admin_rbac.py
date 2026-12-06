"""
Non-Destructive MySQL 8.0 Schema Migration for Multi-Role RBAC
(`general_public`, `traffic_police`, `emergency_services`, `administrator`) + `activity_logs`.

Preserves ALL existing rows in `users`, `prediction_history`, `revoked_tokens`,
`model_metrics`, and `cluster_profiles` without dropping tables.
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

from backend.database import Base, engine  # noqa: E402
from backend.models_db import ActivityLog  # noqa: F401, E402


def run_safe_migration() -> None:
    with engine.connect() as conn:
        # 1. Inspect & safely expand `users.ck_users_valid_role` CHECK constraint
        chk_exists = conn.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS "
                "WHERE CONSTRAINT_SCHEMA = DATABASE() "
                "AND TABLE_NAME = 'users' "
                "AND CONSTRAINT_NAME = 'ck_users_valid_role'"
            )
        ).scalar()
        if chk_exists:
            conn.execute(text("ALTER TABLE `users` DROP CHECK `ck_users_valid_role`"))

        conn.execute(
            text(
                "ALTER TABLE `users` ADD CONSTRAINT `ck_users_valid_role` "
                "CHECK (`role` IN ('general_public', 'traffic_police', 'emergency_services', 'administrator'))"
            )
        )

        # 2. Ensure composite index on `prediction_history(requested_by_role, user_id)` exists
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

    # 3. Create any new tables (`activity_logs`) without dropping or altering existing data
    Base.metadata.create_all(bind=engine)

    with engine.connect() as conn:
        show_users = conn.execute(text("SHOW CREATE TABLE `users`")).fetchone()[1]
        print("Verified `users` schema constraint:")
        for line in show_users.splitlines():
            if "CHECK" in line:
                print(" ", line.strip())
        for tbl in ("users", "revoked_tokens", "activity_logs", "model_metrics", "cluster_profiles", "prediction_history"):
            cnt = conn.execute(text(f"SELECT COUNT(*) FROM `{tbl}`")).scalar()
            print(f"  Preserved MySQL `{tbl}` row count: {cnt}")


if __name__ == "__main__":
    run_safe_migration()
