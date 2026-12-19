"""Database queries for saved forecasts."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.predictions.models import Prediction


def get_for_month(db: Session, user_id: int, month: str) -> Prediction | None:
    return db.scalar(
        select(Prediction).where(
            Prediction.user_id == user_id, Prediction.target_month == month
        )
    )


def list_for_user(db: Session, user_id: int) -> list[Prediction]:
    return list(db.scalars(select(Prediction).where(Prediction.user_id == user_id)).all())


def add(db: Session, prediction: Prediction) -> None:
    db.add(prediction)
