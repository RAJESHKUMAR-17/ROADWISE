"""
SQLAlchemy ORM tables for MySQL database `urban_risk_analytics` (US Accidents + Multi-Role RBAC):
    1. users (general_public, traffic_police, emergency_services, administrator)
    2. revoked_tokens
    3. activity_logs
    4. model_metrics
    5. cluster_profiles
    6. prediction_history
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from backend.database import Base

ALLOWED_USER_ROLES = (
    "general_public",
    "traffic_police",
    "emergency_services",
    "administrator",
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """Stores ROADWISE authenticated users across all 4 server-enforced roles."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('general_public', 'traffic_police', 'emergency_services', 'administrator')",
            name="ck_users_valid_role",
        ),
    )

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(180), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    predictions: Mapped[list["PredictionHistory"]] = relationship(back_populates="user_ref")

    @validates("role")
    def validate_role(self, _key: str, value: str) -> str:
        norm = (value or "").strip().lower()
        if norm not in ALLOWED_USER_ROLES:
            raise ValueError(f"Invalid role '{value}'. Must be one of {ALLOWED_USER_ROLES}.")
        return norm

    @validates("email")
    def normalize_email(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip().lower()
        if "@" not in cleaned or len(cleaned) < 5:
            raise ValueError("A valid email address is required.")
        return cleaned


class RevokedToken(Base):
    """Stores explicitly logged-out JWT IDs (`jti`) until expiration."""

    __tablename__ = "revoked_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    jti: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ActivityLog(Base):
    """Records auditable application security and operational events in MySQL."""

    __tablename__ = "activity_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_email: Mapped[str | None] = mapped_column(String(180), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(32), default="guest", index=True, nullable=False)
    action: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    target_resource: Mapped[str | None] = mapped_column(String(180), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="success", nullable=False)
    detail: Mapped[str | None] = mapped_column(String(512), nullable=True)


class ModelMetric(Base):
    """Stores trained 2-input US Accidents multi-class model evaluation metrics."""

    __tablename__ = "model_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    model_name: Mapped[str] = mapped_column(String(128))
    model_version: Mapped[str] = mapped_column(String(64))
    is_best_model: Mapped[bool] = mapped_column(Boolean, default=False)
    cv_f1_score: Mapped[float] = mapped_column(Float)
    val_accuracy: Mapped[float] = mapped_column(Float)
    val_precision: Mapped[float] = mapped_column(Float)
    val_recall: Mapped[float] = mapped_column(Float)
    val_f1_score: Mapped[float] = mapped_column(Float)
    val_f1_macro: Mapped[float] = mapped_column(Float, default=0.0)
    val_roc_auc: Mapped[float] = mapped_column(Float)
    val_selection_score: Mapped[float] = mapped_column(Float)
    test_accuracy: Mapped[float] = mapped_column(Float)
    test_precision: Mapped[float] = mapped_column(Float)
    test_recall: Mapped[float] = mapped_column(Float)
    test_f1_score: Mapped[float] = mapped_column(Float)
    test_f1_macro: Mapped[float] = mapped_column(Float, default=0.0)
    test_roc_auc: Mapped[float] = mapped_column(Float)
    best_params_json: Mapped[str] = mapped_column(Text)
    confusion_matrix_json: Mapped[str] = mapped_column(Text)
    calibration_json: Mapped[str] = mapped_column(Text, default="{}")
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    predictions: Mapped[list["PredictionHistory"]] = relationship(back_populates="model_ref")


class ClusterProfile(Base):
    """Stores discovered K-Means US accident cluster profiles and quality metrics."""

    __tablename__ = "cluster_profiles"

    cluster_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    profile_name: Mapped[str] = mapped_column(String(200))
    risk_tier: Mapped[str] = mapped_column(String(32), index=True)
    description: Mapped[str] = mapped_column(Text)
    accident_count: Mapped[int] = mapped_column(Integer)
    volume_pct: Mapped[float] = mapped_column(Float)
    high_severity_count: Mapped[int] = mapped_column(Integer)
    high_severity_pct: Mapped[float] = mapped_column(Float)
    median_duration_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    median_visibility_mi: Mapped[float] = mapped_column(Float)
    junction_pct: Mapped[float] = mapped_column(Float)
    traffic_signal_pct: Mapped[float] = mapped_column(Float)
    top_state: Mapped[str] = mapped_column(String(16))
    top_weather: Mapped[str] = mapped_column(String(64))
    top_city: Mapped[str] = mapped_column(String(128))
    centroid_lat: Mapped[float] = mapped_column(Float)
    centroid_lng: Mapped[float] = mapped_column(Float)
    silhouette_score: Mapped[float] = mapped_column(Float)
    davies_bouldin_index: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    predictions: Mapped[list["PredictionHistory"]] = relationship(back_populates="cluster_ref")


class PredictionHistory(Base):
    """Stores 2-input (Place + Date/Time) US accident severity predictions with strict ownership."""

    __tablename__ = "prediction_history"
    __table_args__ = (
        Index("ix_prediction_history_role_user", "requested_by_role", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True, index=True
    )
    requested_by_role: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)

    place_query: Mapped[str] = mapped_column(String(256))
    resolved_address: Mapped[str] = mapped_column(String(512))
    travel_datetime: Mapped[str] = mapped_column(String(64))
    timezone: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(16), index=True)
    county: Mapped[str] = mapped_column(String(128))
    city: Mapped[str] = mapped_column(String(128), index=True)
    start_lat: Mapped[float] = mapped_column(Float)
    start_lng: Mapped[float] = mapped_column(Float)
    start_hour: Mapped[int] = mapped_column(Integer)
    start_dayofweek: Mapped[int] = mapped_column(Integer)
    start_month: Mapped[int] = mapped_column(Integer)

    predicted_severity: Mapped[int] = mapped_column(Integer, index=True)
    predicted_high_severity: Mapped[int] = mapped_column(Integer, index=True)
    prediction_label: Mapped[str] = mapped_column(String(96))
    high_severity_probability: Mapped[float] = mapped_column(Float, index=True)
    confidence_score: Mapped[float] = mapped_column(Float)
    calibration_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    class_probabilities_json: Mapped[str] = mapped_column(Text)
    risk_category: Mapped[str] = mapped_column(String(32), index=True)

    model_metric_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("model_metrics.id"), nullable=True
    )
    model_name: Mapped[str] = mapped_column(String(128))
    model_version: Mapped[str] = mapped_column(String(64))

    cluster_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("cluster_profiles.cluster_id"), nullable=True
    )
    cluster_profile_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    historical_context_json: Mapped[str] = mapped_column(Text)
    explanation_json: Mapped[str] = mapped_column(Text)
    stakeholder_guidance_json: Mapped[str] = mapped_column(Text)

    user_ref: Mapped[User | None] = relationship(back_populates="predictions")
    model_ref: Mapped[ModelMetric | None] = relationship(back_populates="predictions")
    cluster_ref: Mapped[ClusterProfile | None] = relationship(back_populates="predictions")
