"""
Model Evaluation & Comparison endpoints:
    GET /api/reports
    GET /api/model-comparison
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models_db import ModelMetric, User
from backend.services.auth import require_role
from backend.state import state

router = APIRouter(prefix="/api", tags=["Model Reports"])


@router.get("/reports")
def get_reports(
    _current_user: User = Depends(require_role("traffic_police", "emergency_services", "administrator")),
) -> dict[str, Any]:
    """Return full 2-input multi-class model evaluation metrics, calibration, and feature analysis."""
    if not state.model_metrics:
        raise HTTPException(
            status_code=503, detail="Model evaluation metrics (model_metrics.pkl) not loaded."
        )
    return {
        "task_type": state.model_metrics.get("task_type"),
        "classes": state.model_metrics.get("classes", [1, 2, 3, 4]),
        "best_model_key": state.model_metrics.get("best_model_key"),
        "best_model_name": state.model_metrics.get("best_model_name"),
        "model_version": state.model_metrics.get("model_version"),
        "selection_criterion": state.model_metrics.get("selection_criterion"),
        "split_summary": state.model_metrics.get("split_summary"),
        "models": state.model_metrics.get("models"),
        "decision_tree_criterion_comparison": state.model_metrics.get(
            "decision_tree_criterion_comparison"
        ),
        "calibration": state.model_metrics.get("calibration"),
        "feature_analysis": state.model_metrics.get("feature_analysis"),
    }


@router.get("/model-comparison")
def get_model_comparison(
    _current_user: User = Depends(require_role("traffic_police", "emergency_services", "administrator")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return structured comparison of all three multi-class classifiers from MySQL."""
    rows = db.query(ModelMetric).order_by(ModelMetric.val_selection_score.desc()).all()
    if not rows:
        raise HTTPException(status_code=503, detail="No model metrics found in database.")

    comparison = []
    for r in rows:
        cm_data = json.loads(r.confusion_matrix_json) if r.confusion_matrix_json else {}
        comparison.append(
            {
                "model_key": r.model_key,
                "model_name": r.model_name,
                "model_version": r.model_version,
                "is_best_model": r.is_best_model,
                "cv_f1_score": r.cv_f1_score,
                "validation": {
                    "accuracy": r.val_accuracy,
                    "precision": r.val_precision,
                    "recall": r.val_recall,
                    "f1_score": r.val_f1_score,
                    "f1_macro": r.val_f1_macro,
                    "roc_auc": r.val_roc_auc,
                    "selection_score": r.val_selection_score,
                    "confusion_matrix": cm_data.get("validation"),
                },
                "test": {
                    "accuracy": r.test_accuracy,
                    "precision": r.test_precision,
                    "recall": r.test_recall,
                    "f1_score": r.test_f1_score,
                    "f1_macro": r.test_f1_macro,
                    "roc_auc": r.test_roc_auc,
                    "confusion_matrix": cm_data.get("test"),
                },
                "calibration": json.loads(r.calibration_json) if r.calibration_json else {},
                "best_params": json.loads(r.best_params_json) if r.best_params_json else {},
            }
        )

    return {
        "best_model_key": state.best_model_metadata.get("best_model_key"),
        "best_model_name": state.best_model_metadata.get("best_model_name"),
        "selection_criterion": state.best_model_metadata.get("selection_criterion"),
        "calibration": state.best_model_metadata.get("calibration"),
        "models": comparison,
    }
