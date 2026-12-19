"""Database queries for usage alerts, and the database health check."""
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.database import get_by_id
from app.modules.ml.models import AnomalyFlag


def get_flag(db: Session, flag_id: int) -> AnomalyFlag | None:
    return get_by_id(db, AnomalyFlag, flag_id)


def list_flags(db: Session, user_id: int, active_only: bool = False) -> list[AnomalyFlag]:
    """The user's alerts, newest month first."""
    query = select(AnomalyFlag).where(AnomalyFlag.user_id == user_id)
    if active_only:
        query = query.where(AnomalyFlag.resolved_at.is_(None))
    return list(db.scalars(query.order_by(AnomalyFlag.billing_month.desc())).all())


def add(db: Session, flag: AnomalyFlag) -> None:
    db.add(flag)


def delete(db: Session, flag: AnomalyFlag) -> None:
    db.delete(flag)


def database_is_up(db: Session) -> bool:
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
