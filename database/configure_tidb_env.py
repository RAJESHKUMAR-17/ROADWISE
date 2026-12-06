"""
Interactive Secure TiDB Cloud Environment Configurator.
Prompts for TiDB Cloud connection fields (masking the password with getpass)
and writes gitignored `.env` locally without printing credentials to stdout.

Usage:
    python database/configure_tidb_env.py
"""

from __future__ import annotations

import getpass
import secrets
from pathlib import Path
from urllib.parse import quote_plus

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"


def main() -> None:
    print("ROADWISE TiDB Cloud Local .env Configurator (credentials stay local & gitignored)")
    host = input("TiDB Host (e.g. gateway01.us-west-2.prod.aws.tidbcloud.com): ").strip()
    port = input("TiDB Port [4000]: ").strip() or "4000"
    user = input("TiDB Username: ").strip()
    password = getpass.getpass("TiDB Password (input hidden): ")
    db_name = input("Database Name [urban_risk_analytics]: ").strip() or "urban_risk_analytics"
    ssl_ca = input("Optional SSL CA path (leave blank to auto-detect certifi/system CA): ").strip()

    if not host or not user or not password:
        raise SystemExit("Host, username, and password are required.")

    encoded_user = quote_plus(user)
    encoded_pw = quote_plus(password)
    db_url = f"mysql+pymysql://{encoded_user}:{encoded_pw}@{host}:{port}/{db_name}"
    jwt_secret = secrets.token_hex(32)

    lines = [
        f"DATABASE_URL={db_url}",
        "MYSQL_SSL=true",
        f"MYSQL_SSL_CA={ssl_ca}",
        "OPENBLAS_NUM_THREADS=1",
        "OMP_NUM_THREADS=1",
        "CORS_ORIGINS=*",
        f"JWT_SECRET_KEY={jwt_secret}",
        "JWT_EXPIRE_MINUTES=60",
    ]
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved local configuration to {ENV_PATH} (host={host}:{port}, db={db_name}, password hidden).")


if __name__ == "__main__":
    main()
