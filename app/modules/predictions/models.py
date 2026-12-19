"""Saved forecasts and the real bill they are compared with."""
from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base, utcnow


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
