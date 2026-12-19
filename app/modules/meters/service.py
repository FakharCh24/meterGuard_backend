"""Rules for meters and manual readings.

Every function takes the user's id: another user's meter is reported as not found.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.meters import repository
from app.modules.meters.models import Meter, Reading
from app.modules.meters.schemas import (
    MeterCreate,
    MeterUpdate,
    ReadingCreate,
    ReadingUpdate,
)

# Allow a little clock difference between the phone and the server.
_FUTURE_TOLERANCE = timedelta(days=1)


# --- Meters ---

def list_meters(db: Session, user_id: int) -> list[Meter]:
    return repository.list_meters(db, user_id)


def get_meter(db: Session, user_id: int, meter_id: int) -> Meter:
    meter = repository.get_meter(db, meter_id)
    if meter is None or meter.user_id != user_id:
        raise AppError(404, "meter_not_found", "Meter not found")
    return meter


def create_meter(db: Session, user_id: int, payload: MeterCreate) -> Meter:
    _ensure_unique_meter_number(db, user_id, payload.meter_number)
    meter = Meter(
        user_id=user_id,
        name=payload.name,
        meter_number=payload.meter_number,
        safe_limit=payload.safe_limit,
        billing_cycle_start_day=payload.billing_cycle_start_day,
    )
    repository.add(db, meter)
    db.commit()
    db.refresh(meter)
    return meter


def update_meter(db: Session, user_id: int, meter_id: int, payload: MeterUpdate) -> Meter:
    meter = get_meter(db, user_id, meter_id)
    changes = payload.model_dump(exclude_unset=True)
    if "meter_number" in changes:
        changes["meter_number"] = changes["meter_number"] or None
        _ensure_unique_meter_number(
            db, user_id, changes["meter_number"], exclude_id=meter.id
        )
    for field in ("name", "safe_limit", "billing_cycle_start_day"):
        if field in changes and changes[field] is None:
            raise AppError(422, "validation_error", f"{field} cannot be null")
    for field, value in changes.items():
        setattr(meter, field, value)
    meter.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(meter)
    return meter


def delete_meter(db: Session, user_id: int, meter_id: int) -> None:
    repository.delete(db, get_meter(db, user_id, meter_id))
    db.commit()


def _ensure_unique_meter_number(
    db: Session, user_id: int, meter_number: str | None, exclude_id: int | None = None
) -> None:
    if not meter_number:
        return
    if repository.find_by_number(db, user_id, meter_number, exclude_id) is not None:
        raise AppError(
            409,
            "duplicate_meter_number",
            f"You already have a meter with number {meter_number}",
        )


# --- Readings ---

def list_readings(db: Session, user_id: int, meter_id: int) -> list[Reading]:
    return repository.list_readings(db, get_meter(db, user_id, meter_id).id)


def create_reading(
    db: Session, user_id: int, meter_id: int, payload: ReadingCreate
) -> Reading:
    meter = get_meter(db, user_id, meter_id)
    recorded_at = _as_utc(payload.recorded_at)
    _ensure_reading_fits(db, meter, payload.reading, recorded_at)
    reading = Reading(meter_id=meter.id, reading=payload.reading, recorded_at=recorded_at)
    repository.add(db, reading)
    meter.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(reading)
    return reading


def update_reading(
    db: Session, user_id: int, meter_id: int, reading_id: int, payload: ReadingUpdate
) -> Reading:
    meter = get_meter(db, user_id, meter_id)
    reading = _get_reading(db, meter, reading_id)
    changes = payload.model_dump(exclude_unset=True)
    value = changes.get("reading", reading.reading)
    recorded_at = _as_utc(changes.get("recorded_at", reading.recorded_at))
    _ensure_reading_fits(db, meter, value, recorded_at, exclude_id=reading.id)

    reading.reading = value
    reading.recorded_at = recorded_at
    meter.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(reading)
    return reading


def delete_reading(db: Session, user_id: int, meter_id: int, reading_id: int) -> None:
    meter = get_meter(db, user_id, meter_id)
    repository.delete(db, _get_reading(db, meter, reading_id))
    meter.updated_at = datetime.now(timezone.utc)
    db.commit()


def _as_utc(value: datetime) -> datetime:
    """Treat naive datetimes as UTC so comparisons work on SQLite and PostgreSQL."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _get_reading(db: Session, meter: Meter, reading_id: int) -> Reading:
    reading = repository.get_reading(db, reading_id)
    if reading is None or reading.meter_id != meter.id:
        raise AppError(404, "reading_not_found", "Reading not found")
    return reading


def _ensure_reading_fits(
    db: Session,
    meter: Meter,
    value: float,
    recorded_at: datetime,
    exclude_id: int | None = None,
) -> None:
    """A meter only counts up: a value must fit between the readings around it."""
    if recorded_at > datetime.now(timezone.utc) + _FUTURE_TOLERANCE:
        raise AppError(422, "reading_in_future", "The reading date cannot be in the future")

    others = [r for r in repository.list_readings(db, meter.id) if r.id != exclude_id]
    earlier = [r for r in others if _as_utc(r.recorded_at) <= recorded_at]
    later = [r for r in others if _as_utc(r.recorded_at) > recorded_at]
    previous = earlier[-1] if earlier else None
    following = later[0] if later else None

    if previous is not None and value < previous.reading:
        raise AppError(
            422,
            "reading_decreased",
            f"Reading {value:g} is lower than the earlier reading {previous.reading:g}",
            previous_reading=previous.reading,
        )
    if following is not None and value > following.reading:
        raise AppError(
            422,
            "reading_exceeds_later",
            f"Reading {value:g} is higher than the later reading {following.reading:g}",
            next_reading=following.reading,
        )
