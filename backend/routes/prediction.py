"""
US Accidents 2-Input Prediction, Geocoding, Recommendations, History & PDF Endpoints:
    GET  /api/geocode                          (Guest + Authenticated)
    GET  /api/stakeholder-guidance             (Guest + Authenticated, strictly role-scoped)
    POST /api/predict                          (Guest + Authenticated, strict ownership on user_id)
    GET  /api/predictions/{prediction_id}      (Authenticated; strict ownership/role check)
    GET  /api/predictions/{id}/report.pdf      (Authenticated; strict ownership/role check)
    GET  /api/history                          (Authenticated; strict user_id / role filtering)
    GET  /api/form-options                     (Authenticated)
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session

from backend.database import get_db, get_optional_db
from backend.models_db import ClusterProfile, PredictionHistory, User
from backend.schemas import (
    HistoricalContext,
    PredictionFactor,
    PredictionRequest,
    PredictionResponse,
)
from backend.services.auth import (
    get_current_user,
    get_optional_current_user,
    log_activity,
)
from backend.services.geocoding import (
    parse_travel_datetime,
    resolve_us_place,
    search_us_places,
)
from backend.services.pdf_report import generate_prediction_pdf
from backend.services.stakeholder import get_stakeholder_guidance
from backend.state import state

router = APIRouter(prefix="/api", tags=["Prediction, Geocoding & Reports"])

DAY_NAMES = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

SEVERITY_LABELS = {
    1: "Severity 1 — Minor Traffic Impact",
    2: "Severity 2 — Moderate Roadway Disruption",
    3: "Severity 3 — Serious / Multi-Lane Impact",
    4: "Severity 4 — Severe / Major Closure Risk",
}

HISTORICAL_DISCLAIMER = (
    "Historical-data estimate only: derived from US Accidents records using geocoded location "
    "and travel date/time. Not a live crash detection feed or automated unit dispatch."
)


def _classify_risk_category(predicted_severity: int, severe_prob: float) -> str:
    if predicted_severity >= 4 or severe_prob >= 0.55:
        return "HIGH RISK"
    if predicted_severity == 3 or severe_prob >= 0.30:
        return "MEDIUM RISK"
    return "LOW RISK"


def _compute_solar_daylight(lat: float, lng: float, day_of_year: int, hour: int) -> bool:
    axial = 23.44 * np.sin(np.radians((360.0 / 365.0) * (day_of_year - 81)))
    utc_offset = round(lng / 15.0)
    lstm = 15.0 * utc_offset
    b_rad = np.radians((360.0 / 365.0) * (day_of_year - 81))
    eot = 9.87 * np.sin(2.0 * b_rad) - 7.53 * np.cos(b_rad) - 1.5 * np.sin(b_rad)
    solar_time = hour + 0.5 + (4.0 * (lng - lstm) + eot) / 60.0
    hour_angle = 15.0 * (solar_time - 12.0)
    sin_elev = (
        np.sin(np.radians(lat)) * np.sin(np.radians(axial))
        + np.cos(np.radians(lat)) * np.cos(np.radians(axial)) * np.cos(np.radians(hour_angle))
    )
    return bool(float(sin_elev) > -0.02)


def _build_factor_explanations(
    resolved_place: dict[str, Any],
    temporal: dict[str, Any],
    hist_ctx: dict[str, Any],
    cluster_profile: dict[str, Any] | None,
    severe_prob: float,
    include_cluster_detail: bool = True,
) -> list[PredictionFactor]:
    explanations: list[PredictionFactor] = []
    baseline_rate = float(
        state.analytics_summary.get("overview", {}).get("modeling_high_severity_pct", 33.4)
    )
    emp = state.model_metrics.get("feature_analysis", {}).get("empirical_risk_factors", {})

    st_pct = float(hist_ctx.get("state_high_severity_pct", baseline_rate))
    explanations.append(
        PredictionFactor(
            factor="US Corridor & State",
            value=f"{resolved_place['city']}, {resolved_place['county']} County, {resolved_place['state']}",
            impact_direction="Increases Risk" if st_pct >= baseline_rate else "Lowers Risk",
            detail=(
                f"{resolved_place['state']} records average {st_pct:.1f}% Severity 3-4 crashes "
                f"(dataset baseline: {baseline_rate:.1f}%)."
            ),
        )
    )

    nearby_pct = float(hist_ctx.get("nearby_high_severity_pct", st_pct))
    explanations.append(
        PredictionFactor(
            factor=f"Nearby Historical Density ({hist_ctx['radius_km']:.0f} km)",
            value=f"{hist_ctx['nearby_accident_count']:,} historical records",
            impact_direction="Increases Risk" if nearby_pct >= baseline_rate else "Lowers Risk",
            detail=hist_ctx["summary"],
        )
    )

    hour = int(temporal["start_hour"])
    dow = int(temporal["start_dayofweek"])
    is_day = _compute_solar_daylight(
        float(resolved_place["lat"]),
        float(resolved_place["lng"]),
        int(temporal["day_of_year"]),
        hour,
    )
    lighting_label = "Daylight" if is_day else "Dark / Night"
    rush_flag = dow < 5 and hour in {7, 8, 9, 16, 17, 18, 19}
    late_flag = hour in {22, 23, 0, 1, 2, 3, 4}
    light_emp = next(
        (l for l in emp.get("by_lighting", []) if l["category"] == lighting_label),
        None,
    )
    timing_note = (
        "Weekday rush window (higher congestion interaction)"
        if rush_flag
        else "Late-night / pre-dawn window"
        if late_flag
        else "Standard off-peak window"
    )
    if light_emp:
        direction = (
            "Increases Risk"
            if (light_emp["high_severity_pct"] >= baseline_rate or late_flag or rush_flag)
            else "Lowers Risk"
        )
        detail = (
            f"{timing_note}. {lighting_label} crashes average {light_emp['high_severity_pct']}% "
            f"Severity 3-4 (combined P(Severity 3-4): {severe_prob * 100:.1f}%)."
        )
    else:
        direction = "Increases Risk" if (late_flag or not is_day) else "Baseline"
        detail = f"{timing_note} in timezone {resolved_place['iana_timezone']}."

    explanations.append(
        PredictionFactor(
            factor="Travel Timing & Solar Lighting",
            value=f"{DAY_NAMES[dow]} {hour:02d}:00 ({lighting_label})",
            impact_direction=direction,
            detail=detail,
        )
    )

    if include_cluster_detail and cluster_profile:
        explanations.append(
            PredictionFactor(
                factor="Nearest K-Means Risk Cluster",
                value=f"Cluster {cluster_profile['cluster_id']}: {cluster_profile['profile_name']}",
                impact_direction=cluster_profile["risk_tier"],
                detail=(
                    f"Dominant historical pattern near these coordinates ({cluster_profile['high_severity_pct']}% "
                    f"Severity 3-4 across {cluster_profile['accident_count']:,} cluster records)."
                ),
            )
        )

    return explanations


def _assert_prediction_access(record: PredictionHistory, current_user: User) -> None:
    """Enforce strict ownership & role boundaries on prediction records & PDFs."""
    role = current_user.role
    if role == "administrator":
        return
    if record.requested_by_role == "guest" or record.user_id is None and record.requested_by_role in (None, "guest"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. Unclaimed guest predictions cannot be accessed as personal history.",
        )
    if role == "general_public":
        if record.user_id != current_user.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied. General Public users can only access their own prediction records and PDFs.",
            )
        return
    if record.requested_by_role != role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. This prediction record belongs to a different stakeholder role.",
        )


def _serialize_history_item(r: PredictionHistory) -> dict[str, Any]:
    return {
        "id": r.id,
        "report_id": f"RW-PRED-{r.id:06d}",
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "user_id": r.user_id,
        "requested_by_role": r.requested_by_role,
        "place_query": r.place_query,
        "resolved_address": r.resolved_address,
        "travel_datetime": r.travel_datetime,
        "timezone": r.timezone,
        "state": r.state,
        "county": r.county,
        "city": r.city,
        "start_lat": r.start_lat,
        "start_lng": r.start_lng,
        "start_hour": r.start_hour,
        "start_dayofweek": r.start_dayofweek,
        "start_month": r.start_month,
        "predicted_severity": r.predicted_severity,
        "predicted_high_severity": r.predicted_high_severity,
        "prediction_label": r.prediction_label,
        "high_severity_probability": r.high_severity_probability,
        "severe_risk_probability_pct": round(r.high_severity_probability * 100.0, 2),
        "confidence_score": r.confidence_score,
        "confidence_score_pct": round(r.confidence_score * 100.0, 2),
        "calibration_verified": r.calibration_verified,
        "class_probabilities": json.loads(r.class_probabilities_json) if r.class_probabilities_json else {},
        "risk_category": r.risk_category,
        "model_name": r.model_name,
        "model_version": r.model_version,
        "cluster_id": r.cluster_id,
        "cluster_profile_name": r.cluster_profile_name,
        "historical_context": json.loads(r.historical_context_json) if r.historical_context_json else {},
        "explanations": json.loads(r.explanation_json) if r.explanation_json else [],
        "stakeholder_guidance": json.loads(r.stakeholder_guidance_json) if r.stakeholder_guidance_json else {},
        "pdf_download_url": f"/api/predictions/{r.id}/report.pdf",
    }


@router.get("/geocode")
def geocode_places(
    q: str = Query(..., min_length=2, max_length=200),
    limit: int = Query(default=8, ge=1, le=12),
    _current_user: User | None = Depends(get_optional_current_user),
) -> dict[str, Any]:
    """Autocomplete & geocode US locations for Guest and authenticated users."""
    suggestions = search_us_places(q, gazetteer=state.gazetteer, limit=limit, use_nominatim=True)
    return {
        "query": q,
        "count": len(suggestions),
        "suggestions": suggestions,
    }


@router.get("/stakeholder-guidance")
def stakeholder_guidance_endpoint(
    risk_category: str = Query(default="LOW RISK"),
    current_user: User | None = Depends(get_optional_current_user),
) -> dict[str, Any]:
    """Return recommendations strictly scoped to guest / general_public / officer / admin role."""
    active_role = current_user.role if current_user else "guest"
    return get_stakeholder_guidance(risk_category, active_role=active_role)


@router.get("/form-options")
def get_form_options(_current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Return US Accidents autocomplete states/cities for authenticated users."""
    if not state.form_options:
        raise HTTPException(status_code=503, detail="US Accidents location index not initialized.")
    return state.form_options


