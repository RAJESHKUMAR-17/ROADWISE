"""
ReportLab PDF Generator for ROADWISE US Accidents Prediction Reports.

Generates a clean, professional multi-section PDF containing all 13 required sections:
1. Application title & ROADWISE branding
2. Unique Report ID
3. Prediction timestamp
4. Selected location & coordinates
5. Travel date and time (+ timezone)
6. Predicted severity level (1-4) & label
7. Predicted risk category (LOW RISK / MEDIUM RISK / HIGH RISK)
8. Model confidence / probability breakdown & calibration status
9. Historical accident risk context near the location
10. Key influencing factors
11. Traffic Police recommendations
12. Emergency Services recommendations
13. Historical-estimate & non-dispatch disclaimer
"""

from __future__ import annotations

import io
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

NAVY = colors.HexColor("#151e38")
SLATE_900 = colors.HexColor("#1e294b")
SLATE_600 = colors.HexColor("#475569")
SLATE_200 = colors.HexColor("#e2e8f0")
BG_SOFT = colors.HexColor("#f8fafc")
CORAL = colors.HexColor("#f06449")
RISK_HIGH = colors.HexColor("#dc2626")
RISK_MEDIUM = colors.HexColor("#d97706")
RISK_LOW = colors.HexColor("#16a34a")


def _risk_color(risk_category: str) -> colors.Color:
    rc = (risk_category or "").upper()
    if "HIGH" in rc:
        return RISK_HIGH
    if "MEDIUM" in rc:
        return RISK_MEDIUM
    return RISK_LOW


