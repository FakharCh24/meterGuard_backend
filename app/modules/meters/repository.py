"""Database queries for meters and their readings."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_by_id
from app.modules.meters.models import Meter, Reading


def get_meter(db: Session, meter_id: int) -> Meter | None:
    return get_by_id(db, Meter, meter_id)


def list_meters(db: Session, user_id: int) -> list[Meter]:
    """The user's meters, oldest first."""
    return list(
        db.scalars(
            select(Meter)
            .where(Meter.user_id == user_id)
            .order_by(Meter.created_at.asc(), Meter.id.asc())
        ).all()
    )


def find_by_number(
    db: Session, user_id: int, meter_number: str, exclude_id: int | None = None
) -> Meter | None:
    query = select(Meter).where(
        Meter.user_id == user_id,
        func.lower(Meter.meter_number) == meter_number.lower(),
    )
    if exclude_id is not None:
        query = query.where(Meter.id != exclude_id)
    return db.scalar(query)


def get_reading(db: Session, reading_id: int) -> Reading | None:
    return get_by_id(db, Reading, reading_id)


def list_readings(db: Session, meter_id: int) -> list[Reading]:
    """The meter's readings, oldest first."""
    return list(
        db.scalars(
            select(Reading)
            .where(Reading.meter_id == meter_id)
            .order_by(Reading.recorded_at.asc(), Reading.id.asc())
        ).all()
    )


def add(db: Session, item: Meter | Reading) -> None:
    db.add(item)


def delete(db: Session, item: Meter | Reading) -> None:
    """Deleting a meter also deletes its readings (cascade)."""
    db.delete(item)
