"""
Automated API Health, US Geocoding, 2-Input Validation, Predictions & PDF Verification Suite.

Requires environment variable `TEST_POLICE_PW` for authenticated officer PDF/history checks.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

BASE = os.getenv("ROADWISE_TEST_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def http_req(
    path: str,
    method: str = "GET",
    body: dict | None = None,
    token: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    url = f"{BASE}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()


def main() -> None:
    police_email = os.getenv("TEST_POLICE_EMAIL", "police@roadwise.gov")
    police_pw = os.environ["TEST_POLICE_PW"]

    print("=== 1. Public Health & Landing Summary ===")
    for ep in ("/", "/api/health", "/api/public-summary"):
        code, _, _ = http_req(ep)
        assert code == 200
        print(f"  GET {ep} -> HTTP {code}")

    print("\n=== 2. US Location Search & Validation ===")
    for q, expect_hits in (("Los Angeles, CA", True), ("Houston, TX", True), ("London, UK", False)):
        c, _, raw = http_req(f"/api/geocode?q={urllib.parse.quote(q)}&limit=5")
        data = json.loads(raw.decode())
        assert c == 200
        assert (data["count"] > 0) == expect_hits
        print(f"  GET /api/geocode?q={q!r} -> count={data['count']}")

    assert http_req("/api/predict", "POST", {"place_query": "Paris, France", "travel_datetime": "2025-10-15T17:30"})[0] == 422
    assert http_req("/api/predict", "POST", {"place_query": "Los Angeles, CA", "travel_datetime": "invalid-date"})[0] == 422

    print("\n=== 3. Authenticated Predictions, Operational Endpoints & PDF Content ===")
    tok = json.loads(http_req("/api/auth/login", "POST", {"email": police_email, "password": police_pw})[2])["access_token"]

    for ep in ("/api/reports", "/api/model-comparison", "/api/clusters", "/api/hotspots", "/api/analytics"):
        assert http_req(ep, token=tok)[0] == 200

    res = json.loads(http_req("/api/predict", "POST", {"place_query": "Atlanta, GA", "travel_datetime": "2025-11-14T23:30"}, token=tok)[2])
    c_pdf, hdrs, pdf_bytes = http_req(res["pdf_download_url"], token=tok)
    assert c_pdf == 200 and pdf_bytes.startswith(b"%PDF-") and "application/pdf" in hdrs.get("content-type", "")

    chunks = [c.split(b"endstream")[0].strip() for c in pdf_bytes.split(b">>\nstream\n")[1:]]
    decoded = "\n".join(zlib.decompress(base64.a85decode(c, adobe=True)).decode("latin-1", "ignore") for c in chunks)
    for marker in ("ROADWISE", res["report_id"], "Atlanta", "TRAFFIC POLICE ACTION GUIDANCE", "Disclaimer:"):
        assert marker in decoded, f"Missing '{marker}' inside PDF stream"
    print(f"  Verified prediction {res['report_id']} + ReportLab PDF ({len(pdf_bytes)} bytes, {len(chunks)} pages).")
    http_req("/api/auth/logout", "POST", token=tok)


if __name__ == "__main__":
    main()
