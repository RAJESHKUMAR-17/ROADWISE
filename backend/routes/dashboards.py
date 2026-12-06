"""
Role-Restricted Operational & User Dashboards:
    GET /api/public/dashboard       (General Public ONLY — own predictions & profile)
    GET /api/police/dashboard       (Traffic Police ONLY)
    GET /api/ems/dashboard          (Emergency Services ONLY)
    GET /api/admin/dashboard        (Administrator JWT OR X-Admin-Key)
    GET /api/admin/activity-logs    (Administrator JWT OR X-Admin-Key)

All statistics derive strictly from US Accidents dataset (`D:\\us_accidents_processed`) and MySQL records.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models_db import (
    ActivityLog,
    ClusterProfile,
    PredictionHistory,
    RevokedToken,
    User,
)
from backend.services.auth import (
    require_role,
    user_to_public,
)
from backend.services.stakeholder import (
    EMERGENCY_SERVICES_GUIDANCE,
    GENERAL_PUBLIC_GUIDANCE,
    TRAFFIC_POLICE_GUIDANCE,
)
from backend.state import state

router = APIRouter(prefix="/api", tags=["Role Dashboards"])


def _serialize_prediction_summary(r: PredictionHistory) -> dict[str, Any]:
    return {
        "id": r.id,
        "report_id": f"RW-PRED-{r.id:06d}",
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "place_query": r.place_query,
        "resolved_address": r.resolved_address,
        "city": r.city,
        "county": r.county,
        "state": r.state,
        "travel_datetime": r.travel_datetime,
        "timezone": r.timezone,
        "predicted_severity": r.predicted_severity,
        "prediction_label": r.prediction_label,
        "confidence_score_pct": round(r.confidence_score * 100.0, 2),
        "severe_risk_probability_pct": round(r.high_severity_probability * 100.0, 2),
        "risk_category": r.risk_category,
        "cluster_id": r.cluster_id,
        "cluster_profile_name": r.cluster_profile_name,
        "historical_context": json.loads(r.historical_context_json or "{}"),
        "explanations": json.loads(r.explanation_json or "[]"),
        "pdf_download_url": f"/api/predictions/{r.id}/report.pdf",
    }


@router.get("/public/dashboard")
def get_general_public_dashboard(
    current_user: User = Depends(require_role("general_public")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Personal dashboard for `general_public` users.
    Returns ONLY the user's own profile, own saved predictions, and general safety guidance.
    """
    own_rows = (
        db.query(PredictionHistory)
        .filter(PredictionHistory.user_id == current_user.user_id)
        .order_by(desc(PredictionHistory.created_at))
        .limit(50)
        .all()
    )
    total_own = (
        db.query(func.count(PredictionHistory.id))
        .filter(PredictionHistory.user_id == current_user.user_id)
        .scalar()
        or 0
    )
    risk_counts = {
        "HIGH RISK": sum(1 for r in own_rows if r.risk_category == "HIGH RISK"),
        "MEDIUM RISK": sum(1 for r in own_rows if r.risk_category == "MEDIUM RISK"),
        "LOW RISK": sum(1 for r in own_rows if r.risk_category == "LOW RISK"),
    }

    return {
        "role": "general_public",
        "user": user_to_public(current_user).model_dump(),
        "summary": {
            "total_predictions": int(total_own),
            "risk_breakdown": risk_counts,
            "latest_location": f"{own_rows[0].city}, {own_rows[0].state}" if own_rows else None,
        },
        "safety_recommendations": GENERAL_PUBLIC_GUIDANCE,
        "personal_predictions": [_serialize_prediction_summary(r) for r in own_rows],
        "disclaimer": (
            "Predictions provide historical-data travel awareness estimates and do not represent live "
            "traffic alerts, police patrol tracking, or emergency dispatch."
        ),
    }


