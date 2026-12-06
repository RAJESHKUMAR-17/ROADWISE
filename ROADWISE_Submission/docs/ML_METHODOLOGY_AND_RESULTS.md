# Machine Learning Pipeline, Evaluation & Calibration Results

## 1. Data Preprocessing & Leakage Prevention (`ml/data_pipeline.py`, `ml/transformers.py`)

- **Source Dataset**: Kaggle US Accidents (`sobhanmoosavi/us-accidents`, `7,728,394` raw records across `49` US states, `19.46%` overall `Severity >= 3`).
- **Source Consistency**: `Source1` (Bing) experienced a late-2020 severity definition shift; modeling uses `113,956` deduplicated `Source2` (MapQuest, `2018-01` to `2022-09`) records (`Severity 1: 3,264`, `Severity 2: 72,686`, `Severity 3: 37,293`, `Severity 4: 713`).
- **2-Input Feature Architecture (`INTAKE_COLUMNS`)**:
  - Predictors are strictly restricted to what is derivable from **Input 1: US Place** and **Input 2: Date & Time** (`State`, `County`, `City`, `Timezone`, `Start_Lat`, `Start_Lng`, `start_hour`, `start_dayofweek`, `start_month`, `day_of_year`).
  - Engineered features include cyclical transforms (`hour_sin/cos`, `month_sin/cos`, `dow_sin/cos`), `is_rush_hour`, `is_late_night`, `is_weekend`, deterministic astronomical `solar_elevation_deg` & `is_daylight`, and leakage-free `TrainingFrequencyEncoder` spatial grid densities fit strictly on `X_train`.
  - Post-incident attributes (`End_Time`, `Distance(mi)`, `Description`, `duration_minutes`) and unprovided weather/road-sensor telemetry are excluded from prediction inference.

## 2. Chronological Evaluation & Model Comparison (`ml/train_models.py`, `reports/model_comparison.csv`)

Chronological split: **Train** `79,769` (`TimeSeriesSplit(n_splits=3)` CV) | **Validation** `17,093` | **Untouched Test** `17,094`.

Selection formula on Validation: `0.35 * F1_macro + 0.30 * ROC_AUC_OvR + 0.25 * F1_weighted + 0.10 * Accuracy`.

| Model | CV Macro-F1 | Val Acc | Val Macro-F1 | Val W-F1 | Val ROC-AUC | Val Score | Test Acc | Test Macro-F1 | Test ROC-AUC | Selected |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| **Random Forest Classifier** | **0.3488** | 0.7384 | **0.3742** | 0.7404 | **0.8049** | **0.6314** | 0.5593 | **0.3240** | 0.6520 | **Yes** |
| Decision Tree Classifier | 0.3436 | **0.7503** | 0.3656 | **0.7457** | 0.7928 | 0.6273 | **0.5732** | 0.3197 | **0.6626** | No |
| Logistic Regression | 0.3004 | 0.7136 | 0.3152 | 0.6796 | 0.7619 | 0.5801 | 0.5257 | 0.2707 | 0.6148 | No |

- **Probability Calibration (`models/calibrated_model.pkl`)**: Sigmoid Platt scaling (`CalibratedClassifierCV(FrozenEstimator(best_model), method="sigmoid")`) fit on Validation and verified on Untouched Test reduced severe-event ECE from `0.1527` -> `0.0224` and Brier score from `0.1975` -> `0.1692` (`verified_on_untouched_test: true`).
- **Known Scope Limitations**: Using only location and date/time excludes live crash-time weather and road conditions; additionally, `Severity 1` records concentrate heavily in the late-2020 chronological test window (`support=11` in Validation vs `3,221` in Test), so top predicted class labels span Severities `2`, `3`, and `4` while assigning non-zero calibrated probability across all 4 classes.

## 3. Unsupervised K-Means Risk Clustering (`ml/clustering.py`, `reports/cluster_analysis.csv`)

- **Cluster Count**: `k = 8` (`Silhouette = 0.1474`, `Davies-Bouldin Index = 1.7420`) across spatial coordinates, timing flags, weather telemetry, and road infrastructure features (`113,956` records, `33.35%` baseline Severity 3–4).
