"""
Automated RBAC, Administrator Authentication, Guest, Public Registration, Ownership, & Security Test Suite.

Reads configuration from `.env` and test account passwords from environment variables
(`TEST_POLICE_PW`, `TEST_EMS_PW`, `TEST_ADMIN_PW`). No credentials are hardcoded.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import sys
import urllib.error
import urllib.request
import zlib
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

from backend.database import SessionLocal, engine  # noqa: E402
from backend.models_db import User  # noqa: E402
from backend.services.auth import create_access_token  # noqa: E402

BASE = os.getenv("ROADWISE_TEST_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def http_req(
    path: str,
    method: str = "GET",
    body: dict | None = None,
    token: str | None = None,
    headers_extra: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    url = f"{BASE}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers: dict[str, str] = {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if headers_extra:
        headers.update(headers_extra)

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()


def decode_reportlab_pdf(pdf_bytes: bytes) -> str:
    chunks = [c.split(b"endstream")[0].strip() for c in pdf_bytes.split(b">>\nstream\n")[1:]]
    return "\n".join(
        zlib.decompress(base64.a85decode(c, adobe=True)).decode("latin-1", "ignore")
        for c in chunks
    )


def run_suite() -> None:
    police_email = os.getenv("TEST_POLICE_EMAIL", "police@roadwise.gov")
    ems_email = os.getenv("TEST_EMS_EMAIL", "ems@roadwise.gov")
    admin_email = os.getenv("TEST_ADMIN_EMAIL", "admin@roadwise.gov")

    police_pw = os.environ["TEST_POLICE_PW"]
    ems_pw = os.environ["TEST_EMS_PW"]
    admin_pw = os.environ["TEST_ADMIN_PW"]

    print("=== 1. MySQL Schema & Existing Data Preservation ===")
    with engine.connect() as conn:
        u_cnt = conn.execute(text("SELECT COUNT(*) FROM users")).scalar()
        p_cnt = conn.execute(text("SELECT COUNT(*) FROM prediction_history")).scalar()
        print(f"  MySQL users={u_cnt}, prediction_history={p_cnt}")
        assert u_cnt >= 3

    print("\n=== 2. Guest Prediction & Protected Resource Blocking (401) ===")
    assert http_req("/api/geocode?q=Miami&limit=3")[0] == 200
    c_gp, _, r_gp = http_req(
        "/api/predict",
        method="POST",
        body={"place_query": "Miami, FL", "travel_datetime": "2025-07-04T02:15", "role": "administrator"},
    )
    assert c_gp == 200
    gp = json.loads(r_gp.decode())
    assert gp["requested_by_role"] == "guest" and gp["saved_to_history"] is False and gp["pdf_download_url"] is None
    assert gp["stakeholder_guidance"]["primary_guidance"]["card_title"] == "PUBLIC ROAD SAFETY RECOMMENDATIONS"
    assert "traffic_police" not in gp["stakeholder_guidance"]

    for blocked in (
        "/api/history",
        "/api/public/dashboard",
        "/api/police/dashboard",
        "/api/ems/dashboard",
        "/api/admin/dashboard",
        "/api/admin/users",
        "/api/analytics",
        "/api/hotspots",
        "/api/clusters",
        "/api/reports",
    ):
        assert http_req(blocked)[0] == 401, f"Expected 401 for Guest on {blocked}"
    print("  Guest checks passed.")

    print("\n=== 3. Public Self-Registration Validation & Anti-Escalation ===")
    suffix = secrets.token_hex(4)
    email_a = f"public.a.{suffix}@example.com"
    email_b = f"public.b.{suffix}@example.com"
    pw_pub = "PublicTest!2026"

    assert (
        http_req(
            "/api/auth/register",
            "POST",
            {"full_name": "Role Spoof", "email": f"spoof.{suffix}@example.com", "password": pw_pub, "confirm_password": pw_pub, "role": "administrator"},
        )[0]
        == 422
    )
    assert (
        http_req(
            "/api/auth/register",
            "POST",
            {"full_name": "Mismatch", "email": f"mm.{suffix}@example.com", "password": pw_pub, "confirm_password": "OtherPassword123"},
        )[0]
        == 422
    )

    c_ra, _, r_ra = http_req(
        "/api/auth/register",
        "POST",
        {"full_name": "Public User A", "email": email_a, "password": pw_pub, "confirm_password": pw_pub},
    )
    assert c_ra == 201
    ua = json.loads(r_ra.decode())
    assert ua["role"] == "general_public" and ua["dashboard_url"] == "public-dashboard.html"

    assert (
        http_req(
            "/api/auth/register",
            "POST",
            {"full_name": "Dup", "email": email_a, "password": pw_pub, "confirm_password": pw_pub},
        )[0]
        == 409
    )

    c_rb, _, r_rb = http_req(
        "/api/auth/register",
        "POST",
        {"full_name": "Public User B", "email": email_b, "password": pw_pub, "confirm_password": pw_pub},
    )
    assert c_rb == 201
    ub = json.loads(r_rb.decode())
    print(f"  Registered General Public A (#{ua['user_id']}) and B (#{ub['user_id']}).")

    print("\n=== 4. Ownership Isolation, PDF Access & General Public Restrictions ===")
    tok_a = json.loads(http_req("/api/auth/login", "POST", {"email": email_a, "password": pw_pub})[2])["access_token"]
    tok_b = json.loads(http_req("/api/auth/login", "POST", {"email": email_b, "password": pw_pub})[2])["access_token"]

    pa = json.loads(http_req("/api/predict", "POST", {"place_query": "Atlanta, GA", "travel_datetime": "2025-11-14T23:30"}, token=tok_a)[2])
    pb = json.loads(http_req("/api/predict", "POST", {"place_query": "Charlotte, NC", "travel_datetime": "2025-08-20T08:15"}, token=tok_b)[2])

    pd_a = json.loads(http_req("/api/public/dashboard", token=tok_a)[2])
    assert {x["id"] for x in pd_a["personal_predictions"]} == {pa["prediction_id"]}
    assert http_req(f"/api/predictions/{pb['prediction_id']}", token=tok_a)[0] == 403
    assert http_req(f"/api/predictions/{pb['prediction_id']}/report.pdf", token=tok_a)[0] == 403

    c_pdf_a, _, b_pdf_a = http_req(pa["pdf_download_url"], token=tok_a)
    assert c_pdf_a == 200 and b_pdf_a.startswith(b"%PDF-")
    assert "PUBLIC ROAD SAFETY RECOMMENDATIONS" in decode_reportlab_pdf(b_pdf_a)

    for forbidden in ("/api/police/dashboard", "/api/ems/dashboard", "/api/admin/dashboard", "/api/admin/users", "/api/analytics", "/api/clusters", "/api/reports"):
        assert http_req(forbidden, token=tok_a)[0] == 403
    print("  General Public ownership & 403 boundary checks passed.")

    print("\n=== 5. Officer & Strict Administrator `require_role('administrator')` Checks ===")
    tok_tp = json.loads(http_req("/api/auth/login", "POST", {"email": police_email, "password": police_pw})[2])["access_token"]
    tok_ems = json.loads(http_req("/api/auth/login", "POST", {"email": ems_email, "password": ems_pw})[2])["access_token"]

    assert http_req("/api/police/dashboard", token=tok_tp)[0] == 200
    assert http_req("/api/ems/dashboard", token=tok_tp)[0] == 403
    assert http_req("/api/admin/dashboard", token=tok_tp)[0] == 403
    assert http_req("/api/ems/dashboard", token=tok_ems)[0] == 200
    assert http_req("/api/police/dashboard", token=tok_ems)[0] == 403
    assert http_req("/api/admin/dashboard", token=tok_ems)[0] == 403

    # Ensure unauthenticated requests carrying random X-Admin-Key cannot bypass require_role("administrator")
    assert http_req("/api/admin/users", headers_extra={"X-Admin-Key": "any-key"})[0] == 401
    assert http_req("/api/admin/dashboard", headers_extra={"X-Admin-Key": "any-key"})[0] == 401

    ad_login = json.loads(http_req("/api/auth/login", "POST", {"email": admin_email, "password": admin_pw})[2])
    tok_adm = ad_login["access_token"]
    assert ad_login["user"]["role"] == "administrator" and ad_login["user"]["dashboard_url"] == "admin-dashboard.html"

    c_ad, _, r_ad = http_req("/api/admin/dashboard", token=tok_adm)
    assert c_ad == 200
    ad_dash = json.loads(r_ad.decode())
    assert ad_dash["system_stats"]["total_users"] >= 5 and len(ad_dash["activity_logs"]) >= 1

    # Admin CRUD + Self-protection + Cleanup
    assert http_req(f"/api/admin/users/{ub['user_id']}", "PATCH", {"is_active": False}, token=tok_adm)[0] == 200
    assert http_req("/api/auth/login", "POST", {"email": email_b, "password": pw_pub})[0] == 401
    assert http_req(f"/api/admin/users/{ub['user_id']}", "PATCH", {"is_active": True}, token=tok_adm)[0] == 200
    assert http_req(f"/api/admin/users/{ua['user_id']}", "DELETE", token=tok_adm)[0] == 200
    assert http_req(f"/api/admin/users/{ub['user_id']}", "DELETE", token=tok_adm)[0] == 200

    # Logout & Expiry
    assert http_req("/api/auth/logout", "POST", token=tok_adm)[0] == 200
    assert http_req("/api/admin/dashboard", token=tok_adm)[0] == 401

    db = SessionLocal()
    try:
        adm_user = db.query(User).filter(User.email == admin_email).first()
        expired_tok, _, _, _ = create_access_token(adm_user, expires_seconds=-10)
    finally:
        db.close()
    assert http_req("/api/auth/me", token=expired_tok)[0] == 401

    print("ALL RBAC, ADMIN, OWNERSHIP, EXPIRY, LOGOUT & SECURITY TESTS PASSED.")


if __name__ == "__main__":
    run_suite()
