# ROADWISE — Integrated Urban Risk Analytics System

A full-stack Machine Learning and Role-Based Access Control (RBAC) platform built on the **US Accidents** dataset (`sobhanmoosavi/us-accidents`) for **Guest Visitors**, **General Public Users**, **Traffic Police**, **Emergency Services**, and **System Administrators**.

---

## 1. Project Overview & Technology Stack

- **Frontend**: HTML5, CSS3, Vanilla JavaScript (ES6+), Chart.js 4, Leaflet.js
- **Backend**: Python 3.14+, FastAPI, Uvicorn (ASGI), Pydantic v2, ReportLab (`report.pdf`), OpenStreetMap Nominatim + US Gazetteer geocoding
- **Authentication & RBAC**: Salted **Argon2id** password hashing (`argon2-cffi`), signed expiring **HS256 JWT** (`Authorization: Bearer` + `HttpOnly` session cookie), MySQL `revoked_tokens` logout invalidation, and `activity_logs` auditing
- **Database**: MySQL 8.0 (`urban_risk_analytics`) via PyMySQL + SQLAlchemy 2.x ORM
- **Machine Learning**: Pandas, NumPy, Scikit-learn (`Logistic Regression`, `Random Forest`, `Decision Tree`, `CalibratedClassifierCV`, `K-Means`), Pickle (No XGBoost)

---

## 2. Five-Tier User & RBAC Permission Matrix

| Capability | Guest | General Public | Traffic Police | Emergency Services | Administrator |
|---|---|---|---|---|---|
| 2-Input Risk Prediction (`Place` + `Date/Time`) | Yes (Preview) | Yes (Saved) | Yes (Saved) | Yes (Saved) | Yes (Saved) |
| Public Registration (`register.html`) | Yes -> `general_public` | N/A | Blocked (`403`/Server) | Blocked | Blocked |
| Own History & Prediction Details | No (`401`) | Yes (Own IDs only) | Yes (`traffic_police`) | Yes (`emergency_services`) | Yes (Audit View) |
| Authorized PDF Download (`report.pdf`) | No (`401`) | Yes (Own IDs only) | Yes (`traffic_police`) | Yes (`emergency_services`) | Yes |
| Traffic Police Dashboard | No (`401`) | No (`403`) | **Yes** | No (`403`) | No (`403`) |
| Emergency Services Dashboard | No (`401`) | No (`403`) | No (`403`) | **Yes** | No (`403`) |
| Risk Map, Clusters & Model Reports | No (`401`) | No (`403`) | **Yes** | **Yes** | **Yes** |
| Administrator User & Audit Console | No (`401`) | No (`403`) | No (`403`) | No (`403`) | **Yes (`require_role("administrator")`)** |

---

## 3. Dataset & External Storage Setup

Because the full Kaggle **US Accidents (`US_Accidents_March23.csv`)** dataset is **2.85 GB** (`7,728,394` records across `49` US states, `2016–2023`), large CSV files are excluded from this submission archive and configured externally via `.env`:

1. Download `sobhanmoosavi/us-accidents` from Kaggle (`US_Accidents_March23.csv`).
2. Copy `.env.example` to `.env` and configure:
   - `DATABASE_URL=mysql+pymysql://root:YOUR_PASSWORD@localhost:3306/urban_risk_analytics`
   - `US_ACCIDENTS_RAW_PATH=D:\archive (4)\US_Accidents_March23.csv`
   - `US_ACCIDENTS_CLEANED_PATH=D:\us_accidents_processed\us_accidents_cleaned.csv`
   - `JWT_SECRET_KEY=<strong-random-hex>`
3. Run `python ml/data_pipeline.py --sample-rows 120000` to generate the cleaned modeling sample (`us_accidents_cleaned.csv`) and `full_us_summary.json` (while preserving `data/processed/pipeline_audit.json` included in this package).
4. **Immediate Evaluation**: Trained runtime models (`models/best_model.pkl`, `calibrated_model.pkl`, `clustering_model.pkl`, `model_metrics.pkl`) are pre-packaged so FastAPI boots and runs live predictions immediately without retraining.

---

## 4. Machine Learning Pipeline & Verified Metrics

