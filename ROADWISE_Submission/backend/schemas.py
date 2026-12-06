"""
Pydantic v2 validation schemas for ROADWISE Multi-Role RBAC + 2-Input US Accidents endpoints.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RoleLiteral = Literal["general_public", "traffic_police", "emergency_services", "administrator"]
AdminManageableRoleLiteral = Literal["general_public", "traffic_police", "emergency_services"]


class PublicRegisterRequest(BaseModel):
    """Public registration strictly captures full_name, email, password, confirm_password."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=180)
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def norm_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        local, _, domain = cleaned.partition("@")
        if not local or "." not in domain:
            raise ValueError("Please enter a valid email address.")
        return cleaned

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @model_validator(mode="after")
    def passwords_match(self) -> "PublicRegisterRequest":
        if self.password != self.confirm_password:
            raise ValueError("Password and confirmation password do not match.")
        return self


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=180)
    password: str = Field(..., min_length=4, max_length=128)

    @field_validator("email")
    @classmethod
    def norm_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned:
            raise ValueError("Please enter a valid email address.")
        return cleaned


class UserPublic(BaseModel):
    user_id: int
    full_name: str
    email: str
    role: RoleLiteral
    role_display: str
    dashboard_url: str
    is_active: bool
    created_at: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserPublic


class AdminUserCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=180)
    password: str = Field(..., min_length=8, max_length=128)
    role: AdminManageableRoleLiteral
    is_active: bool = True

    @field_validator("email")
    @classmethod
    def norm_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Please enter a valid email address.")
        return cleaned

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned


class AdminUserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    role: AdminManageableRoleLiteral | None = None
    is_active: bool | None = None


class SelectedPlacePayload(BaseModel):
    label: str = Field(..., min_length=2, max_length=256)
    display_name: str | None = Field(default=None, max_length=512)
    city: str = Field(..., min_length=1, max_length=128)
    county: str | None = Field(default=None, max_length=128)
    state: str = Field(..., min_length=2, max_length=32)
    lat: float = Field(..., ge=24.0, le=49.5)
    lng: float = Field(..., ge=-125.0, le=-66.5)
    timezone: str | None = Field(default=None, max_length=64)
    source: str | None = Field(default="selected_suggestion", max_length=64)


class PredictionRequest(BaseModel):
    """Strictly two user-facing inputs: Place and Date/Time (client roles ignored)."""

    place_query: str = Field(..., min_length=2, max_length=256)
    travel_datetime: str = Field(..., min_length=8, max_length=64)
    selected_place: SelectedPlacePayload | None = None

    @field_validator("place_query", "travel_datetime")
    @classmethod
    def strip_required(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("This field cannot be empty.")
        return cleaned


class PredictionFactor(BaseModel):
    factor: str
    value: str
    impact_direction: str
    detail: str


class HistoricalContext(BaseModel):
    radius_km: float
    nearby_accident_count: int
    nearby_high_severity_pct: float
    nearby_median_duration_min: float | None = None
    state_high_severity_pct: float
    severity_breakdown: dict[str, int]
    summary: str


class PredictionResponse(BaseModel):
    prediction_id: int | None = None
    report_id: str
    requested_by_role: str = "guest"
    saved_to_history: bool = False
    place_query: str
    resolved_address: str
    city: str
    county: str
    state: str
    start_lat: float
    start_lng: float
    timezone: str
    iana_timezone: str
    travel_datetime: str
    travel_datetime_display: str

    predicted_severity: int
    predicted_high_severity: int
    prediction_label: str
    risk_category: str
    confidence_score: float
    confidence_score_pct: float
    severe_risk_probability: float
    severe_risk_probability_pct: float
    class_probabilities: dict[str, float]
    calibration_verified: bool
    calibration_summary: str

    model_used: str
    model_version: str
    cluster_id: int | None = None
    cluster_profile_name: str | None = None
    cluster_risk_tier: str | None = None

    historical_context: HistoricalContext
    explanations: list[PredictionFactor]
    stakeholder_guidance: dict[str, Any]
    pdf_download_url: str | None = None
    disclaimer: str
    created_at: str


class HealthResponse(BaseModel):
    status: str
    database_connected: bool
    database_backend: str | None = None
    best_model_loaded: bool
    best_model_name: str | None = None
    best_model_version: str | None = None
    calibration_verified: bool = False
    clustering_model_loaded: bool
    n_clusters: int | None = None
    dataset_rows_loaded: int
    full_dataset_rows: int
    details: dict[str, Any]
