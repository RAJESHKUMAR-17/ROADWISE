"""
Feature Importance & Risk Factor Analysis for the 2-input (Location + Date/Time)
multi-class US Accidents Severity (1-4) pipeline.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.pipeline import Pipeline


def _map_transformed_feature_to_group(feature_name: str) -> str:
    clean = feature_name.split("__", 1)[-1]
    if clean.startswith("State_"):
        return "US State"
    if clean.startswith("Timezone_"):
        return "US Timezone"
    if clean in {"Start_Lat", "Start_Lng"}:
        return "Geographic Coordinates (Lat/Lng)"
    if clean in {"grid_train_density", "fine_grid_train_density"}:
        return "Spatial Crash Corridor Density"
    if clean in {"state_train_share", "county_train_share", "city_train_share"}:
        return "Regional Location Exposure"
    if clean in {"is_daylight", "solar_elevation_deg"}:
        return "Solar Daylight Geometry"
    if clean in {"start_hour", "is_rush_hour", "is_late_night", "hour_sin", "hour_cos"}:
        return "Time of Day / Rush Hour"
    if clean in {"start_dayofweek", "is_weekend", "dow_sin", "dow_cos"}:
        return "Day of Week"
    if clean in {"start_month", "start_quarter", "day_of_year", "month_sin", "month_cos"}:
        return "Month / Seasonality"
    return clean


def extract_rf_feature_importance(rf_pipeline: Pipeline) -> dict[str, Any]:
    preprocessor = rf_pipeline.named_steps["preprocessor"]
    clf = rf_pipeline.named_steps["classifier"]

    feature_names = list(preprocessor.get_feature_names_out())
    importances = np.asarray(clf.feature_importances_, dtype=float)

    rows = []
    grouped: dict[str, float] = {}
    for raw_name, imp in zip(feature_names, importances):
        clean_name = raw_name.split("__", 1)[-1]
        group = _map_transformed_feature_to_group(raw_name)
        grouped[group] = grouped.get(group, 0.0) + float(imp)
        rows.append(
            {
                "feature": clean_name,
                "group": group,
                "importance": round(float(imp), 6),
            }
        )

    rows.sort(key=lambda x: x["importance"], reverse=True)
    grouped_list = [
        {"factor": k, "importance": round(v, 4), "importance_pct": round(v * 100.0, 2)}
        for k, v in sorted(grouped.items(), key=lambda kv: kv[1], reverse=True)
    ]
    return {
        "grouped_importance": grouped_list,
        "top_encoded_features": rows[:20],
    }


def extract_lr_coefficients(lr_pipeline: Pipeline) -> dict[str, Any]:
    """Extract multi-class Logistic Regression coefficients for Severe classes (Severity 3 & 4)."""
    preprocessor = lr_pipeline.named_steps["preprocessor"]
    clf = lr_pipeline.named_steps["classifier"]

    feature_names = [n.split("__", 1)[-1] for n in preprocessor.get_feature_names_out()]
    classes = list(clf.classes_)
    # Combine Severity 3 & 4 log-odds contrast vs. Severity 1 & 2
    idx_high = [i for i, c in enumerate(classes) if int(c) >= 3]
    idx_low = [i for i, c in enumerate(classes) if int(c) <= 2]
    coefs_high = np.mean(clf.coef_[idx_high], axis=0) - np.mean(clf.coef_[idx_low], axis=0)

    items = [
        {
            "feature": name,
            "group": _map_transformed_feature_to_group(name),
            "coefficient": round(float(coef), 4),
            "odds_ratio": round(float(np.exp(np.clip(coef, -10.0, 10.0))), 4),
        }
        for name, coef in zip(feature_names, coefs_high)
    ]
    positive = sorted([x for x in items if x["coefficient"] > 0], key=lambda x: x["coefficient"], reverse=True)[:12]
    negative = sorted([x for x in items if x["coefficient"] < 0], key=lambda x: x["coefficient"])[:12]

    return {
        "severity_increasing_factors": positive,
        "severity_mitigating_factors": negative,
    }


def compute_empirical_risk_factors(df: pd.DataFrame) -> dict[str, Any]:
    """Compute descriptive US Accidents severity statistics by State, Time, and Lighting."""
    df = df.copy()
    if "HIGH_SEVERITY" not in df.columns:
        df["HIGH_SEVERITY"] = (df["Severity"] >= 3).astype(int)

    def _agg_dim(col: str, min_count: int = 30, limit: int = 25) -> list[dict[str, Any]]:
        grp = (
            df.groupby(col, dropna=False)
            .agg(
                accident_count=("HIGH_SEVERITY", "count"),
                high_severity_count=("HIGH_SEVERITY", "sum"),
                high_severity_rate=("HIGH_SEVERITY", "mean"),
                mean_severity=("Severity", "mean"),
                median_duration_min=("duration_minutes", "median"),
            )
            .reset_index()
        )
        grp = grp[grp["accident_count"] >= min_count].sort_values(
            ["high_severity_rate", "accident_count"], ascending=[False, False]
        )
        records = []
        for _, row in grp.head(limit).iterrows():
            med_dur = row["median_duration_min"]
            records.append(
                {
                    "category": str(row[col]),
                    "accident_count": int(row["accident_count"]),
                    "high_severity_count": int(row["high_severity_count"]),
                    "high_severity_rate": round(float(row["high_severity_rate"]), 4),
                    "high_severity_pct": round(float(row["high_severity_rate"]) * 100.0, 2),
                    "mean_severity": round(float(row["mean_severity"]), 2),
                    "median_duration_minutes": round(float(med_dur), 1) if pd.notna(med_dur) else None,
                }
            )
        return records

    return {
        "by_state": _agg_dim("State", min_count=50, limit=30),
        "by_lighting": _agg_dim("Sunrise_Sunset", min_count=10, limit=5),
        "by_day_of_week": _agg_dim("start_day_name", min_count=10, limit=7),
        "by_month": _agg_dim("start_month", min_count=10, limit=12),
        "by_hour": _agg_dim("start_hour", min_count=10, limit=24),
        "limitations": [
            "This model estimates historical-data-based crash severity risk purely from Place and Date/Time; it is NOT a live traffic or real-time crash detector.",
            "Live weather, driver behavior, vehicle speed, and temporary work-zone status are unknown from Place and Date/Time alone.",
            "Spatial grid density and state/county priors reflect historical reporting coverage in US Accidents telemetry rather than causal road defect rates.",
            "Probability calibration is verified empirically on held-out chronological data using Brier score and Expected Calibration Error (ECE).",
        ],
    }