def generate_prediction_pdf(report_data: dict[str, Any]) -> bytes:
    """Build a ROADWISE prediction report PDF in memory and return PDF bytes."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"ROADWISE Risk Report {report_data.get('report_id', '')}",
        author="ROADWISE — Integrated Urban Risk Analytics System",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "RwTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=16,
        leading=20,
        textColor=colors.white,
        spaceAfter=2,
    )
    subtitle_style = ParagraphStyle(
        "RwSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#cbd5e1"),
    )
    section_style = ParagraphStyle(
        "RwSection",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        textColor=NAVY,
        spaceBefore=10,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "RwBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.2,
        leading=13,
        textColor=SLATE_900,
    )
    muted_style = ParagraphStyle(
        "RwMuted",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=SLATE_600,
    )
    disclaimer_style = ParagraphStyle(
        "RwDisclaimer",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.3,
        leading=11.5,
        textColor=SLATE_600,
    )

    story: list[Any] = []

    # 1. Branding Banner + Report ID & Timestamp
    header_table = Table(
        [
            [
                Paragraph("ROADWISE — Integrated Urban Risk Analytics System", title_style),
                Paragraph(
                    f"<b>Report ID:</b> {report_data.get('report_id', 'N/A')}<br/>"
                    f"<b>Generated:</b> {report_data.get('created_at_display', 'N/A')}",
                    ParagraphStyle(
                        "HdrMeta",
                        parent=subtitle_style,
                        alignment=2,
                    ),
                ),
            ],
            [
                Paragraph(
                    "US Accidents Predictive Severity & Stakeholder Preparedness Report",
                    subtitle_style,
                ),
                "",
            ],
        ],
        colWidths=[4.7 * inch, 2.5 * inch],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), NAVY),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
                ("SPAN", (0, 1), (1, 1)),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    story.append(header_table)
    story.append(Spacer(1, 10))

    # 2. Core Prediction Summary Card
    risk_cat = str(report_data.get("risk_category", "LOW RISK"))
    risk_col = _risk_color(risk_cat)
    sev = report_data.get("predicted_severity", "N/A")
    sev_label = report_data.get("prediction_label", "N/A")
    conf_pct = report_data.get("confidence_score_pct", 0.0)
    cal_verified = bool(report_data.get("calibration_verified", False))
    cal_note = "Sigmoid-calibrated (verified)" if cal_verified else "Uncalibrated model score"

    summary_rows = [
        [
            Paragraph("<b>Selected US Location</b>", body_style),
            Paragraph(str(report_data.get("resolved_address", "N/A")), body_style),
            Paragraph("<b>Predicted Severity</b>", body_style),
            Paragraph(f"<b>Severity {sev} / 4</b> ({sev_label})", body_style),
        ],
        [
            Paragraph("<b>City / County / State</b>", body_style),
            Paragraph(
                f"{report_data.get('city', '')}, {report_data.get('county', '')} County, "
                f"{report_data.get('state', '')} ({report_data.get('start_lat', 0):.4f}, {report_data.get('start_lng', 0):.4f})",
                body_style,
            ),
            Paragraph("<b>Risk Category</b>", body_style),
            Paragraph(f"<b><font color='{risk_col.hexval()}'>{risk_cat}</font></b>", body_style),
        ],
        [
            Paragraph("<b>Travel Date & Time</b>", body_style),
            Paragraph(
                f"{report_data.get('travel_datetime_display', 'N/A')} ({report_data.get('timezone', 'N/A')})",
                body_style,
            ),
            Paragraph("<b>Model Confidence</b>", body_style),
            Paragraph(f"<b>{conf_pct:.1f}%</b> ({cal_note})", body_style),
        ],
        [
            Paragraph("<b>Model Used</b>", body_style),
            Paragraph(
                f"{report_data.get('model_used', 'N/A')} ({report_data.get('model_version', '')})",
                body_style,
            ),
            Paragraph("<b>P(Severity 3-4)</b>", body_style),
            Paragraph(f"{report_data.get('severe_risk_probability_pct', 0.0):.1f}%", body_style),
        ],
    ]
    summary_table = Table(summary_rows, colWidths=[1.35 * inch, 2.35 * inch, 1.3 * inch, 2.2 * inch])
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), BG_SOFT),
                ("BOX", (0, 0), (-1, -1), 0.75, SLATE_200),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(summary_table)

    # 3. Class Probability Breakdown & Calibration Summary
    story.append(Paragraph("Severity Class Probability Breakdown & Calibration", section_style))
    probs = report_data.get("class_probabilities", {})
    prob_headers = ["Severity 1 (Minor)", "Severity 2 (Moderate)", "Severity 3 (Serious)", "Severity 4 (Severe)"]
    prob_vals = [
        f"{float(probs.get('1', 0.0)) * 100:.1f}%",
        f"{float(probs.get('2', 0.0)) * 100:.1f}%",
        f"{float(probs.get('3', 0.0)) * 100:.1f}%",
        f"{float(probs.get('4', 0.0)) * 100:.1f}%",
    ]
    prob_table = Table([prob_headers, prob_vals], colWidths=[1.8 * inch] * 4)
    prob_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 0.6, SLATE_200),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(prob_table)
    story.append(Spacer(1, 4))
    story.append(Paragraph(str(report_data.get("calibration_summary", "")), muted_style))

    # 4. Historical Accident Risk Context Near Location
    story.append(Paragraph("Historical Accident Risk Context Near Location", section_style))
    hist = report_data.get("historical_context") or {}
    cluster_txt = (
        f"Cluster {report_data.get('cluster_id')}: {report_data.get('cluster_profile_name')} ({report_data.get('cluster_risk_tier')})"
        if report_data.get("cluster_id") is not None
        else "Assigned via spatial-temporal lookup"
    )
    story.append(
        Paragraph(
            f"<b>Nearby Records ({hist.get('radius_km', 15)} km radius in modeling dataset):</b> "
            f"{int(hist.get('nearby_accident_count', 0)):,} historical accidents | "
            f"<b>Severe Share (Severity 3-4):</b> {float(hist.get('nearby_high_severity_pct', 0.0)):.1f}% | "
            f"<b>Median Clearance Time:</b> {hist.get('nearby_median_duration_min', 'N/A')} min | "
            f"<b>State Baseline Severe Share ({report_data.get('state', '')}):</b> {float(hist.get('state_high_severity_pct', 0.0)):.1f}%<br/>"
            f"<b>Nearest K-Means Risk Profile:</b> {cluster_txt}<br/>"
            f"<b>Summary:</b> {hist.get('summary', 'Evaluated from historical US Accidents records.')}",
            body_style,
        )
    )

    # 5. Key Influencing Factors
    story.append(Paragraph("Key Influencing Factors", section_style))
    factors = report_data.get("explanations") or []
    factor_rows = [["Factor", "Observed Input / Feature", "Signal", "Analytical Note"]]
    for f in factors[:6]:
        factor_rows.append(
            [
                Paragraph(f"<b>{f.get('factor', '')}</b>", body_style),
                Paragraph(str(f.get("value", "")), body_style),
                Paragraph(str(f.get("impact_direction", "")), body_style),
                Paragraph(str(f.get("detail", "")), body_style),
            ]
        )
    ftable = Table(factor_rows, colWidths=[1.3 * inch, 1.65 * inch, 1.0 * inch, 3.25 * inch])
    ftable.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SLATE_900),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("BOX", (0, 0), (-1, -1), 0.6, SLATE_200),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(ftable)

    # 6. Role-Appropriate Operational / Safety Guidance
    guidance = report_data.get("stakeholder_guidance") or {}
    active_role = str(guidance.get("active_role") or "").lower()

    if active_role == "general_public":
        pub_items = (guidance.get("general_public") or guidance.get("primary_guidance") or {}).get("recommendations", [])
        pub_bullets = "<br/>".join(f"&bull; {item}" for item in pub_items) or "&bull; Follow standard road safety practices"
        story.append(Paragraph("Road Safety Recommendations", section_style))
        sg_table = Table(
            [
                [Paragraph("<b>PUBLIC ROAD SAFETY RECOMMENDATIONS</b>", ParagraphStyle("PubH", parent=body_style, textColor=colors.white))],
                [Paragraph(pub_bullets, body_style)],
            ],
            colWidths=[7.2 * inch],
        )
        sg_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, 0), NAVY),
                    ("BACKGROUND", (0, 1), (0, 1), BG_SOFT),
                    ("BOX", (0, 0), (-1, -1), 0.75, SLATE_200),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, SLATE_200),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(sg_table)
    else:
        tp_items = (guidance.get("traffic_police") or {}).get("recommendations", [])
        ems_items = (guidance.get("emergency_services") or {}).get("recommendations", [])

        tp_bullets = "<br/>".join(f"&bull; {item}" for item in tp_items) or "&bull; Standard monitoring"
        ems_bullets = "<br/>".join(f"&bull; {item}" for item in ems_items) or "&bull; Standard readiness"

        story.append(Paragraph("Stakeholder Operational Guidance", section_style))
        sg_table = Table(
            [
                [
                    Paragraph("<b>TRAFFIC POLICE ACTION GUIDANCE</b>", ParagraphStyle("TpH", parent=body_style, textColor=colors.white)),
                    Paragraph("<b>EMERGENCY SERVICES ACTION GUIDANCE</b>", ParagraphStyle("EmsH", parent=body_style, textColor=colors.white)),
                ],
                [
                    Paragraph(tp_bullets, body_style),
                    Paragraph(ems_bullets, body_style),
                ],
            ],
            colWidths=[3.6 * inch, 3.6 * inch],
        )
        sg_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, 0), NAVY),
                    ("BACKGROUND", (1, 0), (1, 0), CORAL),
                    ("BACKGROUND", (0, 1), (-1, 1), BG_SOFT),
                    ("BOX", (0, 0), (-1, -1), 0.75, SLATE_200),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, SLATE_200),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(sg_table)
    story.append(Spacer(1, 10))
    story.append(HRFlowable(width="100%", thickness=0.6, color=SLATE_200))
    story.append(Spacer(1, 5))

    # 7. Disclaimer
    story.append(
        Paragraph(
            "<b>Disclaimer:</b> This report presents a historical-data-based severity and risk estimate derived "
            "exclusively from the US Accidents dataset (sobhanmoosavi/us-accidents) using geographic location and "
            "temporal patterns. It is NOT a live traffic crash detection alert, real-time weather/telemetry feed, or "
            "automated unit dispatch instruction, and does not verify real-time patrol or ambulance availability.",
            disclaimer_style,
        )
    )

    doc.build(story)
    return buf.getvalue()
