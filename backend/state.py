"""
Application startup state: loads trained 2-input US Accidents ML artifacts
(`best_model.pkl`, `calibrated_model.pkl`, `clustering_model.pkl`,
`model_metrics.pkl`, `best_model_metadata.json`, `cluster_summary.json`),
full-dataset US summary (`D:\\us_accidents_processed\\full_us_summary.json`),
builds local US city/county gazetteer & fast historical spatial lookup,
and syncs MySQL 8.0 (`urban_risk_analytics`).
"""

from __future__ import annotations

import json
import pickle
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.database import (  # noqa: E402
    DATABASE_CONFIG_ERROR,
    Base,
    SessionLocal,
    engine,
    is_database_configured,
)
from backend.models_db import ClusterProfile, ModelMetric  # noqa: E402
from ml.clustering import CLUSTER_INPUT_COLS  # noqa: E402
from ml.data_pipeline import (  # noqa: E402
    AUDIT_REPORT_PATH,
    DEFAULT_CLEANED_PATH,
    FULL_SUMMARY_PATH,
    REPO_SUMMARY_PATH,
)
from ml.transformers import INTAKE_COLUMNS  # noqa: E402

MODELS_DIR = PROJECT_ROOT / "models"
RUNTIME_VIEWS_PATH = PROJECT_ROOT / "data" / "processed" / "runtime_views.json"


