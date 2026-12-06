"""
US Accidents Clustering, Spatial Hotspots, and National Analytics endpoints:
    GET /api/clusters
    GET /api/hotspots
    GET /api/analytics
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models_db import ClusterProfile, User
from backend.services.auth import require_role
from backend.state import state

router = APIRouter(prefix="/api", tags=["Clusters & Spatial Analytics"])


@router.get("/clusters")
def get_clusters(
    _current_user: User = Depends(require_role("traffic_police", "emergency_services", "administrator")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return K-Means US accident cluster profiles, evaluation curves, and quality scores."""
    if not state.cluster_summary:
        raise HTTPException(status_code=503, detail="Cluster summary not loaded.")

    db_rows = db.query(ClusterProfile).order_by(ClusterProfile.high_severity_pct.desc()).all()
    detail_map = {
        int(c["cluster_id"]): c for c in state.cluster_summary.get("cluster_profiles", [])
    }

    profiles = []
    for row in db_rows:
        extra = detail_map.get(row.cluster_id, {})
        profiles.append(
            {
                "cluster_id": row.cluster_id,
                "profile_name": row.profile_name,
                "risk_tier": row.risk_tier,
                "description": row.description,
                "accident_count": row.accident_count,
                "volume_pct": row.volume_pct,
                "high_severity_count": row.high_severity_count,
                "high_severity_pct": row.high_severity_pct,
                "median_duration_minutes": row.median_duration_minutes,
                "median_visibility_mi": row.median_visibility_mi,
                "junction_pct": row.junction_pct,
                "traffic_signal_pct": row.traffic_signal_pct,
                "top_state": row.top_state,
                "top_weather": row.top_weather,
                "top_city": row.top_city,
                "centroid_lat": row.centroid_lat,
                "centroid_lng": row.centroid_lng,
                "weekend_pct": extra.get("weekend_pct"),
                "night_pct": extra.get("night_pct"),
                "avg_start_hour": extra.get("avg_start_hour"),
                "median_temp_f": extra.get("median_temp_f"),
                "top_states": extra.get("top_states", []),
                "top_weathers": extra.get("top_weathers", []),
                "top_cities": extra.get("top_cities", []),
            }
        )

    return {
        "n_clusters": state.cluster_summary.get("n_clusters"),
        "silhouette_score": state.cluster_summary.get("silhouette_score"),
        "davies_bouldin_index": state.cluster_summary.get("davies_bouldin_index"),
        "inertia": state.cluster_summary.get("inertia"),
        "total_records_clustered": state.cluster_summary.get("total_records_clustered"),
        "national_baseline_high_severity_pct": state.cluster_summary.get(
            "national_baseline_high_severity_pct"
        ),
        "features_used": state.cluster_summary.get("features_used"),
        "k_evaluation_curve": state.cluster_summary.get("k_evaluation_curve", []),
        "cluster_profiles": profiles,
    }


@router.get("/hotspots")
def get_hotspots(
    state_code: str | None = Query(default=None, alias="state"),
    cluster_id: int | None = Query(default=None),
    risk_level: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=350, ge=1, le=600),
    _current_user: User = Depends(require_role("traffic_police", "emergency_services", "administrator")),
) -> dict[str, Any]:
    """
    Return real US accident spatial hotspots built from US_Accidents_March23.csv coordinates.
    """
    if not state.hotspots:
        raise HTTPException(status_code=503, detail="US accident hotspot cache not loaded.")

    filtered = state.hotspots
    if state_code and state_code.upper() != "ALL":
        filtered = [h for h in filtered if h["state"] == state_code.upper()]
    if cluster_id is not None:
        filtered = [h for h in filtered if h["cluster_id"] == cluster_id]
    if risk_level and risk_level.upper() != "ALL":
        filtered = [h for h in filtered if h["risk_level"] == risk_level.upper()]
    if search and search.strip():
        q = search.strip().lower()
        filtered = [
            h
            for h in filtered
            if q in h["city"].lower() or q in h["county"].lower() or q in h["state"].lower()
        ]

    sliced = filtered[:limit]
    return {
        "total_matching_hotspots": len(filtered),
        "returned_count": len(sliced),
        "hotspots": sliced,
    }


@router.get("/analytics")
def get_analytics(
    _current_user: User = Depends(require_role("traffic_police", "emergency_services", "administrator")),
) -> dict[str, Any]:
    """Return full US Accidents exploratory analytics, state/weather/road stats, and audit."""
    if not state.analytics_summary:
        raise HTTPException(status_code=503, detail="Analytics summary not initialized.")
    return state.analytics_summary