@router.get("/police/dashboard")
def get_traffic_police_dashboard(
    current_user: User = Depends(require_role("traffic_police")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Dedicated analytics and patrol-planning view strictly for Traffic Police."""
    if not state.analytics_summary or not state.hotspots:
        raise HTTPException(status_code=503, detail="US Accidents analytics state not initialized.")

    ov = state.analytics_summary.get("overview", {})
    hotspots = state.hotspots
    high_risk_spots = sorted(
        [h for h in hotspots if h.get("risk_level") == "HIGH RISK"],
        key=lambda x: (-float(x["high_severity_pct"]), -int(x["accident_count"])),
    )
    top_volume_hotspots = sorted(hotspots, key=lambda x: -int(x["accident_count"]))[:30]

    hourly = state.analytics_summary.get("hourly_pattern", [])
    peak_volume_hours = sorted(hourly, key=lambda h: -int(h.get("accident_count", 0)))[:4]
    peak_severity_hours = sorted(hourly, key=lambda h: -float(h.get("high_severity_pct", 0.0)))[:4]

    road_features = state.analytics_summary.get("road_feature_breakdown", [])
    state_breakdown = state.analytics_summary.get("state_breakdown", [])

    rush_window = ", ".join(f"{int(h['hour']):02d}:00" for h in peak_volume_hours)
    sev_window = ", ".join(f"{int(h['hour']):02d}:00" for h in peak_severity_hours)
    top_high_states = ", ".join(
        f"{s['state']} ({s['high_severity_pct']}% S3-4)"
        for s in sorted(state_breakdown, key=lambda x: -float(x.get("high_severity_pct", 0)))[:3]
    )

    recent_rows = (
        db.query(PredictionHistory)
        .filter(PredictionHistory.requested_by_role == "traffic_police")
        .order_by(desc(PredictionHistory.created_at))
        .limit(8)
        .all()
    )

    return {
        "role": "traffic_police",
        "user": user_to_public(current_user).model_dump(),
        "overview": {
            "total_valid_records": ov.get("full_valid_rows", 0),
            "unique_states": ov.get("unique_states", 49),
            "total_hotspots": len(hotspots),
            "high_risk_hotspot_count": len(high_risk_spots),
            "national_high_severity_pct": ov.get("full_high_severity_pct", 0.0),
            "top_volume_city": f"{top_volume_hotspots[0]['city']}, {top_volume_hotspots[0]['state']}"
            if top_volume_hotspots
            else "N/A",
        },
        "top_hotspots": top_volume_hotspots,
        "high_risk_locations": high_risk_spots[:25],
        "state_analytics": state_breakdown,
        "hourly_pattern": hourly,
        "road_infrastructure_risk": road_features,
        "traffic_safety_recommendations": TRAFFIC_POLICE_GUIDANCE,
        "patrol_guidance": [
            {
                "focus_area": "Peak Crash Volume Hours",
                "empirical_signal": f"Highest national crash counts occur at {rush_window} (local time).",
                "guidance": "Consider prioritizing corridor visibility and traffic flow monitoring during peak commute windows.",
            },
            {
                "focus_area": "High-Severity Time Windows",
                "empirical_signal": f"Highest Severity 3-4 rates appear at {sev_window}.",
                "guidance": "Review speed-control and lighting visibility patrols during elevated-severity overnight/early-morning windows.",
            },
            {
                "focus_area": "Elevated State & Road Corridors",
                "empirical_signal": f"Leading Severity 3-4 states in top-20 volume: {top_high_states}.",
                "guidance": "Coordinate targeted patrol review across interchanges, highway junctions, and signalized bottlenecks.",
            },
        ],
        "recent_predictions": [_serialize_prediction_summary(r) for r in recent_rows],
        "operational_disclaimer": (
            "Traffic Police analytics summarize historical US Accidents records (2016-2023). "
            "ROADWISE does not track live patrol units or real-time traffic enforcement positions."
        ),
    }


@router.get("/ems/dashboard")
def get_emergency_services_dashboard(
    current_user: User = Depends(require_role("emergency_services")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Dedicated severity, clearance & readiness analytics strictly for Emergency Services."""
    if not state.analytics_summary or not state.hotspots:
        raise HTTPException(status_code=503, detail="US Accidents analytics state not initialized.")

    ov = state.analytics_summary.get("overview", {})
    hotspots = state.hotspots
    high_sev_locations = sorted(
        hotspots,
        key=lambda x: (-int(x["high_severity_count"]), -float(x["high_severity_pct"])),
    )[:25]

    severity_counts = ov.get("severity_counts", {})
    weather_breakdown = state.analytics_summary.get("weather_breakdown", [])
    road_features = state.analytics_summary.get("road_feature_breakdown", [])

    cluster_rows = (
        db.query(ClusterProfile)
        .order_by(desc(ClusterProfile.high_severity_pct))
        .all()
    )
    severe_clusters = [
        {
            "cluster_id": c.cluster_id,
            "profile_name": c.profile_name,
            "risk_tier": c.risk_tier,
            "accident_count": c.accident_count,
            "high_severity_pct": c.high_severity_pct,
            "median_duration_minutes": c.median_duration_minutes,
            "top_state": c.top_state,
            "top_weather": c.top_weather,
        }
        for c in cluster_rows
    ]

    recent_rows = (
        db.query(PredictionHistory)
        .filter(PredictionHistory.requested_by_role == "emergency_services")
        .order_by(desc(PredictionHistory.created_at))
        .limit(8)
        .all()
    )

    return {
        "role": "emergency_services",
        "user": user_to_public(current_user).model_dump(),
        "overview": {
            "full_high_severity_count": ov.get("full_high_severity_count", 0),
            "full_high_severity_pct": ov.get("full_high_severity_pct", 0.0),
            "median_clearance_minutes": ov.get("median_clearance_minutes", 0.0),
            "high_risk_clusters": sum(1 for c in cluster_rows if c.risk_tier == "HIGH RISK"),
            "severity_4_total": int(severity_counts.get("4", 0)),
        },
        "high_severity_locations": high_sev_locations,
        "historical_severity_analysis": {
            "severity_counts": severity_counts,
            "weather_severity_impact": weather_breakdown,
            "state_clearance_exposure": state.analytics_summary.get("state_clearance_stats", []),
        },
        "geographical_coverage_analysis": {
            "data_supported": True,
            "hospital_ems_station_data_available": False,
            "coverage_scope_note": (
                "Regional accident density and historical clearance exposure below are computed directly "
                "from US Accidents US Timezone regions. Live ambulance locations, hospital bed capacities, "
                "and EMS station coordinates are not included in the US Accidents dataset and are not fabricated."
            ),
            "regional_exposure": state.analytics_summary.get("regional_exposure", []),
        },
        "response_route_review": {
            "road_blockage_factors": road_features,
            "clearance_duration_note": (
                "Highway junctions, rail crossings, and low-visibility conditions increase median "
                "incident clearance duration and multi-lane access bottlenecks."
            ),
            "severe_corridor_examples": high_sev_locations[:10],
        },
        "emergency_readiness_guidance": {
            "recommendations_by_tier": EMERGENCY_SERVICES_GUIDANCE,
            "cluster_readiness_profiles": severe_clusters,
        },
        "recent_predictions": [_serialize_prediction_summary(r) for r in recent_rows],
        "operational_disclaimer": (
            "Emergency Services insights reflect historical US Accidents severity and clearance patterns. "
            "ROADWISE does not dispatch emergency vehicles or monitor real-time ambulance availability."
        ),
    }


@router.get("/admin/dashboard")
def get_administrator_dashboard(
    current_admin: User = Depends(require_role("administrator")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Administrator dashboard returning live MySQL user stats, prediction counts, and audit logs."""
    users = db.query(User).order_by(User.user_id.asc()).all()
    role_counts: dict[str, int] = {
        "general_public": 0,
        "traffic_police": 0,
        "emergency_services": 0,
        "administrator": 0,
    }
    for u in users:
        role_counts[u.role] = role_counts.get(u.role, 0) + 1

    pred_by_role_rows = (
        db.query(PredictionHistory.requested_by_role, func.count(PredictionHistory.id))
        .group_by(PredictionHistory.requested_by_role)
        .all()
    )
    pred_by_role = {str(r or "unassigned"): int(cnt) for r, cnt in pred_by_role_rows}
    total_predictions = sum(pred_by_role.values())
    revoked_count = db.query(func.count(RevokedToken.id)).scalar() or 0
    total_logs = db.query(func.count(ActivityLog.id)).scalar() or 0

    recent_logs = (
        db.query(ActivityLog)
        .order_by(desc(ActivityLog.created_at), desc(ActivityLog.id))
        .limit(40)
        .all()
    )

    return {
        "role": "administrator",
        "user": user_to_public(current_admin).model_dump(),
        "system_stats": {
            "total_users": len(users),
            "active_users": sum(1 for u in users if u.is_active),
            "inactive_users": sum(1 for u in users if not u.is_active),
            "users_by_role": role_counts,
            "total_predictions": total_predictions,
            "predictions_by_role": pred_by_role,
            "revoked_sessions_count": int(revoked_count),
            "activity_log_count": int(total_logs),
            "best_model_name": state.best_model_metadata.get("best_model_name"),
            "calibration_verified": state.calibration_verified,
            "dataset_rows_loaded": state.dataset_rows_loaded,
            "full_dataset_rows": state.full_dataset_rows,
        },
        "users": [user_to_public(u).model_dump() for u in users],
        "activity_logs": [
            {
                "id": log.id,
                "created_at": log.created_at.isoformat() if log.created_at else None,
                "user_id": log.user_id,
                "actor_email": log.actor_email,
                "actor_role": log.actor_role,
                "action": log.action,
                "target_resource": log.target_resource,
                "status": log.status,
                "detail": log.detail,
            }
            for log in recent_logs
        ],
    }


@router.get("/admin/activity-logs")
def get_admin_activity_logs(
    limit: int = Query(default=100, ge=1, le=300),
    action: str | None = Query(default=None),
    _current_admin: User = Depends(require_role("administrator")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    query = db.query(ActivityLog)
    if action and action.strip() and action.upper() != "ALL":
        query = query.filter(ActivityLog.action == action.strip())
    rows = query.order_by(desc(ActivityLog.created_at), desc(ActivityLog.id)).limit(limit).all()
    return {
        "count": len(rows),
        "logs": [
            {
                "id": r.id,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "user_id": r.user_id,
                "actor_email": r.actor_email,
                "actor_role": r.actor_role,
                "action": r.action,
                "target_resource": r.target_resource,
                "status": r.status,
                "detail": r.detail,
            }
            for r in rows
        ],
    }