@dataclass
class AppState:
    best_model: Any = None
    calibrated_model: Any = None
    clustering_model: Any = None
    model_metrics: dict[str, Any] = field(default_factory=dict)
    best_model_metadata: dict[str, Any] = field(default_factory=dict)
    cluster_summary: dict[str, Any] = field(default_factory=dict)
    pipeline_audit: dict[str, Any] = field(default_factory=dict)
    full_us_summary: dict[str, Any] = field(default_factory=dict)
    hotspots: list[dict[str, Any]] = field(default_factory=list)
    analytics_summary: dict[str, Any] = field(default_factory=dict)
    gazetteer: list[dict[str, Any]] = field(default_factory=list)
    form_options: dict[str, Any] = field(default_factory=dict)
    best_model_metric_id: int | None = None
    dataset_rows_loaded: int = 0
    full_dataset_rows: int = 0
    calibration_verified: bool = False
    errors: list[str] = field(default_factory=list)

    # Vectorized spatial lookup arrays (populated from us_accidents_cleaned.csv)
    _hist_lat_rad: np.ndarray | None = None
    _hist_lng_rad: np.ndarray | None = None
    _hist_severity: np.ndarray | None = None
    _hist_duration: np.ndarray | None = None
    _hist_cluster_id: np.ndarray | None = None
    _hist_state: np.ndarray | None = None

    @property
    def best_model_loaded(self) -> bool:
        return self.best_model is not None

    @property
    def clustering_model_loaded(self) -> bool:
        return self.clustering_model is not None

    @staticmethod
    def build_2input_intake_df(resolved_place: dict[str, Any], temporal: dict[str, Any]) -> pd.DataFrame:
        """Map strictly geocoded US location + parsed local date/time to model INTAKE_COLUMNS."""
        row = {
            "State": str(resolved_place["state"]).upper(),
            "County": str(resolved_place["county"]),
            "City": str(resolved_place["city"]),
            "Timezone": str(resolved_place["timezone"]),
            "Start_Lat": float(resolved_place["lat"]),
            "Start_Lng": float(resolved_place["lng"]),
            "start_hour": int(temporal["start_hour"]),
            "start_dayofweek": int(temporal["start_dayofweek"]),
            "start_month": int(temporal["start_month"]),
            "day_of_year": int(temporal["day_of_year"]),
        }
        return pd.DataFrame([row])[INTAKE_COLUMNS]

    def get_historical_context_near(
        self,
        lat: float,
        lng: float,
        state_code: str,
        radius_km: float = 15.0,
    ) -> tuple[dict[str, Any], int | None]:
        """
        Query historical US Accidents modeling records within `radius_km` (fallback to nearest 100
        if sparse) to return real local severity statistics and the dominant historical K-Means cluster.
        """
        emp_states = (
            self.model_metrics.get("feature_analysis", {})
            .get("empirical_risk_factors", {})
            .get("by_state", [])
        )
        st_match = next(
            (s for s in emp_states if str(s["category"]).upper() == state_code.upper()),
            None,
        )
        baseline_pct = float(
            self.analytics_summary.get("overview", {}).get("modeling_high_severity_pct", 33.4)
        )
        state_severe_pct = (
            float(st_match["high_severity_pct"]) if st_match else baseline_pct
        )

        if self._hist_lat_rad is None or len(self._hist_lat_rad) == 0:
            return (
                {
                    "radius_km": radius_km,
                    "nearby_accident_count": 0,
                    "nearby_high_severity_pct": state_severe_pct,
                    "nearby_median_duration_min": None,
                    "state_high_severity_pct": state_severe_pct,
                    "severity_breakdown": {"1": 0, "2": 0, "3": 0, "4": 0},
                    "summary": (
                        f"State baseline for {state_code}: {state_severe_pct:.1f}% high-severity "
                        "historical share (spatial index unavailable)."
                    ),
                },
                None,
            )

        lat1 = np.radians(float(lat))
        lng1 = np.radians(float(lng))
        dlat = self._hist_lat_rad - lat1
        dlng = self._hist_lng_rad - lng1
        a = np.sin(dlat * 0.5) ** 2 + np.cos(lat1) * np.cos(self._hist_lat_rad) * (np.sin(dlng * 0.5) ** 2)
        dist_km = 6371.0 * 2.0 * np.arcsin(np.minimum(1.0, np.sqrt(a)))

        mask = dist_km <= radius_km
        used_radius = radius_km
        if int(mask.sum()) < 15:
            # Expand to 35 km for rural corridors before falling back to nearest 50 records
            mask35 = dist_km <= 35.0
            if int(mask35.sum()) >= 10:
                mask = mask35
                used_radius = 35.0
            else:
                nearest_idx = np.argsort(dist_km)[:50]
                mask = np.zeros(len(dist_km), dtype=bool)
                mask[nearest_idx] = True
                used_radius = float(round(float(dist_km[nearest_idx].max()), 1))

        sevs = self._hist_severity[mask]
        durs = self._hist_duration[mask]
        cids = self._hist_cluster_id[mask]

        n_nearby = int(len(sevs))
        high_pct = round(float((sevs >= 3).mean()) * 100.0, 2) if n_nearby else state_severe_pct
        valid_durs = durs[~np.isnan(durs)]
        med_dur = round(float(np.median(valid_durs)), 1) if len(valid_durs) > 0 else None

        breakdown = {str(s): int((sevs == s).sum()) for s in (1, 2, 3, 4)}
        dom_cluster: int | None = None
        if len(cids) > 0:
            dom_cluster = int(Counter(cids.tolist()).most_common(1)[0][0])

        summary = (
            f"Within {used_radius:.0f} km of this location, {n_nearby:,} historical modeling records "
            f"averaged {high_pct:.1f}% Severity 3-4 crashes"
            + (f" with {med_dur:.0f} min median clearance time." if med_dur is not None else ".")
        )
        return (
            {
                "radius_km": float(used_radius),
                "nearby_accident_count": n_nearby,
                "nearby_high_severity_pct": high_pct,
                "nearby_median_duration_min": med_dur,
                "state_high_severity_pct": state_severe_pct,
                "severity_breakdown": breakdown,
                "summary": summary,
            },
            dom_cluster,
        )


state = AppState()


def _load_pickle(path: Path) -> Any:
    with open(path, "rb") as f:
        return pickle.load(f)


