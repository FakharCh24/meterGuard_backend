from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
