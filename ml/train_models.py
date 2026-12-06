"""
Multi-Class (Severity 1-4) Supervised Model Training & Calibration Verification
Using Strictly 2-Input-Derivable Location + Date/Time Features.

Trains THREE classification algorithms (NO XGBoost):
    1. Logistic Regression (multinomial / lbfgs with StandardScaler + OneHotEncoder)
    2. Random Forest Classifier (tuned n_estimators, max_depth, min_samples_split, class_weight)
    3. Decision Tree Classifier (comparing Gini vs. Entropy criteria)

Outputs:
    models/logistic_regression.pkl
    models/random_forest.pkl
    models/decision_tree.pkl
    models/best_model.pkl
    models/calibrated_model.pkl
    models/model_metrics.pkl
    models/best_model_metadata.json
    reports/model_comparison.csv
"""

from __future__ import annotations

import json
import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.frozen import FrozenEstimator
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.data_pipeline import DEFAULT_CLEANED_PATH  # noqa: E402
from ml.evaluation import SELECTION_WEIGHTS, compute_classification_metrics  # noqa: E402
from ml.feature_analysis import (  # noqa: E402
    compute_empirical_risk_factors,
    extract_lr_coefficients,
    extract_rf_feature_importance,
)
from ml.transformers import (  # noqa: E402
    CATEGORICAL_FEATURE_COLUMNS,
    INTAKE_COLUMNS,
    LocationTimeFeatureEngineer,
    NUMERIC_FEATURE_COLUMNS,
    TrainingFrequencyEncoder,
)

MODELS_DIR = PROJECT_ROOT / "models"
REPORTS_DIR = PROJECT_ROOT / "reports"


def build_preprocessor(max_categories: int = 55) -> ColumnTransformer:
    numeric_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    categorical_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="constant", fill_value="Unknown")),
            (
                "onehot",
                OneHotEncoder(
                    handle_unknown="infrequent_if_exist",
                    max_categories=max_categories,
                    sparse_output=False,
                ),
            ),
        ]
    )
    return ColumnTransformer(
        transformers=[
            ("num", numeric_pipe, NUMERIC_FEATURE_COLUMNS),
            ("cat", categorical_pipe, CATEGORICAL_FEATURE_COLUMNS),
        ],
        remainder="drop",
    )


def build_full_pipeline(classifier: Any, max_categories: int = 55) -> Pipeline:
    return Pipeline(
        steps=[
            ("feature_engineer", LocationTimeFeatureEngineer()),
            ("freq_encoder", TrainingFrequencyEncoder()),
            ("preprocessor", build_preprocessor(max_categories=max_categories)),
            ("classifier", classifier),
        ]
    )


