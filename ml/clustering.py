"""
Stage 4B: US Accidents K-Means Clustering & Operational Risk Profile Discovery.

Segments US traffic accidents across location, weather conditions, time of day,
and road infrastructure flags to reveal recurring risk profiles for Traffic Police
and Emergency Services.

Outputs:
    models/clustering_model.pkl
    models/cluster_summary.json
    reports/cluster_analysis.csv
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
from sklearn.cluster import KMeans
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.metrics import davies_bouldin_score, silhouette_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.data_pipeline import DEFAULT_CLEANED_PATH  # noqa: E402
from ml.transformers import ROAD_FEATURE_COLS  # noqa: E402

MODELS_DIR = PROJECT_ROOT / "models"
REPORTS_DIR = PROJECT_ROOT / "reports"

CLUSTER_NUMERIC_COLS = [
    "Start_Lat",
    "Start_Lng",
    "start_hour",
    "is_weekend",
    "is_night",
    "is_rush_hour",
    "Temperature(F)",
    "Humidity(%)",
    "Visibility(mi)",
    "Wind_Speed(mph)",
    "Precipitation(in)",
    "road_feature_count",
    "Junction",
    "Traffic_Signal",
    "Crossing",
    "Stop",
]

CLUSTER_CATEGORICAL_COLS = [
    "State",
    "Timezone",
    "Weather_Group",
    "Sunrise_Sunset",
]

CLUSTER_INPUT_COLS = CLUSTER_NUMERIC_COLS + CLUSTER_CATEGORICAL_COLS


def build_clustering_preprocessor() -> ColumnTransformer:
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
                    max_categories=20,
                    sparse_output=False,
                ),
            ),
        ]
    )
    return ColumnTransformer(
        transformers=[
            ("num", numeric_pipe, CLUSTER_NUMERIC_COLS),
            ("cat", categorical_pipe, CLUSTER_CATEGORICAL_COLS),
        ],
        remainder="drop",
    )


def _derive_profile_label(
    high_sev_rate: float,
    baseline_rate: float,
    volume_share: float,
    night_pct: float,
    avg_vis: float,
    junction_pct: float,
    signal_pct: float,
    top_state: str,
    top_weather: str,
) -> tuple[str, str, str]:
    ratio = high_sev_rate / max(baseline_rate, 1e-6)

    if ratio >= 1.25:
        risk_tier = "HIGH RISK"
        if junction_pct >= 12.0:
            name = f"High-Severity Highway & Junction Corridors ({top_state})"
        elif avg_vis < 6.0 or top_weather not in {"Clear", "Cloudy"}:
            name = f"High-Severity Adverse Weather Zones ({top_weather})"
        elif night_pct >= 50.0:
            name = f"Nighttime High-Impact Arterial Cluster ({top_state})"
        else:
            name = f"Severe Traffic Delay Hotspots ({top_state})"
    elif ratio >= 0.85:
        risk_tier = "MEDIUM RISK"
        if avg_vis < 7.0:
            name = f"Low-Visibility / Weather-Sensitive Corridors ({top_weather})"
        elif night_pct >= 60.0:
            name = f"Nighttime Moderate-Risk Corridors ({top_state})"
        else:
            name = f"Mixed-Traffic Regional Corridors ({top_state})"
    else:
        risk_tier = "LOW RISK"
        if signal_pct >= 30.0:
            name = f"Signalized Urban Intersection Accidents ({top_state})"
        else:
            name = f"Routine Daytime Minor Incidents ({top_state})"

    description = (
        f"Represents {volume_share * 100:.1f}% of US accidents with a {high_sev_rate * 100:.1f}% "
        f"high-severity rate (baseline: {baseline_rate * 100:.1f}%). Night share: {night_pct:.1f}%, "
        f"Junction share: {junction_pct:.1f}%, Traffic Signal share: {signal_pct:.1f}%, "
        f"led by {top_state} under {top_weather} conditions."
    )
    return name, risk_tier, description


def run_clustering(
    data_path: Path = DEFAULT_CLEANED_PATH,
    k_range: tuple[int, int] = (2, 8),
    eval_sample_size: int = 10_000,
) -> dict[str, Any]:
    if not data_path.exists():
        raise FileNotFoundError(f"Cleaned US Accidents dataset not found at {data_path}")

    df = pd.read_csv(data_path, low_memory=False)
    X_raw = df[CLUSTER_INPUT_COLS].copy()

    preprocessor = build_clustering_preprocessor()
    X_transformed = preprocessor.fit_transform(X_raw)

    rng = np.random.RandomState(42)
    sample_n = min(eval_sample_size, len(X_transformed))
    sample_idx = rng.choice(len(X_transformed), size=sample_n, replace=False)
    X_sample = X_transformed[sample_idx]

    k_evaluations: list[dict[str, Any]] = []
    print("Evaluating US Accidents K-Means for k =", list(range(k_range[0], k_range[1] + 1)))

    for k in range(k_range[0], k_range[1] + 1):
        km = KMeans(n_clusters=k, n_init=10, max_iter=300, random_state=42)
        km.fit(X_transformed)
        sample_labels = km.predict(X_sample)
        sil = float(silhouette_score(X_sample, sample_labels))
        dbi = float(davies_bouldin_score(X_sample, sample_labels))
        k_evaluations.append(
            {
                "k": int(k),
                "inertia": round(float(km.inertia_), 2),
                "silhouette_score": round(sil, 4),
                "davies_bouldin_index": round(dbi, 4),
            }
        )
        print(f"  k={k}: inertia={km.inertia_:,.1f} | silhouette={sil:.4f} | dbi={dbi:.4f}")

    candidates = [r for r in k_evaluations if r["k"] >= 4] or k_evaluations
    best_eval = max(candidates, key=lambda r: (r["silhouette_score"] - 0.08 * r["davies_bouldin_index"]))
    best_k = int(best_eval["k"])
    print(f"\nSelected optimal k={best_k} (Silhouette={best_eval['silhouette_score']}, DBI={best_eval['davies_bouldin_index']})")

    final_pipeline = Pipeline(
        steps=[
            ("preprocessor", build_clustering_preprocessor()),
            ("kmeans", KMeans(n_clusters=best_k, n_init=15, max_iter=300, random_state=42)),
        ]
    )
    cluster_labels = final_pipeline.fit_predict(X_raw)

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    with open(MODELS_DIR / "clustering_model.pkl", "wb") as f:
        pickle.dump(final_pipeline, f, protocol=pickle.HIGHEST_PROTOCOL)

    df_c = df.copy()
    df_c["cluster_id"] = cluster_labels

    baseline_rate = float(df_c["HIGH_SEVERITY"].mean())
    total_rows = len(df_c)

    cluster_profiles: list[dict[str, Any]] = []
    for cid in range(best_k):
        sub = df_c[df_c["cluster_id"] == cid]
        cnt = int(len(sub))
        share = cnt / total_rows
        hs_cnt = int(sub["HIGH_SEVERITY"].sum())
        hs_rate = float(sub["HIGH_SEVERITY"].mean())
        med_dur = sub["duration_minutes"].median()
        night_pct = float(sub["is_night"].mean()) * 100.0
        weekend_pct = float(sub["is_weekend"].mean()) * 100.0
        avg_hr = float(sub["start_hour"].mean())
        avg_vis = float(sub["Visibility(mi)"].median()) if sub["Visibility(mi)"].notna().any() else 10.0
        avg_temp = float(sub["Temperature(F)"].median()) if sub["Temperature(F)"].notna().any() else 60.0
        junction_pct = float(sub["Junction"].mean()) * 100.0
        signal_pct = float(sub["Traffic_Signal"].mean()) * 100.0
        c_lat = float(sub["Start_Lat"].mean())
        c_lng = float(sub["Start_Lng"].mean())

        top_states = [{"name": str(k), "count": int(v)} for k, v in sub["State"].value_counts().head(4).items()]
        top_weathers = [{"name": str(k), "count": int(v)} for k, v in sub["Weather_Group"].value_counts().head(4).items()]
        top_cities = [{"name": str(k), "count": int(v)} for k, v in sub["City"].value_counts().head(3).items()]

        top_state = top_states[0]["name"] if top_states else "US"
        top_weather = top_weathers[0]["name"] if top_weathers else "Clear"

        profile_name, risk_tier, description = _derive_profile_label(
            high_sev_rate=hs_rate,
            baseline_rate=baseline_rate,
            volume_share=share,
            night_pct=night_pct,
            avg_vis=avg_vis,
            junction_pct=junction_pct,
            signal_pct=signal_pct,
            top_state=top_state,
            top_weather=top_weather,
        )

        cluster_profiles.append(
            {
                "cluster_id": int(cid),
                "profile_name": profile_name,
                "risk_tier": risk_tier,
                "description": description,
                "accident_count": cnt,
                "volume_pct": round(share * 100.0, 2),
                "high_severity_count": hs_cnt,
                "high_severity_rate": round(hs_rate, 4),
                "high_severity_pct": round(hs_rate * 100.0, 2),
                "median_duration_minutes": round(float(med_dur), 1) if pd.notna(med_dur) else None,
                "median_visibility_mi": round(avg_vis, 1),
                "median_temp_f": round(avg_temp, 1),
                "junction_pct": round(junction_pct, 2),
                "traffic_signal_pct": round(signal_pct, 2),
                "weekend_pct": round(weekend_pct, 2),
                "night_pct": round(night_pct, 2),
                "avg_start_hour": round(avg_hr, 2),
                "centroid_lat": round(c_lat, 5),
                "centroid_lng": round(c_lng, 5),
                "top_state": top_state,
                "top_weather": top_weather,
                "top_city": top_cities[0]["name"] if top_cities else "Mixed",
                "top_states": top_states,
                "top_weathers": top_weathers,
                "top_cities": top_cities,
            }
        )

    cluster_profiles_sorted = sorted(cluster_profiles, key=lambda c: c["high_severity_rate"], reverse=True)

    summary_bundle = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": "US Accidents (sobhanmoosavi/us-accidents)",
        "n_clusters": best_k,
        "silhouette_score": best_eval["silhouette_score"],
        "davies_bouldin_index": best_eval["davies_bouldin_index"],
        "inertia": best_eval["inertia"],
        "total_records_clustered": int(total_rows),
        "national_baseline_high_severity_pct": round(baseline_rate * 100.0, 2),
        "features_used": {
            "numerical": CLUSTER_NUMERIC_COLS,
            "categorical": CLUSTER_CATEGORICAL_COLS,
        },
        "k_evaluation_curve": k_evaluations,
        "cluster_profiles": cluster_profiles_sorted,
    }

    with open(MODELS_DIR / "cluster_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary_bundle, f, indent=2)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    csv_rows = [
        {
            "cluster_id": c["cluster_id"],
            "profile_name": c["profile_name"],
            "risk_tier": c["risk_tier"],
            "accident_count": c["accident_count"],
            "volume_pct": c["volume_pct"],
            "high_severity_count": c["high_severity_count"],
            "high_severity_pct": c["high_severity_pct"],
            "median_duration_minutes": c["median_duration_minutes"],
            "junction_pct": c["junction_pct"],
            "traffic_signal_pct": c["traffic_signal_pct"],
            "top_state": c["top_state"],
            "top_weather": c["top_weather"],
            "centroid_lat": c["centroid_lat"],
            "centroid_lng": c["centroid_lng"],
        }
        for c in cluster_profiles_sorted
    ]
    pd.DataFrame(csv_rows).to_csv(REPORTS_DIR / "cluster_analysis.csv", index=False)

    print("\n=== US ACCIDENTS CLUSTER PROFILES ===")
    print(
        pd.DataFrame(csv_rows)[
            ["cluster_id", "risk_tier", "accident_count", "high_severity_pct", "top_state", "top_weather", "profile_name"]
        ].to_string(index=False)
    )
    return summary_bundle


if __name__ == "__main__":
    run_clustering()
