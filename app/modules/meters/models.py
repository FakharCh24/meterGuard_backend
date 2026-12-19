"""Meters and their manual readings."""
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base, utcnow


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
