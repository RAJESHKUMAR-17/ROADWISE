"""
Stakeholder & Public Safety Recommendations across Risk Categories (`LOW RISK`, `MEDIUM RISK`, `HIGH RISK`).

NOTE: All advisories are historical-data-based safety and preparedness guidance —
the system does NOT dispatch units automatically or track live patrol/ambulance status.
"""

from __future__ import annotations

from typing import Any

GENERAL_PUBLIC_GUIDANCE: dict[str, list[str]] = {
    "LOW RISK": [
        "Follow posted speed limits and standard safe-driving practices",
        "Maintain steady following distance and keep attention on surrounding traffic",
        "Check local route conditions before departure",
    ],
    "MEDIUM RISK": [
        "Allow extra travel buffer along this US corridor",
        "Remain alert near highway merges, junctions, and signalized intersections",
        "Review local weather and visibility forecasts ahead of travel",
    ],
    "HIGH RISK": [
        "Exercise heightened caution along this location and travel window",
        "Consider adjusting departure time or using an alternate route if practicable",
        "Reduce speed in congested corridors and maintain increased braking distance",
        "Watch carefully for sudden slowdowns and lane closures",
    ],
}

TRAFFIC_POLICE_GUIDANCE: dict[str, list[str]] = {
    "LOW RISK": [
        "Continue normal traffic monitoring",
        "Maintain regular patrol schedules",
        "Follow standard road safety practices",
    ],
    "MEDIUM RISK": [
        "Increase monitoring in the identified area",
        "Consider targeted patrol coverage",
        "Review historical accident patterns",
        "Consider preventive traffic management measures",
    ],
    "HIGH RISK": [
        "Prioritize attention to the identified location",
        "Consider increased patrol presence",
        "Review traffic-control requirements",
        "Coordinate with relevant emergency services",
        "Consider temporary preventive safety measures where operationally appropriate",
    ],
}

EMERGENCY_SERVICES_GUIDANCE: dict[str, list[str]] = {
    "LOW RISK": [
        "Maintain normal emergency readiness",
        "Continue routine resource availability checks",
    ],
    "MEDIUM RISK": [
        "Review nearby emergency resource availability",
        "Monitor historical accident-prone locations",
        "Review response-readiness arrangements",
    ],
    "HIGH RISK": [
        "Prioritize emergency preparedness for the identified area",
        "Review the availability of nearby emergency response resources",
        "Consider readiness coordination with relevant services",
        "Review suitable response routes and accessibility",
    ],
}


def normalize_risk_category(risk_category: str) -> str:
    val = (risk_category or "LOW RISK").strip().upper()
    if val in {"LOW RISK", "MEDIUM RISK", "HIGH RISK"}:
        return val
    if "HIGH" in val:
        return "HIGH RISK"
    if "MEDIUM" in val or "MOD" in val:
        return "MEDIUM RISK"
    return "LOW RISK"


def get_stakeholder_guidance(
    risk_category: str,
    active_role: str | None = None,
) -> dict[str, Any]:
    """
    Return strictly role-scoped recommendations:
      - `guest` / `general_public` receive ONLY public road-safety guidance (zero restricted agency protocols).
      - `traffic_police`, `emergency_services`, and `administrator` receive operational guidance.
    """
    tier = normalize_risk_category(risk_category)
    role_norm = (active_role or "guest").strip().lower()

    public_block = {
        "role_key": "general_public",
        "role_title": "General Public",
        "card_title": "PUBLIC ROAD SAFETY RECOMMENDATIONS",
        "recommendations": list(GENERAL_PUBLIC_GUIDANCE[tier]),
        "all_tiers": GENERAL_PUBLIC_GUIDANCE,
    }
    tp_block = {
        "role_key": "traffic_police",
        "role_title": "Traffic Police",
        "card_title": "TRAFFIC POLICE ACTION GUIDANCE",
        "recommendations": list(TRAFFIC_POLICE_GUIDANCE[tier]),
        "all_tiers": TRAFFIC_POLICE_GUIDANCE,
    }
    ems_block = {
        "role_key": "emergency_services",
        "role_title": "Emergency Services",
        "card_title": "EMERGENCY SERVICES ACTION GUIDANCE",
        "recommendations": list(EMERGENCY_SERVICES_GUIDANCE[tier]),
        "all_tiers": EMERGENCY_SERVICES_GUIDANCE,
    }

    if role_norm in {"guest", "general_public"}:
        return {
            "risk_category": tier,
            "active_role": role_norm,
            "primary_guidance": public_block,
            "general_public": public_block,
            "operational_disclaimer": (
                "Advisories provide historical-data road safety context for normal travel awareness "
                "and do not represent real-time traffic alerts."
            ),
        }

    primary_block = (
        ems_block
        if role_norm == "emergency_services"
        else public_block
        if role_norm == "administrator"
        else tp_block
    )

    return {
        "risk_category": tier,
        "active_role": role_norm,
        "primary_guidance": primary_block,
        "general_public": public_block,
        "traffic_police": tp_block,
        "emergency_services": ems_block,
        "operational_disclaimer": (
            "Guidance supports preparedness and operational planning using historical US Accidents trends. "
            "It does not reflect live dispatch status, real-time crash detection, or live unit availability."
        ),
    }