def _load_json(path: Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _populate_views_from_runtime_cache() -> bool:
    """Fallback loader using packaged pre-aggregated JSON when local D: CSV is absent."""
    if not RUNTIME_VIEWS_PATH.exists():
        return False
    cache = _load_json(RUNTIME_VIEWS_PATH)
    full_ds = state.full_us_summary.get("full_dataset", {})
    mod_ov = cache.get("modeling_overview", {})
    hotspots_list = list(cache.get("hotspots", []))

    state.dataset_rows_loaded = int(cache.get("dataset_rows_loaded", 0))
    state.full_dataset_rows = int(cache.get("full_dataset_rows", full_ds.get("valid_rows", 0)))
    state.gazetteer = list(cache.get("gazetteer", []))
    state.form_options = dict(cache.get("form_options", {}))
    state.hotspots = hotspots_list
    state.analytics_summary = {
        "overview": {
            "full_dataset_rows": int(full_ds.get("total_raw_rows", state.full_dataset_rows)),
            "full_valid_rows": int(full_ds.get("valid_rows", state.full_dataset_rows)),
            "full_high_severity_count": int(full_ds.get("high_severity_count", 0)),
            "full_high_severity_pct": float(full_ds.get("high_severity_pct", 0.0)),
            "modeling_sample_rows": int(mod_ov.get("modeling_sample_rows", state.dataset_rows_loaded)),
            "modeling_high_severity_pct": float(mod_ov.get("modeling_high_severity_pct", 33.35)),
            "median_clearance_minutes": float(mod_ov.get("median_clearance_minutes", 0.0)),
            "unique_states": int(full_ds.get("unique_states", 49)),
            "severity_counts": full_ds.get("severity_counts", {}),
            "total_hotspots": len(hotspots_list),
        },
        "pipeline_audit": state.pipeline_audit,
        "state_breakdown": state.full_us_summary.get("state_breakdown", [])[:20],
        "monthly_trend": state.full_us_summary.get("monthly_trend", [])[-36:],
        "hourly_pattern": state.full_us_summary.get("hourly_pattern", []),
        "weather_breakdown": state.full_us_summary.get("weather_breakdown", [])[:12],
        "road_feature_breakdown": state.full_us_summary.get("road_feature_breakdown", []),
        "regional_exposure": cache.get("regional_exposure", []),
        "state_clearance_stats": cache.get("state_clearance_stats", []),
    }
    return True


def _prepare_dataset_views() -> None:
    """Build US Accidents hotspots, US gazetteer, spatial index, and analytics views."""
    if not DEFAULT_CLEANED_PATH.exists():
        if _populate_views_from_runtime_cache():
            return
        state.errors.append(f"Cleaned US Accidents dataset missing at {DEFAULT_CLEANED_PATH}")
        return

    df = pd.read_csv(DEFAULT_CLEANED_PATH, low_memory=False)
    state.dataset_rows_loaded = int(len(df))

    if state.clustering_model is not None:
        df["cluster_id"] = state.clustering_model.predict(df[CLUSTER_INPUT_COLS])
    else:
        df["cluster_id"] = 0

    # Cache vectorized spatial lookup arrays
    state._hist_lat_rad = np.radians(df["Start_Lat"].to_numpy(dtype=np.float64))
    state._hist_lng_rad = np.radians(df["Start_Lng"].to_numpy(dtype=np.float64))
    state._hist_severity = df["Severity"].to_numpy(dtype=np.int32)
    state._hist_duration = pd.to_numeric(df["duration_minutes"], errors="coerce").to_numpy(dtype=np.float64)
    state._hist_cluster_id = df["cluster_id"].to_numpy(dtype=np.int32)
    state._hist_state = df["State"].astype(str).to_numpy()

    cluster_risk_map = {
        int(c["cluster_id"]): str(c["risk_tier"])
        for c in state.cluster_summary.get("cluster_profiles", [])
    }

    city_cluster_map = (
        df.groupby(["State", "City"])["cluster_id"]
        .agg(lambda s: int(s.mode().iloc[0]))
        .to_dict()
    )
    city_weather_map = (
        df.groupby(["State", "City"])["Weather_Group"]
        .agg(lambda s: str(s.mode().iloc[0]))
        .to_dict()
    )

    # Full US Gazetteer from cleaned dataset for reliable autocomplete + geocoding fallback
    gaz_df = (
        df.groupby(["State", "County", "City", "Timezone"], dropna=False)
        .agg(
            accident_count=("Severity", "count"),
            lat=("Start_Lat", "mean"),
            lng=("Start_Lng", "mean"),
        )
        .reset_index()
        .sort_values("accident_count", ascending=False)
    )
    state.gazetteer = [
        {
            "label": f"{r['City']}, {r['State']}",
            "state": str(r["State"]),
            "county": str(r["County"]),
            "city": str(r["City"]),
            "timezone": str(r["Timezone"]),
            "lat": round(float(r["lat"]), 5),
            "lng": round(float(r["lng"]), 5),
            "sample_count": int(r["accident_count"]),
        }
        for _, r in gaz_df.head(5000).iterrows()
    ]

    state.form_options = {
        "states": sorted(df["State"].unique().tolist()),
        "cities": state.gazetteer[:200],
        "timezones": sorted(df["Timezone"].unique().tolist()),
    }

    # Build US-wide geographical hotspots from full 7.73M city summary + cluster assignment
    full_city_hotspots = state.full_us_summary.get("top_city_hotspots_full_us", [])
    hotspots_list: list[dict[str, Any]] = []

    if full_city_hotspots:
        for h in full_city_hotspots[:550]:
            st = str(h["state"])
            cty = str(h["city"])
            cid = city_cluster_map.get((st, cty), 0)
            hotspots_list.append(
                {
                    "latitude": float(h["latitude"]),
                    "longitude": float(h["longitude"]),
                    "state": st,
                    "county": str(h["county"]),
                    "city": cty,
                    "accident_count": int(h["accident_count"]),
                    "high_severity_count": int(h["high_severity_count"]),
                    "high_severity_pct": float(h["high_severity_pct"]),
                    "risk_level": str(h["risk_level"]),
                    "dominant_weather": city_weather_map.get((st, cty), "Fair / Clear"),
                    "cluster_id": int(cid),
                    "cluster_risk_tier": cluster_risk_map.get(int(cid), "MEDIUM RISK"),
                }
            )
    else:
        grp = (
            df.groupby(["State", "County", "City"], dropna=False)
            .agg(
                accident_count=("HIGH_SEVERITY", "count"),
                high_severity_count=("HIGH_SEVERITY", "sum"),
                high_sev_rate=("HIGH_SEVERITY", "mean"),
                lat=("Start_Lat", "mean"),
                lng=("Start_Lng", "mean"),
                dominant_weather=("Weather_Group", lambda s: str(s.mode().iloc[0])),
                cluster_id=("cluster_id", lambda s: int(s.mode().iloc[0])),
            )
            .reset_index()
            .sort_values("accident_count", ascending=False)
            .head(550)
        )
        for _, r in grp.iterrows():
            rate = float(r["high_sev_rate"])
            cid = int(r["cluster_id"])
            hotspots_list.append(
                {
                    "latitude": round(float(r["lat"]), 5),
                    "longitude": round(float(r["lng"]), 5),
                    "state": str(r["State"]),
                    "county": str(r["County"]),
                    "city": str(r["City"]),
                    "accident_count": int(r["accident_count"]),
                    "high_severity_count": int(r["high_severity_count"]),
                    "high_severity_pct": round(rate * 100.0, 2),
                    "risk_level": "HIGH RISK" if rate >= 0.28 else "MEDIUM RISK" if rate >= 0.16 else "LOW RISK",
                    "dominant_weather": str(r["dominant_weather"]),
                    "cluster_id": cid,
                    "cluster_risk_tier": cluster_risk_map.get(cid, "MEDIUM RISK"),
                }
            )

    state.hotspots = hotspots_list

    full_ds = state.full_us_summary.get("full_dataset", {})
    state.full_dataset_rows = int(full_ds.get("valid_rows", len(df)))

    # Regional (US Timezone) & State clearance exposure computed from real cleaned records
    reg_df = (
        df.groupby("Timezone", dropna=False)
        .agg(
            accident_count=("Severity", "count"),
            high_severity_count=("HIGH_SEVERITY", "sum"),
            high_sev_rate=("HIGH_SEVERITY", "mean"),
            median_duration_minutes=("duration_minutes", "median"),
            sev_4_count=("Severity", lambda s: int((s == 4).sum())),
        )
        .reset_index()
        .sort_values("accident_count", ascending=False)
    )
    regional_exposure = [
        {
            "region": str(r["Timezone"]),
            "accident_count": int(r["accident_count"]),
            "high_severity_count": int(r["high_severity_count"]),
            "high_severity_pct": round(float(r["high_sev_rate"]) * 100.0, 2),
            "median_duration_minutes": round(float(r["median_duration_minutes"]), 1)
            if pd.notna(r["median_duration_minutes"])
            else None,
            "severity_4_count": int(r["sev_4_count"]),
        }
        for _, r in reg_df.iterrows()
    ]

    st_clr_df = (
        df.groupby("State", dropna=False)
        .agg(
            accident_count=("Severity", "count"),
            high_severity_count=("HIGH_SEVERITY", "sum"),
            high_sev_rate=("HIGH_SEVERITY", "mean"),
            median_duration_minutes=("duration_minutes", "median"),
        )
        .reset_index()
        .sort_values("high_severity_count", ascending=False)
        .head(15)
    )
    state_clearance_stats = [
        {
            "state": str(r["State"]),
            "accident_count": int(r["accident_count"]),
            "high_severity_count": int(r["high_severity_count"]),
            "high_severity_pct": round(float(r["high_sev_rate"]) * 100.0, 2),
            "median_duration_minutes": round(float(r["median_duration_minutes"]), 1)
            if pd.notna(r["median_duration_minutes"])
            else None,
        }
        for _, r in st_clr_df.iterrows()
    ]

    state.analytics_summary = {
        "overview": {
            "full_dataset_rows": int(full_ds.get("total_raw_rows", len(df))),
            "full_valid_rows": int(full_ds.get("valid_rows", len(df))),
            "full_high_severity_count": int(full_ds.get("high_severity_count", int(df["HIGH_SEVERITY"].sum()))),
            "full_high_severity_pct": float(full_ds.get("high_severity_pct", round(float(df["HIGH_SEVERITY"].mean()) * 100.0, 2))),
            "modeling_sample_rows": int(len(df)),
            "modeling_high_severity_pct": round(float(df["HIGH_SEVERITY"].mean()) * 100.0, 2),
            "median_clearance_minutes": round(float(df["duration_minutes"].median()), 1),
            "unique_states": int(full_ds.get("unique_states", df["State"].nunique())),
            "severity_counts": full_ds.get("severity_counts", {}),
            "total_hotspots": len(hotspots_list),
        },
        "pipeline_audit": state.pipeline_audit,
        "state_breakdown": state.full_us_summary.get("state_breakdown", [])[:20],
        "monthly_trend": state.full_us_summary.get("monthly_trend", [])[-36:],
        "hourly_pattern": state.full_us_summary.get("hourly_pattern", []),
        "weather_breakdown": state.full_us_summary.get("weather_breakdown", [])[:12],
        "road_feature_breakdown": state.full_us_summary.get("road_feature_breakdown", []),
        "regional_exposure": regional_exposure,
        "state_clearance_stats": state_clearance_stats,
    }


def _sync_database_tables() -> None:
    """Create MySQL tables if absent and sync model & cluster summaries (no Priorities table)."""
    if not is_database_configured() or engine is None or SessionLocal is None:
        state.errors.append(
            DATABASE_CONFIG_ERROR
            or "MySQL database is not configured; authentication, dashboards, and saved history require DATABASE_URL."
        )
        return

    db = None
    try:
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        models_dict = state.model_metrics.get("models", {})
        model_version = state.model_metrics.get("model_version", "us-accidents-2input-v2.0")
        cal_block = state.model_metrics.get("calibration", {})
        for mkey, mdata in models_dict.items():
            val = mdata["validation_metrics"]
            test = mdata["test_metrics"]
            existing = db.query(ModelMetric).filter(ModelMetric.model_key == mkey).first()
            if existing is None:
                existing = ModelMetric(model_key=mkey)
                db.add(existing)
            existing.model_name = mdata["name"]
            existing.model_version = model_version
            existing.is_best_model = bool(mdata.get("is_best_model", False))
            existing.cv_f1_score = float(mdata["cv_f1_score"])
            existing.val_accuracy = float(val["accuracy"])
            existing.val_precision = float(val["precision"])
            existing.val_recall = float(val["recall"])
            existing.val_f1_score = float(val["f1_score"])
            existing.val_f1_macro = float(val.get("f1_macro", val["f1_score"]))
            existing.val_roc_auc = float(val["roc_auc"])
            existing.val_selection_score = float(val["selection_score"])
            existing.test_accuracy = float(test["accuracy"])
            existing.test_precision = float(test["precision"])
            existing.test_recall = float(test["recall"])
            existing.test_f1_score = float(test["f1_score"])
            existing.test_f1_macro = float(test.get("f1_macro", test["f1_score"]))
            existing.test_roc_auc = float(test["roc_auc"])
            existing.best_params_json = json.dumps(mdata["best_params"])
            existing.confusion_matrix_json = json.dumps(
                {"validation": val["confusion_matrix"], "test": test["confusion_matrix"]}
            )
            existing.calibration_json = json.dumps(cal_block if existing.is_best_model else {})
        db.flush()

        best_row = db.query(ModelMetric).filter(ModelMetric.is_best_model == True).first()  # noqa: E712
        state.best_model_metric_id = best_row.id if best_row else None

        sil = float(state.cluster_summary.get("silhouette_score", 0.0))
        dbi = float(state.cluster_summary.get("davies_bouldin_index", 0.0))
        for cp in state.cluster_summary.get("cluster_profiles", []):
            cid = int(cp["cluster_id"])
            existing = db.query(ClusterProfile).filter(ClusterProfile.cluster_id == cid).first()
            if existing is None:
                existing = ClusterProfile(cluster_id=cid)
                db.add(existing)
            existing.profile_name = cp["profile_name"]
            existing.risk_tier = cp["risk_tier"]
            existing.description = cp["description"]
            existing.accident_count = int(cp["accident_count"])
            existing.volume_pct = float(cp["volume_pct"])
            existing.high_severity_count = int(cp["high_severity_count"])
            existing.high_severity_pct = float(cp["high_severity_pct"])
            existing.median_duration_minutes = cp.get("median_duration_minutes")
            existing.median_visibility_mi = float(cp.get("median_visibility_mi", 10.0))
            existing.junction_pct = float(cp.get("junction_pct", 0.0))
            existing.traffic_signal_pct = float(cp.get("traffic_signal_pct", 0.0))
            existing.top_state = cp["top_state"]
            existing.top_weather = cp["top_weather"]
            existing.top_city = cp["top_city"]
            existing.centroid_lat = float(cp["centroid_lat"])
            existing.centroid_lng = float(cp["centroid_lng"])
            existing.silhouette_score = sil
            existing.davies_bouldin_index = dbi

        db.commit()
    except Exception as exc:
        if db is not None:
            db.rollback()
        state.errors.append(f"MySQL initialization unavailable: {exc}")
    finally:
        if db is not None:
            db.close()


def initialize_application_state() -> None:
    """Load saved 2-input US Accidents ML artifacts, analytics views, and sync MySQL tables."""
    state.errors.clear()

    best_model_path = MODELS_DIR / "best_model.pkl"
    cal_model_path = MODELS_DIR / "calibrated_model.pkl"
    clustering_path = MODELS_DIR / "clustering_model.pkl"
    metrics_path = MODELS_DIR / "model_metrics.pkl"
    metadata_path = MODELS_DIR / "best_model_metadata.json"
    cluster_summary_path = MODELS_DIR / "cluster_summary.json"

    if best_model_path.exists():
        state.best_model = _load_pickle(best_model_path)
    else:
        state.errors.append(f"Missing {best_model_path}")

    if cal_model_path.exists():
        state.calibrated_model = _load_pickle(cal_model_path)

    if clustering_path.exists():
        state.clustering_model = _load_pickle(clustering_path)
    else:
        state.errors.append(f"Missing {clustering_path}")

    if metrics_path.exists():
        state.model_metrics = _load_pickle(metrics_path)
    else:
        state.errors.append(f"Missing {metrics_path}")

    if metadata_path.exists():
        state.best_model_metadata = _load_json(metadata_path)
        cal_info = state.best_model_metadata.get("calibration", {})
        state.calibration_verified = bool(cal_info.get("verified_on_untouched_test", False))

    if cluster_summary_path.exists():
        state.cluster_summary = _load_json(cluster_summary_path)
    if AUDIT_REPORT_PATH.exists():
        state.pipeline_audit = _load_json(AUDIT_REPORT_PATH)
    summary_path = FULL_SUMMARY_PATH if FULL_SUMMARY_PATH.exists() else REPO_SUMMARY_PATH
    if summary_path.exists():
        state.full_us_summary = _load_json(summary_path)

    _prepare_dataset_views()
    _sync_database_tables()
