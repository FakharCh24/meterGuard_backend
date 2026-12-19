from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict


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
