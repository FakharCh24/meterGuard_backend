from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


# --- Auth ---

class UserCreate(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    household_size: int = Field(default=4, ge=1, le=50)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or "." not in value.split("@")[-1]:
            raise ValueError("Invalid email address")
        return value


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    household_size: int


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Bills ---

class BillCreate(BaseModel):
    billing_month: str = Field(pattern=MONTH_PATTERN, examples=["2026-11"])
    units: float = Field(ge=0, le=100000)
    amount_paid: Optional[float] = Field(default=None, ge=0, le=10_000_000)


class BillActual(BaseModel):
    actual_units: float = Field(ge=0, le=100000)
    actual_amount: Optional[float] = Field(default=None, ge=0, le=10_000_000)


class BillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    billing_month: str
    units: float
    amount_paid: Optional[float]
    is_confirmed: bool
    confirmed_at: Optional[datetime]
    created_at: datetime


class BillActualResult(BaseModel):
    bill: BillOut
    prediction: Optional[dict] = None


# --- Predictions ---

class PredictionResponse(BaseModel):
    target_month: str
    predicted_units: float
    estimated_bill: dict
    model_version: str
    baseline_units: float
    last_month_units: float
    last_year_same_month: Optional[dict] = None
    history_months_used: int


# --- Anomalies ---

class AnomalyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    billing_month: str
    units: float
    anomaly_score: float
    status: Literal["explained", "unexplained"]
    explanation: str
    model_version: str
    detected_at: datetime


class AnomalyStatusUpdate(BaseModel):
    status: Literal["explained", "unexplained"]