def chronological_split(
    df: pd.DataFrame,
    train_frac: float = 0.70,
    val_frac: float = 0.15,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    ordered = df.sort_values("Start_Time", kind="mergesort").reset_index(drop=True)
    n = len(ordered)
    train_end = int(n * train_frac)
    val_end = int(n * (train_frac + val_frac))
    return (
        ordered.iloc[:train_end].copy(),
        ordered.iloc[train_end:val_end].copy(),
        ordered.iloc[val_end:].copy(),
    )


def _save_pickle(obj: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        pickle.dump(obj, f, protocol=pickle.HIGHEST_PROTOCOL)


def _prepare_intake_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    dt = pd.to_datetime(out["Start_Time"])
    out["day_of_year"] = dt.dt.dayofyear.astype(int)
    return out[INTAKE_COLUMNS].copy()


def train_and_select_models(data_path: Path = DEFAULT_CLEANED_PATH) -> dict[str, Any]:
    if not data_path.exists():
        raise FileNotFoundError(f"Cleaned US Accidents dataset not found at {data_path}")

    df = pd.read_csv(data_path, low_memory=False)
    df["Severity"] = df["Severity"].astype(int)

    train_df, val_df, test_df = chronological_split(df, train_frac=0.70, val_frac=0.15)

    X_train = _prepare_intake_frame(train_df)
    y_train = train_df["Severity"].to_numpy(dtype=int)

    X_val = _prepare_intake_frame(val_df)
    y_val = val_df["Severity"].to_numpy(dtype=int)

    X_test = _prepare_intake_frame(test_df)
    y_test = test_df["Severity"].to_numpy(dtype=int)

    tscv = TimeSeriesSplit(n_splits=3)
    print(
        f"2-Input Multi-Class Severity (1-4) Split -> Train: {len(X_train):,} | Val: {len(X_val):,} | Test: {len(X_test):,}"
    )

    # 1. Logistic Regression (Multiclass)
    print("\n[1/3] Training Logistic Regression (TimeSeriesSplit CV)...")
    lr_pipe = build_full_pipeline(
        LogisticRegression(max_iter=1000, solver="lbfgs", random_state=42),
        max_categories=55,
    )
    lr_grid = GridSearchCV(
        estimator=lr_pipe,
        param_grid={
            "classifier__C": [0.25, 1.0],
            "classifier__class_weight": ["balanced", None],
        },
        cv=tscv,
        scoring="f1_macro",
        n_jobs=1,
        refit=True,
    )
    lr_grid.fit(X_train, y_train)
    lr_best = lr_grid.best_estimator_

    # 2. Random Forest Classifier (Multiclass)
    print("[2/3] Training Random Forest Classifier (TimeSeriesSplit CV)...")
    rf_pipe = build_full_pipeline(
        RandomForestClassifier(random_state=42, n_jobs=-1),
        max_categories=55,
    )
    rf_grid = GridSearchCV(
        estimator=rf_pipe,
        param_grid={
            "classifier__n_estimators": [120, 160],
            "classifier__max_depth": [14, 22],
            "classifier__min_samples_split": [15],
            "classifier__class_weight": ["balanced_subsample", None],
        },
        cv=tscv,
        scoring="f1_macro",
        n_jobs=1,
        refit=True,
    )
    rf_grid.fit(X_train, y_train)
    rf_best = rf_grid.best_estimator_

    # 3. Decision Tree Classifier (Gini vs. Entropy)
    print("[3/3] Training Decision Tree Classifier (Gini vs. Entropy CV)...")
    dt_criterion_results: dict[str, dict[str, Any]] = {}
    dt_candidates: list[tuple[str, GridSearchCV]] = []
    for criterion in ["gini", "entropy"]:
        dt_pipe = build_full_pipeline(
            DecisionTreeClassifier(criterion=criterion, random_state=42),
            max_categories=55,
        )
        dt_grid = GridSearchCV(
            estimator=dt_pipe,
            param_grid={
                "classifier__max_depth": [10, 16],
                "classifier__min_samples_split": [25, 60],
                "classifier__class_weight": ["balanced", None],
            },
            cv=tscv,
            scoring="f1_macro",
            n_jobs=1,
            refit=True,
        )
        dt_grid.fit(X_train, y_train)
        est = dt_grid.best_estimator_
        val_pred = est.predict(X_val)
        val_prob = est.predict_proba(X_val)
        val_metrics = compute_classification_metrics(y_val, val_pred, val_prob)
        dt_criterion_results[criterion] = {
            "best_params": {k.replace("classifier__", ""): v for k, v in dt_grid.best_params_.items()},
            "cv_f1_score": round(float(dt_grid.best_score_), 4),
            "validation_metrics": val_metrics,
        }
        dt_candidates.append((criterion, dt_grid))

    best_dt_criterion, best_dt_grid = max(
        dt_candidates,
        key=lambda item: dt_criterion_results[item[0]]["validation_metrics"]["selection_score"],
    )
    dt_best = best_dt_grid.best_estimator_

    model_specs = [
        {
            "key": "logistic_regression",
            "name": "Logistic Regression",
            "estimator": lr_best,
            "cv_f1_score": round(float(lr_grid.best_score_), 4),
            "best_params": {k.replace("classifier__", ""): v for k, v in lr_grid.best_params_.items()},
            "filename": "logistic_regression.pkl",
        },
        {
            "key": "random_forest",
            "name": "Random Forest Classifier",
            "estimator": rf_best,
            "cv_f1_score": round(float(rf_grid.best_score_), 4),
            "best_params": {k.replace("classifier__", ""): v for k, v in rf_grid.best_params_.items()},
            "filename": "random_forest.pkl",
        },
        {
            "key": "decision_tree",
            "name": "Decision Tree Classifier",
            "estimator": dt_best,
            "cv_f1_score": round(float(best_dt_grid.best_score_), 4),
            "best_params": {
                "criterion": best_dt_criterion,
                **{k.replace("classifier__", ""): v for k, v in best_dt_grid.best_params_.items()},
            },
            "filename": "decision_tree.pkl",
        },
    ]

    comparison_rows = []
    models_report: dict[str, Any] = {}

    for spec in model_specs:
        est = spec["estimator"]
        val_pred = est.predict(X_val)
        val_prob = est.predict_proba(X_val)
        val_metrics = compute_classification_metrics(y_val, val_pred, val_prob)

        test_pred = est.predict(X_test)
        test_prob = est.predict_proba(X_test)
        test_metrics = compute_classification_metrics(y_test, test_pred, test_prob)

        _save_pickle(est, MODELS_DIR / spec["filename"])

        models_report[spec["key"]] = {
            "key": spec["key"],
            "name": spec["name"],
            "model_file": spec["filename"],
            "best_params": spec["best_params"],
            "cv_f1_score": spec["cv_f1_score"],
            "validation_metrics": val_metrics,
            "test_metrics": test_metrics,
        }

        comparison_rows.append(
            {
                "model_key": spec["key"],
                "model_name": spec["name"],
                "cv_f1_macro": spec["cv_f1_score"],
                "val_accuracy": val_metrics["accuracy"],
                "val_precision": val_metrics["precision"],
                "val_recall": val_metrics["recall"],
                "val_f1": val_metrics["f1_score"],
                "val_f1_macro": val_metrics["f1_macro"],
                "val_roc_auc": val_metrics["roc_auc"],
                "val_ece_severe": val_metrics["ece_severe"],
                "val_selection_score": val_metrics["selection_score"],
                "test_accuracy": test_metrics["accuracy"],
                "test_f1": test_metrics["f1_score"],
                "test_f1_macro": test_metrics["f1_macro"],
                "test_roc_auc": test_metrics["roc_auc"],
                "test_ece_severe": test_metrics["ece_severe"],
                "selected_best": False,
            }
        )

    best_spec = max(
        model_specs,
        key=lambda s: (
            models_report[s["key"]]["validation_metrics"]["selection_score"],
            models_report[s["key"]]["validation_metrics"]["roc_auc"],
        ),
    )
    best_key = best_spec["key"]
    best_estimator = best_spec["estimator"]
    best_val = models_report[best_key]["validation_metrics"]
    best_test = models_report[best_key]["test_metrics"]

    for row in comparison_rows:
        row["selected_best"] = row["model_key"] == best_key
        models_report[row["model_key"]]["is_best_model"] = row["selected_best"]

    # Fit & verify Sigmoid probability calibrator on Validation split, verified on Untouched Test
    calibrator = CalibratedClassifierCV(FrozenEstimator(best_estimator), method="sigmoid")
    calibrator.fit(X_val, y_val)
    cal_test_prob = calibrator.predict_proba(X_test)
    cal_test_pred = calibrator.predict(X_test)
    cal_test_metrics = compute_classification_metrics(y_test, cal_test_pred, cal_test_prob)

    calibration_verified = bool(
        cal_test_metrics["ece_severe"] <= best_test["ece_severe"]
        and cal_test_metrics["brier_score_severe"] <= best_test["brier_score_severe"]
        and cal_test_metrics["ece_severe"] <= 0.06
    )

    _save_pickle(best_estimator, MODELS_DIR / "best_model.pkl")
    _save_pickle(calibrator, MODELS_DIR / "calibrated_model.pkl")

    rf_importance = extract_rf_feature_importance(rf_best)
    lr_coefficients = extract_lr_coefficients(lr_best)
    empirical_risk = compute_empirical_risk_factors(df)

    model_version = f"us-2input-sev4-v2.0-{datetime.now(timezone.utc).strftime('%Y%m%d')}"
    best_metadata = {
        "dataset": "US Accidents (sobhanmoosavi/us-accidents)",
        "best_model_key": best_key,
        "best_model_name": best_spec["name"],
        "model_version": model_version,
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_schema": "2-Input (Place -> geocoded lat/lng/state/timezone + Date/Time)",
        "prediction_type": "Multi-class Accident Severity (1, 2, 3, 4)",
        "calibration": {
            "method": "Sigmoid (Platt Scaling via CalibratedClassifierCV on Validation Split)",
            "verified_on_untouched_test": calibration_verified,
            "uncalibrated_test_ece_severe": best_test["ece_severe"],
            "uncalibrated_test_brier_severe": best_test["brier_score_severe"],
            "calibrated_test_ece_severe": cal_test_metrics["ece_severe"],
            "calibrated_test_brier_severe": cal_test_metrics["brier_score_severe"],
            "calibrated_test_log_loss": cal_test_metrics["log_loss"],
        },
        "selection_criterion": {
            "formula": "0.35*F1_macro + 0.30*ROC_AUC_OvR + 0.25*F1_weighted + 0.10*Accuracy",
            "weights": SELECTION_WEIGHTS,
            "selected_on": "Chronological Validation Split (15%)",
            "rationale": (
                "Balances multi-class Severity (1-4) macro F1, One-vs-Rest ROC-AUC discrimination, "
                "and weighted F1 without relying on unverified post-crash or missing weather inputs."
            ),
        },
        "best_params": best_spec["best_params"],
        "validation_metrics": best_val,
        "test_metrics": best_test,
        "calibrated_test_metrics": cal_test_metrics,
        "intake_columns": INTAKE_COLUMNS,
        "split_summary": {
            "train_rows": int(len(train_df)),
            "validation_rows": int(len(val_df)),
            "test_rows": int(len(test_df)),
            "train_date_range": [str(train_df["Start_Time"].min()), str(train_df["Start_Time"].max())],
            "validation_date_range": [str(val_df["Start_Time"].min()), str(val_df["Start_Time"].max())],
            "test_date_range": [str(test_df["Start_Time"].min()), str(test_df["Start_Time"].max())],
        },
        "target_definition": "Multi-class Severity in {1, 2, 3, 4} (1=Minor, 2=Moderate, 3=Major Traffic Impact, 4=Severe)",
    }

    full_metrics_bundle = {
        "dataset": "US Accidents (sobhanmoosavi/us-accidents)",
        "best_model_key": best_key,
        "best_model_name": best_spec["name"],
        "model_version": model_version,
        "calibration": best_metadata["calibration"],
        "selection_criterion": best_metadata["selection_criterion"],
        "split_summary": best_metadata["split_summary"],
        "models": models_report,
        "decision_tree_criterion_comparison": dt_criterion_results,
        "feature_analysis": {
            "random_forest_importance": rf_importance,
            "logistic_regression_coefficients": lr_coefficients,
            "empirical_risk_factors": empirical_risk,
        },
    }

    _save_pickle(full_metrics_bundle, MODELS_DIR / "model_metrics.pkl")
    with open(MODELS_DIR / "best_model_metadata.json", "w", encoding="utf-8") as f:
        json.dump(best_metadata, f, indent=2)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    comparison_df = pd.DataFrame(comparison_rows).sort_values("val_selection_score", ascending=False)
    comparison_df.to_csv(REPORTS_DIR / "model_comparison.csv", index=False)

    print("\n=== 2-INPUT MULTI-CLASS SEVERITY (1-4) MODEL COMPARISON ===")
    print(
        comparison_df[
            [
                "model_name",
                "val_accuracy",
                "val_f1_macro",
                "val_f1",
                "val_roc_auc",
                "val_selection_score",
                "selected_best",
            ]
        ].to_string(index=False)
    )
    print(f"\nSelected Best Model: {best_spec['name']} ({best_key})")
    print(
        f"Calibration Verification (Untouched Test): "
        f"Uncal ECE={best_test['ece_severe']} -> Cal ECE={cal_test_metrics['ece_severe']}, "
        f"Uncal Brier={best_test['brier_score_severe']} -> Cal Brier={cal_test_metrics['brier_score_severe']}, "
        f"Verified={calibration_verified}"
    )
    return full_metrics_bundle


if __name__ == "__main__":
    train_and_select_models()
