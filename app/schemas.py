import re
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


# --- Auth ---

def _clean_name(value: Optional[str]) -> str:
    value = (value or "").strip()
    if not value:
        raise ValueError("Name cannot be blank")
    return value


def _check_new_password(value: str) -> str:
    if not value.strip():
        raise ValueError("Password cannot be only spaces")
    return value


class UserCreate(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    household_size: int = Field(default=4, ge=1, le=50)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL_PATTERN.fullmatch(value):
            raise ValueError("Invalid email address")
        return value

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return _clean_name(value)

    @field_validator("password")
    @classmethod
    def password_not_blank(cls, value: str) -> str:
        return _check_new_password(value)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class UserUpdate(BaseModel):
    """Partial update: fields left out stay as they are."""

    name: Optional[str] = Field(default=None, max_length=120)
    household_size: Optional[int] = Field(default=None, ge=1, le=50)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> str:
        return _clean_name(value)

    @field_validator("household_size")
    @classmethod
    def not_null(cls, value):
        if value is None:
            raise ValueError("Cannot be null")
        return value


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)

    @field_validator("new_password")
    @classmethod
    def password_not_blank(cls, value: str) -> str:
        return _check_new_password(value)


class AccountDelete(BaseModel):
    password: str = Field(min_length=1, max_length=128)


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


class BillUpdate(BaseModel):
    """Partial update: fields left out stay as they are."""

    billing_month: Optional[str] = Field(default=None, pattern=MONTH_PATTERN)
    units: Optional[float] = Field(default=None, ge=0, le=100000)
    amount_paid: Optional[float] = Field(default=None, ge=0, le=10_000_000)

    @field_validator("billing_month", "units")
    @classmethod
    def not_null(cls, value):
        if value is None:
            raise ValueError("Cannot be null")
        return value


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


class SlabCharge(BaseModel):
    units: float
    rate_per_unit: float
    cost: float


class BillEstimate(BaseModel):
    units: float
    currency: str
    provider: str
    effective_date: Optional[str] = None
    energy_charge: float
    fixed_monthly_charge: float
    estimated_bill: float
    breakdown: list[SlabCharge]
    note: str


# --- Meters ---

class MeterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    meter_number: Optional[str] = Field(default=None, max_length=40)
    safe_limit: float = Field(default=200, gt=0, le=100000)
    billing_cycle_start_day: int = Field(default=1, ge=1, le=31)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be blank")
        return value

    @field_validator("meter_number")
    @classmethod
    def strip_meter_number(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        return value or None


class MeterUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    meter_number: Optional[str] = Field(default=None, max_length=40)
    safe_limit: Optional[float] = Field(default=None, gt=0, le=100000)
    billing_cycle_start_day: Optional[int] = Field(default=None, ge=1, le=31)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be blank")
        return value

    @field_validator("meter_number")
    @classmethod
    def strip_meter_number(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return value.strip()


class MeterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    meter_number: Optional[str]
    safe_limit: float
    billing_cycle_start_day: int
    created_at: datetime
    updated_at: datetime


# --- Readings ---

class ReadingCreate(BaseModel):
    reading: float = Field(ge=0, le=100_000_000)
    recorded_at: datetime


class ReadingUpdate(BaseModel):
    """Partial update: fields left out stay as they are."""

    reading: Optional[float] = Field(default=None, ge=0, le=100_000_000)
    recorded_at: Optional[datetime] = None

    @field_validator("reading", "recorded_at")
    @classmethod
    def not_null(cls, value):
        if value is None:
            raise ValueError("Cannot be null")
        return value


class ReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    meter_id: int
    reading: float
    recorded_at: datetime
    created_at: datetime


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


class PredictionHistoryItem(BaseModel):
    """One month on the actual-vs-predicted graph; a missing side is null."""

    month: str
    actual_units: Optional[float] = None
    predicted_units: Optional[float] = None
    difference: Optional[float] = None  # actual - predicted
    actual_bill: Optional[float] = None
    estimated_bill: Optional[float] = None
    is_confirmed: bool = False
    model_version: Optional[str] = None
    # True when the prediction was calculated later from the earlier bills, not
    # shown to the user before the month began.
    is_backfilled: bool = False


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


class AnomalyHistoryOut(AnomalyOut):
    resolved_at: Optional[datetime] = None  # null while the alert is still active


class AnomalyStatusUpdate(BaseModel):
    status: Literal["explained", "unexplained"]
