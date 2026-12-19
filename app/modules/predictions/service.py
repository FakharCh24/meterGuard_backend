"""Saved forecasts and how they compared with the real bill.

This module knows nothing about bills or models, so both the bills and the ml
module can use it without depending on each other in a circle. It never commits:
the caller saves the forecast together with its own changes.
"""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.modules.predictions import repository
from app.modules.predictions.models import Prediction


def list_for_user(db: Session, user_id: int) -> list[Prediction]:
    return repository.list_for_user(db, user_id)


def save_forecast(
    db: Session,
    user_id: int,
    month: str,
    predicted_units: float,
    estimated_bill: float,
    model_version: str,
) -> None:
    prediction = repository.get_for_month(db, user_id, month)
    if prediction is None:
        repository.add(
            db,
            Prediction(
                user_id=user_id,
                target_month=month,
                predicted_units=predicted_units,
                estimated_bill=estimated_bill,
                model_version=model_version,
            ),
        )
        return
    prediction.predicted_units = predicted_units
    prediction.estimated_bill = estimated_bill
    prediction.model_version = model_version
    prediction.created_at = datetime.now(timezone.utc)
    if prediction.actual_units is not None:
        prediction.prediction_error = round(prediction.actual_units - predicted_units, 3)


def record_actual(
    db: Session, user_id: int, month: str, units: float, amount: float | None
) -> Prediction | None:
    """Store the real bill next to the month's forecast, if there is one."""
    prediction = repository.get_for_month(db, user_id, month)
    if prediction is not None:
        prediction.actual_units = units
        prediction.actual_bill = amount
        prediction.prediction_error = round(units - prediction.predicted_units, 3)
        prediction.actualized_at = datetime.now(timezone.utc)
    return prediction


def clear_actual(db: Session, user_id: int, month: str) -> None:
    prediction = repository.get_for_month(db, user_id, month)
    if prediction is not None:
        prediction.actual_units = None
        prediction.actual_bill = None
        prediction.prediction_error = None
        prediction.actualized_at = None
