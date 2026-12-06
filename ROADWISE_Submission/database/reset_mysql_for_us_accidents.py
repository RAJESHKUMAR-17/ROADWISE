"""
Recreates the 5 active MySQL tables in `urban_risk_analytics` (`users`, `revoked_tokens`,
`model_metrics`, `cluster_profiles`, `prediction_history`), drops any obsolete
`resource_priorities` table, and seeds model metrics & cluster profiles.
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.database import Base, engine  # noqa: E402
from backend.state import initialize_application_state  # noqa: E402


def reset_and_seed_mysql() -> None:
    with engine.connect() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for tbl in (
            "prediction_history",
            "activity_logs",
            "revoked_tokens",
            "users",
            "resource_priorities",
            "cluster_profiles",
            "model_metrics",
        ):
            conn.execute(text(f"DROP TABLE IF EXISTS `{tbl}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        conn.commit()

    Base.metadata.create_all(bind=engine)
    initialize_application_state()

    with engine.connect() as conn:
        for tbl in ("users", "revoked_tokens", "activity_logs", "model_metrics", "cluster_profiles", "prediction_history"):
            cnt = conn.execute(text(f"SELECT COUNT(*) FROM `{tbl}`")).scalar()
            print(f"  MySQL {tbl}: {cnt} rows")


if __name__ == "__main__":
    reset_and_seed_mysql()
