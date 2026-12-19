"""Usage alerts and model versions."""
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

from app.core.database import Base, utcnow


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
