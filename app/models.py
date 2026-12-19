from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    hashed_password = Column(String(255), nullable=False)
    household_size = Column(Integer, nullable=False, default=4)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    bills = relationship("Bill", back_populates="user", cascade="all, delete-orphan")
    predictions = relationship(
        "Prediction", back_populates="user", cascade="all, delete-orphan"
    )
    anomalies = relationship(
        "AnomalyFlag", back_populates="user", cascade="all, delete-orphan"
    )
    meters = relationship("Meter", back_populates="user", cascade="all, delete-orphan")


class Bill(Base):
    __tablename__ = "bills"
    __table_args__ = (UniqueConstraint("user_id", "billing_month", name="uq_bill_month"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    billing_month = Column(String(7), nullable=False)  # YYYY-MM
    units = Column(Float, nullable=False)
    amount_paid = Column(Float, nullable=True)
    is_confirmed = Column(Boolean, nullable=False, default=False)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    user = relationship("User", back_populates="bills")


class Meter(Base):
    """An electricity meter tracked by the user (synced from the mobile app)."""

    __tablename__ = "meters"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    meter_number = Column(String(40), nullable=True)
    safe_limit = Column(Float, nullable=False, default=200.0)
    billing_cycle_start_day = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    user = relationship("User", back_populates="meters")
    readings = relationship(
        "Reading", back_populates="meter", cascade="all, delete-orphan"
    )


class Reading(Base):
    """A manual meter reading (cumulative kWh shown on the meter)."""

    __tablename__ = "readings"

    id = Column(Integer, primary_key=True, index=True)
    meter_id = Column(Integer, ForeignKey("meters.id"), nullable=False, index=True)
    reading = Column(Float, nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    meter = relationship("Meter", back_populates="readings")


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        UniqueConstraint("user_id", "target_month", name="uq_prediction_month"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    target_month = Column(String(7), nullable=False)  # YYYY-MM
    predicted_units = Column(Float, nullable=False)
    estimated_bill = Column(Float, nullable=False)
    model_version = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    actual_units = Column(Float, nullable=True)
    actual_bill = Column(Float, nullable=True)
    prediction_error = Column(Float, nullable=True)
    actualized_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="predictions")


class AnomalyFlag(Base):
    __tablename__ = "anomaly_flags"
    __table_args__ = (
        UniqueConstraint("user_id", "billing_month", name="uq_anomaly_month"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    billing_month = Column(String(7), nullable=False)
    units = Column(Float, nullable=False)
    anomaly_score = Column(Float, nullable=False)
    status = Column(String(16), nullable=False, default="unexplained")
    explanation = Column(Text, nullable=False)
    model_version = Column(String(32), nullable=False)
    detected_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    # Set when a later check no longer finds the month unusual; kept for history.
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="anomalies")


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id = Column(Integer, primary_key=True, index=True)
    model_name = Column(String(64), nullable=False, index=True)
    version = Column(String(32), nullable=False)
    algorithm = Column(String(64), nullable=False)
    is_active = Column(Boolean, nullable=False, default=False)
    metrics_json = Column(Text, nullable=False, default="{}")
    dataset_rows = Column(Integer, nullable=False, default=0)
    trained_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    notes = Column(Text, nullable=True)