- **2-Input Leakage-Safe Engineering** (`ml/transformers.py`): Strictly derives predictors from **US Place** (`State`, `County`, `City`, `Timezone`, `Start_Lat`, `Start_Lng`, training-only spatial grid densities) and **Travel Date/Time** (cyclical hour/month/day-of-week, rush-hour/late-night/weekend flags, NOAA astronomical solar elevation & `is_daylight`).
- **Chronological Split** (`ml/train_models.py`, `113,956` consistent `Source2` rows): Train `79,769` (`TimeSeriesSplit` CV) / Validation `17,093` / Untouched Test `17,094`.

| Model | CV Macro-F1 | Val Acc | Val Macro-F1 | Val W-F1 | Val ROC-AUC | Val Score | Test Macro-F1 | Test ROC-AUC | Selected |
|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| **Random Forest Classifier** | **0.3488** | 0.7384 | **0.3742** | 0.7404 | **0.8049** | **0.6314** | **0.3240** | 0.6520 | **Yes** |
| Decision Tree Classifier | 0.3436 | **0.7503** | 0.3656 | **0.7457** | 0.7928 | 0.6273 | 0.3197 | **0.6626** | No |
| Logistic Regression | 0.3004 | 0.7136 | 0.3152 | 0.6796 | 0.7619 | 0.5801 | 0.2707 | 0.6148 | No |

- **Verified Probability Calibration (`models/calibrated_model.pkl`)**: Sigmoid Platt scaling on validation reduced untouched test severe-event ECE from `0.1527` to `0.0224` and Brier score from `0.1975` to `0.1692` (`verified_on_untouched_test: true`).
- **Unsupervised K-Means Clustering (`ml/clustering.py`)**: `k = 8` profiles (`Silhouette = 0.1474`, `Davies-Bouldin Index = 1.7420`).

---

## 5. Folder Architecture

```text
ROADWISE_Submission/
├── README.md                  # Master project & submission documentation
├── requirements.txt           # Python dependencies
├── .env.example               # Sanitized environment variable template
├── backend/                   # FastAPI application, SQLAlchemy models, Auth/RBAC, Geocoding & PDF services
├── database/                  # MySQL DDL (schema.sql), migrations & CLI user management scripts
├── frontend/                  # 13 HTML pages, ROADWISE CSS, and modular Vanilla JS controllers
├── ml/                        # Preprocessing, transformers, multi-class training, evaluation & clustering
├── models/                    # Saved runtime .pkl pipelines & evaluation JSON bundles
├── data/processed/            # Pipeline accounting audit (pipeline_audit.json)
├── reports/                   # Model comparison & cluster analysis CSV exports
├── tests/                     # Automated RBAC, security, prediction, PDF & Admin test suites
└── docs/                      # Architecture, DB/Migrations, ML Report & Evaluation Summary
```

---

## 6. Quick Start & Verification Commands (Windows PowerShell)

```powershell
# 1. Create and activate Python virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure local .env (MySQL credentials + dataset paths + JWT_SECRET_KEY)
Copy-Item .env.example .env

# 4. Initialize or safely migrate MySQL 8.0 database (`urban_risk_analytics`)
python database\migrate_add_public_admin_rbac.py
# Or run fresh schema reset (drops & recreates tables):
# python database\reset_mysql_for_us_accidents.py

# 5. Provision first Administrator & officer accounts via secure CLI
python database\manage_users.py create --name "System Administrator" --email "admin@roadwise.gov" --role administrator --password "STRONG_ADMIN_PASSWORD"
python database\manage_users.py create --name "Traffic Police Command" --email "police@roadwise.gov" --role traffic_police --password "STRONG_POLICE_PASSWORD"
python database\manage_users.py create --name "Emergency Services Dispatch" --email "ems@roadwise.gov" --role emergency_services --password "STRONG_EMS_PASSWORD"

# 6. Start FastAPI backend + frontend
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open **`http://127.0.0.1:8000/app/index.html`** (or `http://127.0.0.1:8000/app/login.html` / `/app/register.html`).

For automated tests, see [tests/README_TESTS.md](tests/README_TESTS.md).
For detailed documentation, see [docs/PROJECT_SUBMISSION_REPORT.md](docs/PROJECT_SUBMISSION_REPORT.md).
