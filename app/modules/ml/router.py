from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_current_user
from app.modules.auth.models import User
from app.modules.ml import service
from app.modules.ml.schemas import (
    AnomalyHistoryOut,
    AnomalyOut,
    AnomalyStatusUpdate,
    PredictionHistoryItem,
    PredictionResponse,
)

router = APIRouter(tags=["ml"])


@router.get("/predictions/next-month", response_model=PredictionResponse)
def predict_next_month(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.predict_next_month(db, current_user)


@router.get("/predictions/history", response_model=list[PredictionHistoryItem])
def prediction_history(
    months: int | None = Query(default=None, ge=1, le=120),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Actual and predicted units per month, oldest first, for the graph.

    Every month with a bill or a saved forecast is listed. Past months without a
    saved forecast get one calculated now and marked ``is_backfilled``.
    ``months`` keeps only the most recent entries.
    """
    return service.prediction_history(db, current_user, months)


@router.get("/anomalies", response_model=list[AnomalyOut])
def list_anomalies(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Alerts that are active right now."""
    return service.active_anomalies(db, current_user.id)


@router.get("/anomalies/history", response_model=list[AnomalyHistoryOut])
def anomaly_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Active alerts plus past ones that later checks no longer flag."""
    return service.anomaly_history(db, current_user.id)


@router.patch("/anomalies/{anomaly_id}", response_model=AnomalyOut)
def update_anomaly_status(
    anomaly_id: int,
    payload: AnomalyStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.update_anomaly_status(db, current_user.id, anomaly_id, payload.status)


@router.get("/model-info")
def model_info():
    return service.model_info()


@router.get("/health")
def health(db: Session = Depends(get_db)):
    return service.health(db)