@router.post("/predict", response_model=PredictionResponse)
def predict_severity(
    request: PredictionRequest,
    current_user: User | None = Depends(get_optional_current_user),
    db: Session | None = Depends(get_optional_db),
) -> PredictionResponse:
    """
    2-Input Severity Prediction (Place + Date/Time) supporting Guest + all 4 authenticated roles:
    - Guests run predictions without saving personal history or PDF access (`pdf_download_url=None`).
    - Signed-in users (`general_public`, `traffic_police`, `emergency_services`, `administrator`)
      persist ownership (`user_id`, `requested_by_role`) in MySQL and receive a PDF download link.
    """
    if not state.best_model_loaded:
        raise HTTPException(status_code=503, detail="Trained best_model.pkl is not loaded.")

    selected_dict = request.selected_place.model_dump() if request.selected_place else None
    try:
        resolved_place = resolve_us_place(
            request.place_query,
            gazetteer=state.gazetteer,
            selected_place=selected_dict,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        temporal = parse_travel_datetime(
            request.travel_datetime,
            model_timezone=resolved_place["timezone"],
            state_code=resolved_place["state"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    intake_df = state.build_2input_intake_df(resolved_place, temporal)

    try:
        pred_severity = int(state.best_model.predict(intake_df)[0])
        prob_source = state.calibrated_model if state.calibrated_model is not None else state.best_model
        raw_probs = prob_source.predict_proba(intake_df)[0]
        classes = [int(c) for c in prob_source.classes_]
        class_probs = {str(c): round(float(p), 4) for c, p in zip(classes, raw_probs)}
        for s in ("1", "2", "3", "4"):
            class_probs.setdefault(s, 0.0)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Model inference failed: {exc}") from exc

    severe_prob = round(class_probs["3"] + class_probs["4"], 4)
    confidence_score = round(float(class_probs.get(str(pred_severity), max(class_probs.values()))), 4)
    risk_category = _classify_risk_category(pred_severity, severe_prob)
    pred_label = SEVERITY_LABELS.get(pred_severity, f"Severity {pred_severity}")
    predicted_high = 1 if pred_severity >= 3 else 0

    active_role = current_user.role if current_user else "guest"
    is_restricted_viewer = active_role in {"guest", "general_public"}

    hist_ctx, dom_cluster_id = state.get_historical_context_near(
        resolved_place["lat"],
        resolved_place["lng"],
        resolved_place["state"],
    )

    cluster_profile_dict: dict[str, Any] | None = None
    if not is_restricted_viewer and dom_cluster_id is not None and db is not None:
        cp_row = db.query(ClusterProfile).filter(ClusterProfile.cluster_id == dom_cluster_id).first()
        if cp_row is not None:
            cluster_profile_dict = {
                "cluster_id": cp_row.cluster_id,
                "profile_name": cp_row.profile_name,
                "risk_tier": cp_row.risk_tier,
                "high_severity_pct": cp_row.high_severity_pct,
                "accident_count": cp_row.accident_count,
            }

    explanations = _build_factor_explanations(
        resolved_place,
        temporal,
        hist_ctx,
        cluster_profile_dict,
        severe_prob,
        include_cluster_detail=not is_restricted_viewer,
    )
    stakeholder_guidance = get_stakeholder_guidance(risk_category, active_role=active_role)

    model_name = state.best_model_metadata.get("best_model_name", "Best Saved Pipeline")
    model_version = state.best_model_metadata.get("model_version", "us-accidents-2input-v2.0")
    cal_meta = state.best_model_metadata.get("calibration", {})
    cal_verified = bool(cal_meta.get("verified_on_untouched_test", False))
    if cal_verified:
        cal_summary = (
            f"Probabilities calibrated via sigmoid Platt scaling and verified on untouched test data "
            f"(ECE={cal_meta.get('calibrated_test_ece_severe')}, "
            f"Brier={cal_meta.get('calibrated_test_brier_severe')})."
        )
    else:
        cal_summary = "Probability output reflects uncalibrated classifier confidence scores."

    # Guest predictions are NEVER tied to any user account and do not issue persistent user PDFs
    if current_user is None:
        log_activity(
            db,
            action="guest_prediction",
            actor_role="guest",
            target_resource=f"{resolved_place['city']}, {resolved_place['state']}",
            detail=f"Severity {pred_severity} ({risk_category})",
        )
        from datetime import datetime, timezone

        return PredictionResponse(
            prediction_id=None,
            report_id="RW-GUEST-PREVIEW",
            requested_by_role="guest",
            saved_to_history=False,
            place_query=request.place_query,
            resolved_address=resolved_place["display_name"],
            city=resolved_place["city"],
            county=resolved_place["county"],
            state=resolved_place["state"],
            start_lat=float(resolved_place["lat"]),
            start_lng=float(resolved_place["lng"]),
            timezone=resolved_place["timezone"],
            iana_timezone=temporal["iana_timezone"],
            travel_datetime=temporal["local_iso"],
            travel_datetime_display=temporal["formatted_local"],
            predicted_severity=pred_severity,
            predicted_high_severity=predicted_high,
            prediction_label=pred_label,
            risk_category=risk_category,
            confidence_score=confidence_score,
            confidence_score_pct=round(confidence_score * 100.0, 2),
            severe_risk_probability=severe_prob,
            severe_risk_probability_pct=round(severe_prob * 100.0, 2),
            class_probabilities=class_probs,
            calibration_verified=cal_verified,
            calibration_summary=cal_summary,
            model_used=model_name,
            model_version=model_version,
            cluster_id=None,
            cluster_profile_name=None,
            cluster_risk_tier=None,
            historical_context=HistoricalContext(**hist_ctx),
            explanations=explanations,
            stakeholder_guidance=stakeholder_guidance,
            pdf_download_url=None,
            disclaimer=HISTORICAL_DISCLAIMER,
            created_at=datetime.now(timezone.utc).isoformat(),
        )

    record = PredictionHistory(
        user_id=current_user.user_id,
        requested_by_role=current_user.role,
        place_query=request.place_query,
        resolved_address=resolved_place["display_name"],
        travel_datetime=temporal["formatted_local"],
        timezone=resolved_place["timezone"],
        state=resolved_place["state"],
        county=resolved_place["county"],
        city=resolved_place["city"],
        start_lat=float(resolved_place["lat"]),
        start_lng=float(resolved_place["lng"]),
        start_hour=int(temporal["start_hour"]),
        start_dayofweek=int(temporal["start_dayofweek"]),
        start_month=int(temporal["start_month"]),
        predicted_severity=pred_severity,
        predicted_high_severity=predicted_high,
        prediction_label=pred_label,
        high_severity_probability=severe_prob,
        confidence_score=confidence_score,
        calibration_verified=cal_verified,
        class_probabilities_json=json.dumps(class_probs),
        risk_category=risk_category,
        model_metric_id=state.best_model_metric_id,
        model_name=model_name,
        model_version=model_version,
        cluster_id=dom_cluster_id if not is_restricted_viewer else None,
        cluster_profile_name=(cluster_profile_dict["profile_name"] if cluster_profile_dict else None),
        historical_context_json=json.dumps(hist_ctx),
        explanation_json=json.dumps([e.model_dump() for e in explanations]),
        stakeholder_guidance_json=json.dumps(stakeholder_guidance),
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    report_id = f"RW-PRED-{record.id:06d}"
    log_activity(
        db,
        action="user_prediction",
        actor=current_user,
        target_resource=report_id,
        detail=f"{record.city}, {record.state} -> Severity {pred_severity} ({risk_category})",
    )

    return PredictionResponse(
        prediction_id=record.id,
        report_id=report_id,
        requested_by_role=current_user.role,
        saved_to_history=True,
        place_query=record.place_query,
        resolved_address=record.resolved_address,
        city=record.city,
        county=record.county,
        state=record.state,
        start_lat=record.start_lat,
        start_lng=record.start_lng,
        timezone=record.timezone,
        iana_timezone=temporal["iana_timezone"],
        travel_datetime=temporal["local_iso"],
        travel_datetime_display=record.travel_datetime,
        predicted_severity=record.predicted_severity,
        predicted_high_severity=record.predicted_high_severity,
        prediction_label=record.prediction_label,
        risk_category=record.risk_category,
        confidence_score=record.confidence_score,
        confidence_score_pct=round(record.confidence_score * 100.0, 2),
        severe_risk_probability=record.high_severity_probability,
        severe_risk_probability_pct=round(record.high_severity_probability * 100.0, 2),
        class_probabilities=class_probs,
        calibration_verified=record.calibration_verified,
        calibration_summary=cal_summary,
        model_used=record.model_name,
        model_version=record.model_version,
        cluster_id=record.cluster_id,
        cluster_profile_name=record.cluster_profile_name,
        cluster_risk_tier=(cluster_profile_dict["risk_tier"] if cluster_profile_dict else None),
        historical_context=HistoricalContext(**hist_ctx),
        explanations=explanations,
        stakeholder_guidance=stakeholder_guidance,
        pdf_download_url=f"/api/predictions/{record.id}/report.pdf",
        disclaimer=HISTORICAL_DISCLAIMER,
        created_at=record.created_at.isoformat(),
    )


@router.get("/predictions/{prediction_id}")
def get_prediction_detail(
    prediction_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Retrieve full details for a single prediction strictly enforcing ownership/role."""
    record = db.query(PredictionHistory).filter(PredictionHistory.id == prediction_id).first()
    if record is None:
        raise HTTPException(status_code=404, detail=f"Prediction #{prediction_id} not found.")
    _assert_prediction_access(record, current_user)
    return _serialize_history_item(record)


@router.get("/predictions/{prediction_id}/report.pdf")
def download_prediction_pdf(
    prediction_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Generate and stream a downloadable ReportLab PDF strictly enforcing ownership/role."""
    record = db.query(PredictionHistory).filter(PredictionHistory.id == prediction_id).first()
    if record is None:
        raise HTTPException(status_code=404, detail=f"Prediction #{prediction_id} not found.")
    _assert_prediction_access(record, current_user)

    cluster_tier = None
    if current_user.role != "general_public" and record.cluster_id is not None:
        cp = db.query(ClusterProfile).filter(ClusterProfile.cluster_id == record.cluster_id).first()
        if cp is not None:
            cluster_tier = cp.risk_tier

    cal_meta = state.best_model_metadata.get("calibration", {})
    cal_summary = (
        f"Sigmoid Platt calibration verified on untouched test set "
        f"(ECE={cal_meta.get('calibrated_test_ece_severe')}, Brier={cal_meta.get('calibrated_test_brier_severe')})."
        if record.calibration_verified
        else "Uncalibrated classifier score."
    )

    report_data = {
        "report_id": f"RW-PRED-{record.id:06d}",
        "created_at_display": record.created_at.strftime("%Y-%m-%d %H:%M UTC") if record.created_at else "N/A",
        "resolved_address": record.resolved_address,
        "city": record.city,
        "county": record.county,
        "state": record.state,
        "start_lat": record.start_lat,
        "start_lng": record.start_lng,
        "travel_datetime_display": record.travel_datetime,
        "timezone": record.timezone,
        "predicted_severity": record.predicted_severity,
        "prediction_label": record.prediction_label,
        "risk_category": record.risk_category,
        "confidence_score_pct": round(record.confidence_score * 100.0, 2),
        "severe_risk_probability_pct": round(record.high_severity_probability * 100.0, 2),
        "class_probabilities": json.loads(record.class_probabilities_json or "{}"),
        "calibration_verified": record.calibration_verified,
        "calibration_summary": cal_summary,
        "model_used": record.model_name,
        "model_version": record.model_version,
        "cluster_id": record.cluster_id if current_user.role != "general_public" else None,
        "cluster_profile_name": record.cluster_profile_name if current_user.role != "general_public" else None,
        "cluster_risk_tier": cluster_tier,
        "historical_context": json.loads(record.historical_context_json or "{}"),
        "explanations": json.loads(record.explanation_json or "[]"),
        "stakeholder_guidance": get_stakeholder_guidance(
            record.risk_category, active_role=current_user.role
        ),
    }

    pdf_bytes = generate_prediction_pdf(report_data)
    log_activity(
        db,
        action="download_pdf",
        actor=current_user,
        target_resource=f"RW-PRED-{record.id:06d}",
        detail=f"Downloaded PDF for prediction #{record.id}.",
    )
    filename = f"ROADWISE_Risk_Report_{record.id:06d}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/history")
def get_prediction_history(
    state_code: str | None = Query(default=None, alias="state"),
    risk_category: str | None = Query(default=None),
    predicted_severity: int | None = Query(default=None, ge=1, le=4),
    search: str | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Retrieve prediction history strictly scoped by user role & ownership:
      - general_public: strictly current_user.user_id records ONLY
      - traffic_police / emergency_services: strictly requested_by_role records
      - administrator: all saved records
    """
    if current_user.role == "general_public":
        query = db.query(PredictionHistory).filter(
            PredictionHistory.user_id == current_user.user_id
        )
    elif current_user.role in {"traffic_police", "emergency_services"}:
        query = db.query(PredictionHistory).filter(
            PredictionHistory.requested_by_role == current_user.role
        )
    else:
        query = db.query(PredictionHistory)

    if state_code and state_code.upper() != "ALL":
        query = query.filter(PredictionHistory.state == state_code.upper())
    if risk_category and risk_category.upper() != "ALL":
        query = query.filter(PredictionHistory.risk_category == risk_category.upper())
    if predicted_severity is not None:
        query = query.filter(PredictionHistory.predicted_severity == predicted_severity)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                PredictionHistory.place_query.ilike(pattern),
                PredictionHistory.resolved_address.ilike(pattern),
                PredictionHistory.city.ilike(pattern),
                PredictionHistory.county.ilike(pattern),
                PredictionHistory.state.ilike(pattern),
            )
        )

    total_count = query.count()

    sort_columns = {
        "created_at": PredictionHistory.created_at,
        "high_severity_probability": PredictionHistory.high_severity_probability,
        "predicted_severity": PredictionHistory.predicted_severity,
        "confidence_score": PredictionHistory.confidence_score,
        "state": PredictionHistory.state,
        "city": PredictionHistory.city,
        "id": PredictionHistory.id,
    }
    col = sort_columns.get(sort_by, PredictionHistory.created_at)
    order_clause = desc(col) if sort_dir.lower() == "desc" else asc(col)

    rows = query.order_by(order_clause).offset(offset).limit(limit).all()

    return {
        "total": total_count,
        "limit": limit,
        "offset": offset,
        "items": [_serialize_history_item(r) for r in rows],
    }
