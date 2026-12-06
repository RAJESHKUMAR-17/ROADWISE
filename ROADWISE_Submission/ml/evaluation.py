"""
Multi-class (Severity 1-4) classification evaluation metrics, probability
calibration verification (Brier score & Expected Calibration Error), and
documented model selection scoring.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    log_loss,
    precision_score,
    recall_score,
    roc_auc_score,
)

SEVERITY_LABELS = [1, 2, 3, 4]

SELECTION_WEIGHTS = {
    "f1_macro": 0.35,
    "roc_auc_ovr": 0.30,
    "f1_weighted": 0.25,
    "accuracy": 0.10,
}


def compute_ece(y_true_bin: np.ndarray, y_prob_bin: np.ndarray, n_bins: int = 10) -> float:
    """Compute Expected Calibration Error (ECE) on binary or severe-event probabilities."""
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = max(len(y_true_bin), 1)
    for lo, hi in zip(bins[:-1], bins[1:]):
        if hi == 1.0:
            mask = (y_prob_bin >= lo) & (y_prob_bin <= hi)
        else:
            mask = (y_prob_bin >= lo) & (y_prob_bin < hi)
        if np.any(mask):
            acc_bin = float(np.mean(y_true_bin[mask]))
            conf_bin = float(np.mean(y_prob_bin[mask]))
            ece += (float(np.sum(mask)) / n) * abs(acc_bin - conf_bin)
    return round(float(ece), 4)


def compute_classification_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_prob_matrix: np.ndarray | None = None,
) -> dict[str, Any]:
    """
    Compute comprehensive multi-class Severity (1, 2, 3, 4) metrics plus
    calibration metrics (Brier score, Log Loss, ECE on Severity >= 3 risk).
    """
    acc = float(accuracy_score(y_true, y_pred))
    precision_macro = float(precision_score(y_true, y_pred, labels=SEVERITY_LABELS, average="macro", zero_division=0))
    recall_macro = float(recall_score(y_true, y_pred, labels=SEVERITY_LABELS, average="macro", zero_division=0))
    f1_macro = float(f1_score(y_true, y_pred, labels=SEVERITY_LABELS, average="macro", zero_division=0))
    f1_weighted = float(f1_score(y_true, y_pred, labels=SEVERITY_LABELS, average="weighted", zero_division=0))
    precision_weighted = float(precision_score(y_true, y_pred, labels=SEVERITY_LABELS, average="weighted", zero_division=0))
    recall_weighted = float(recall_score(y_true, y_pred, labels=SEVERITY_LABELS, average="weighted", zero_division=0))

    per_class_f1 = f1_score(y_true, y_pred, labels=SEVERITY_LABELS, average=None, zero_division=0)
    per_class_recall = recall_score(y_true, y_pred, labels=SEVERITY_LABELS, average=None, zero_division=0)
    per_class_prec = precision_score(y_true, y_pred, labels=SEVERITY_LABELS, average=None, zero_division=0)

    roc_auc_ovr = 0.0
    ll = 0.0
    brier_severe = 0.0
    ece_severe = 0.0
    if y_prob_matrix is not None and y_prob_matrix.shape[1] == 4:
        try:
            roc_auc_ovr = float(
                roc_auc_score(
                    y_true, y_prob_matrix, labels=SEVERITY_LABELS, multi_class="ovr", average="weighted"
                )
            )
            ll = float(log_loss(y_true, y_prob_matrix, labels=SEVERITY_LABELS))
        except Exception:
            roc_auc_ovr = 0.0
            ll = 0.0

        y_severe_true = (y_true >= 3).astype(int)
        y_severe_prob = np.clip(y_prob_matrix[:, 2] + y_prob_matrix[:, 3], 0.0, 1.0)
        brier_severe = float(brier_score_loss(y_severe_true, y_severe_prob))
        ece_severe = compute_ece(y_severe_true, y_severe_prob)

    cm = confusion_matrix(y_true, y_pred, labels=SEVERITY_LABELS)
    selection_score = (
        SELECTION_WEIGHTS["f1_macro"] * f1_macro
        + SELECTION_WEIGHTS["roc_auc_ovr"] * roc_auc_ovr
        + SELECTION_WEIGHTS["f1_weighted"] * f1_weighted
        + SELECTION_WEIGHTS["accuracy"] * acc
    )

    return {
        "accuracy": round(acc, 4),
        "precision": round(precision_weighted, 4),
        "recall": round(recall_weighted, 4),
        "f1_score": round(f1_weighted, 4),
        "precision_macro": round(precision_macro, 4),
        "recall_macro": round(recall_macro, 4),
        "f1_macro": round(f1_macro, 4),
        "roc_auc": round(roc_auc_ovr, 4),
        "log_loss": round(ll, 4),
        "brier_score_severe": round(brier_severe, 4),
        "ece_severe": round(ece_severe, 4),
        "selection_score": round(float(selection_score), 4),
        "per_class": {
            str(sev): {
                "precision": round(float(per_class_prec[i]), 4),
                "recall": round(float(per_class_recall[i]), 4),
                "f1_score": round(float(per_class_f1[i]), 4),
                "support": int(np.sum(y_true == sev)),
            }
            for i, sev in enumerate(SEVERITY_LABELS)
        },
        "confusion_matrix": {
            "matrix": cm.tolist(),
            "labels": ["Severity 1", "Severity 2", "Severity 3", "Severity 4"],
        },
        "support": {
            "total": int(len(y_true)),
            "classes": {str(s): int(np.sum(y_true == s)) for s in SEVERITY_LABELS},
        },
    }
