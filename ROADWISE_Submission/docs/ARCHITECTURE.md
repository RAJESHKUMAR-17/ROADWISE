# System Architecture & RBAC Specification

## 1. End-to-End Architecture

```text
[Browser: HTML5 / CSS3 / Vanilla JS / Chart.js / Leaflet.js]
                 │  HTTPS / HTTP (Bearer JWT + HttpOnly Cookie)
                 ▼
[FastAPI Application (`backend/main.py`)]
  ├── Auth & Provisioning (`backend/routes/auth.py`, `backend/services/auth.py`)
  │     ├── Argon2id verification (`argon2-cffi`)
  │     ├── HS256 JWT signing/expiry check (`exp`) + MySQL `revoked_tokens` blacklist
  │     └── Strict `require_role(...)` enforcement
  ├── Role Dashboards (`backend/routes/dashboards.py`)
  │     ├── GET /api/public/dashboard   -> `general_public`
  │     ├── GET /api/police/dashboard   -> `traffic_police`
  │     ├── GET /api/ems/dashboard      -> `emergency_services`
  │     └── GET /api/admin/dashboard    -> `administrator`
  ├── Shared 2-Input Inference & PDF (`backend/routes/prediction.py`)
  │     ├── `backend/services/geocoding.py`   (Nominatim US + local US gazetteer)
  │     ├── `backend/services/stakeholder.py` (Role + risk-tier advisories)
  │     └── `backend/services/pdf_report.py`  (ReportLab multi-section PDF)
  └── Spatial & Model Analytics (`backend/routes/analytics.py`, `reports.py`)
        └── Restricted to `traffic_police`, `emergency_services`, `administrator`
                 │
                 ▼
[MySQL 8.0 (`urban_risk_analytics`)] + [Scikit-learn Pipelines (`models/*.pkl`)]
```

## 2. Role Security Controls

1. **No Public Role Selection**: `POST /api/auth/register` uses `ConfigDict(extra="forbid")` on `PublicRegisterRequest`, rejecting any client-supplied `role` field (`HTTP 422`) and unconditionally setting `role="general_public"`.
2. **Administrator Isolation**: All `/api/admin/*` routes require an active user authenticated with `require_role("administrator")`. Initial administrator provisioning is performed exclusively via the trusted CLI (`database/manage_users.py`). Browser clients never receive or transmit server secrets.
3. **Anti-Tampering & Ownership**: Prediction ownership (`user_id`, `requested_by_role`) is recorded from verified server session context. `GET /api/predictions/{id}` and `/api/predictions/{id}/report.pdf` verify exact ownership/role before returning data or streaming PDFs (`HTTP 403` on cross-user or cross-role access).
4. **Immediate Logout Invalidation**: `POST /api/auth/logout` persists the token's `jti` into MySQL `revoked_tokens` and clears the `HttpOnly` cookie, preventing replay before token expiration.
