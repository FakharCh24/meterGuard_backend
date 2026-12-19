"""The user account. Other modules' rows belong to a user and are deleted with it."""
from sqlalchemy import Column, DateTime, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base, utcnow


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
