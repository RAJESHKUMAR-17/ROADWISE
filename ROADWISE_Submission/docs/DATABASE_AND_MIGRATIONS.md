# Database Schema & Migration Guide (MySQL 8.0)

Database Name: **`urban_risk_analytics`** (`backend/models_db.py`, DDL snapshot in `database/schema.sql`)

## 1. Tables Overview

1. **`users`**
   - `user_id` (`INT`, Primary Key, `AUTO_INCREMENT`)
   - `full_name` (`VARCHAR(120)`, `NOT NULL`)
   - `email` (`VARCHAR(180)`, `UNIQUE KEY ix_users_email`, normalized lowercase)
   - `password_hash` (`VARCHAR(255)`, salted Argon2id hash — plaintext never stored)
   - `role` (`VARCHAR(32)`, indexed, `CHECK (role IN ('general_public', 'traffic_police', 'emergency_services', 'administrator'))`)
   - `is_active` (`TINYINT(1)`, `NOT NULL`)
   - `created_at`, `updated_at` (`DATETIME`)
2. **`revoked_tokens`**
   - Stores logged-out JWT IDs (`jti` `UNIQUE`) with FK `user_id -> users.user_id ON DELETE CASCADE` and `expires_at`.
3. **`activity_logs`**
   - Audits `public_register`, `login_success`, `login_failed`, `logout`, `guest_prediction`, `user_prediction`, `download_pdf`, `admin_create_user`, `admin_update_user`, `admin_delete_user` (`user_id` FK -> `users.user_id ON DELETE SET NULL`).
4. **`model_metrics`**
   - Stores CV, Validation, and Test metrics, best hyperparameters JSON, 4x4 confusion matrices, and calibration verification flags for Logistic Regression, Random Forest, and Decision Tree.
5. **`cluster_profiles`**
   - Stores the 8 K-Means risk clusters (`cluster_id` PK with `autoincrement=False`), silhouette score (`0.1474`), and Davies-Bouldin index (`1.7420`).
6. **`prediction_history`**
   - Stores 2-input predictions (`place_query`, `resolved_address`, `travel_datetime`, `timezone`, coordinates, `predicted_severity` 1–4, `confidence_score`, `calibration_verified`, `risk_category`, `historical_context_json`, `explanation_json`, `stakeholder_guidance_json`).
   - Ownership columns: `user_id` (`FK -> users.user_id ON DELETE SET NULL`), `requested_by_role`, indexed via `ix_prediction_history_role_user (requested_by_role, user_id)`.

## 2. Database Setup & Safe Migrations

- **Apply Non-Destructive Schema Migration** (preserves all existing `users` and `prediction_history` records):
  ```powershell
  python database/migrate_add_public_admin_rbac.py
  ```
- **Apply Raw DDL (Clean Instance)**:
  ```powershell
  mysql -u root -p < database/schema.sql
  ```
- **Verify MySQL CRUD & Table Counts**:
  ```powershell
  python database/verify_mysql_crud.py
  ```
- **Provision Stakeholder & Administrator Accounts via CLI**:
  ```powershell
  python database/manage_users.py create --name "System Administrator" --email "admin@roadwise.gov" --role administrator --password "YOUR_PASSWORD"
  python database/manage_users.py list
  ```
