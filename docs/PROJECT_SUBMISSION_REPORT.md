# College Project Submission Report — ROADWISE Integrated Urban Risk Analytics System

## 1. Objective & Real-World Alignment
ROADWISE is a full-stack Machine Learning and Role-Based Access Control (RBAC) platform designed for accident severity estimation and decision support across the **US Accidents (`sobhanmoosavi/us-accidents`)** dataset. It avoids post-incident data leakage and clearly separates historical-data analytical guidance from real-time crash telemetry or live emergency dispatch.

## 2. Evaluation Checklist Alignment

- **Problem Formulation & Domain Value**: Multi-class Severity (`1–4`) risk forecasting paired with `LOW RISK`, `MEDIUM RISK`, and `HIGH RISK` safety/preparedness guidance tailored dynamically to user role.
- **Clean Architecture & Stack Discipline**: Pure HTML5, CSS3, Vanilla JS, Chart.js, Leaflet.js, FastAPI, Uvicorn, MySQL 8.0 (`SQLAlchemy` + `PyMySQL`), Pandas, NumPy, Scikit-learn, Pickle, Argon2id, ReportLab (No React/Node/XGBoost).
- **Machine Learning Rigor**: Chronological split (`79,769 / 17,093 / 17,094`), 3 supervised models compared (`Random Forest`, `Decision Tree [Gini vs Entropy]`, `Logistic Regression`), `TimeSeriesSplit` CV, untouched Test evaluation, verified Sigmoid probability calibration (`ECE: 0.1527 -> 0.0224`), and K-Means clustering (`k = 8`).
- **5 User Experiences & Strict RBAC**:
  1. **Guest Visitor**: Unauthenticated 2-input US geocoding & severity prediction with road safety guidance; blocked from user histories, PDFs, dashboards, and operational analytics.
  2. **General Public**: Self-registration (`POST /api/auth/register` strictly assigning `general_public`), personal dashboard (`public-dashboard.html`), private history isolation, prediction detail view, and authorized PDF downloads.
  3. **Traffic Police**: Hotspot monitoring map, state analytics, 24-hour frequency peaks, high-risk table, Traffic Police recommendations, and role-scoped history.
  4. **Emergency Services**: High-severity locations, weather & state clearance duration analysis, empirical regional timezone exposure (with explicit disclosure regarding absent hospital/EMS coordinates), route blockage factors, and readiness guidance.
  5. **Administrator**: Secure login (`require_role("administrator")`), CLI bootstrap provisioning (`database/manage_users.py`), live system KPIs, user management CRUD across `general_public` / `traffic_police` / `emergency_services`, and real MySQL `activity_logs`.
- **Database Engineering**: Normalized 6-table MySQL 8.0 schema with foreign keys, check constraints, unique indexes, non-destructive schema migration (`database/migrate_add_public_admin_rbac.py`), and verified CRUD operations.
- **Verification & Quality**: Automated API, RBAC, ownership, PDF, and audit test suites (`tests/`), plus responsive Desktop (`1280x800`) and Mobile (`375x812`) browser verification.
