from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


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
