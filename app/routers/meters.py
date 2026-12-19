"""Meters and manual meter readings.

These back the mobile app's Dashboard, Meters and Analytics tabs, which until
now kept meters and readings only on the phone. Every route is scoped to the
logged-in user: another user's meter is reported as not found.
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_by_id, get_db
from ..deps import get_current_user
from ..models import Meter, Reading, User
from ..schemas import (
    MeterCreate,
    MeterOut,
    MeterUpdate,
    ReadingCreate,
    ReadingOut,
    ReadingUpdate,
)

router = APIRouter(prefix="/meters", tags=["meters"])

# Allow a little clock difference between the phone and the server.
_FUTURE_TOLERANCE = timedelta(days=1)


def _as_utc(value: datetime) -> datetime:
    """Treat naive datetimes as UTC so comparisons work on SQLite and PostgreSQL."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _get_owned_meter(db: Session, meter_id: int, user: User) -> Meter:
    meter = get_by_id(db, Meter, meter_id)
    if meter is None or meter.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "meter_not_found", "message": "Meter not found"},
        )
    return meter


def _ensure_unique_meter_number(
    db: Session, user: User, meter_number: str | None, exclude_id: int | None = None
) -> None:
    if not meter_number:
        return
    query = select(Meter).where(
        Meter.user_id == user.id,
        func.lower(Meter.meter_number) == meter_number.lower(),
    )
    if exclude_id is not None:
        query = query.where(Meter.id != exclude_id)
    if db.scalar(query) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "duplicate_meter_number",
                "message": f"You already have a meter with number {meter_number}",
            },
        )


def _ensure_reading_fits(
    db: Session,
    meter: Meter,
    value: float,
    recorded_at: datetime,
    exclude_id: int | None = None,
) -> None:
    if recorded_at > datetime.now(timezone.utc) + _FUTURE_TOLERANCE:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "reading_in_future",
                "message": "The reading date cannot be in the future",
            },
        )

    # A meter only counts up: the new value must fit between the readings
    # taken before and after it.
    query = select(Reading).where(Reading.meter_id == meter.id)
    if exclude_id is not None:
        query = query.where(Reading.id != exclude_id)
    existing = db.scalars(query).all()
    earlier = [r for r in existing if _as_utc(r.recorded_at) <= recorded_at]
    later = [r for r in existing if _as_utc(r.recorded_at) > recorded_at]
    previous = max(earlier, key=lambda r: (_as_utc(r.recorded_at), r.id), default=None)
    following = min(later, key=lambda r: (_as_utc(r.recorded_at), r.id), default=None)

    if previous is not None and value < previous.reading:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "reading_decreased",
                "message": (
                    f"Reading {value:g} is lower than the earlier reading "
                    f"{previous.reading:g}"
                ),
                "previous_reading": previous.reading,
            },
        )
    if following is not None and value > following.reading:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "reading_exceeds_later",
                "message": (
                    f"Reading {value:g} is higher than the later reading "
                    f"{following.reading:g}"
                ),
                "next_reading": following.reading,
            },
        )


def _get_meter_reading(db: Session, meter: Meter, reading_id: int) -> Reading:
    reading = get_by_id(db, Reading, reading_id)
    if reading is None or reading.meter_id != meter.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "reading_not_found", "message": "Reading not found"},
        )
    return reading


# --- Meters ---

@router.get("", response_model=list[MeterOut])
def list_meters(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(Meter)
        .where(Meter.user_id == current_user.id)
        .order_by(Meter.created_at.asc(), Meter.id.asc())
    ).all()


@router.post("", status_code=status.HTTP_201_CREATED, response_model=MeterOut)
def create_meter(
    payload: MeterCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_unique_meter_number(db, current_user, payload.meter_number)
    meter = Meter(
        user_id=current_user.id,
        name=payload.name,
        meter_number=payload.meter_number,
        safe_limit=payload.safe_limit,
        billing_cycle_start_day=payload.billing_cycle_start_day,
    )
    db.add(meter)
    db.commit()
    db.refresh(meter)
    return meter


@router.get("/{meter_id}", response_model=MeterOut)
def get_meter(
    meter_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_owned_meter(db, meter_id, current_user)


@router.patch("/{meter_id}", response_model=MeterOut)
def update_meter(
    meter_id: int,
    payload: MeterUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    meter = _get_owned_meter(db, meter_id, current_user)
    changes = payload.model_dump(exclude_unset=True)
    if "meter_number" in changes:
        changes["meter_number"] = changes["meter_number"] or None
        _ensure_unique_meter_number(
            db, current_user, changes["meter_number"], exclude_id=meter.id
        )
    for field in ("name", "safe_limit", "billing_cycle_start_day"):
        if field in changes and changes[field] is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": "validation_error", "message": f"{field} cannot be null"},
            )
    for field, value in changes.items():
        setattr(meter, field, value)
    meter.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(meter)
    return meter


@router.delete("/{meter_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_meter(
    meter_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    meter = _get_owned_meter(db, meter_id, current_user)
    db.delete(meter)  # readings are removed by the cascade
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Readings ---

@router.get("/{meter_id}/readings", response_model=list[ReadingOut])
def list_readings(
    meter_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    meter = _get_owned_meter(db, meter_id, current_user)
    return db.scalars(
        select(Reading)
        .where(Reading.meter_id == meter.id)
        .order_by(Reading.recorded_at.asc(), Reading.id.asc())
    ).all()


@router.post(
    "/{meter_id}/readings",
    status_code=status.HTTP_201_CREATED,
    response_model=ReadingOut,
)
def create_reading(
    meter_id: int,
    payload: ReadingCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    meter = _get_owned_meter(db, meter_id, current_user)
    recorded_at = _as_utc(payload.recorded_at)
    _ensure_reading_fits(db, meter, payload.reading, recorded_at)
    reading = Reading(meter_id=meter.id, reading=payload.reading, recorded_at=recorded_at)
    db.add(reading)
    meter.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(reading)
    return reading


@router.patch("/{meter_id}/readings/{reading_id}", response_model=ReadingOut)
def update_reading(
    meter_id: int,
    reading_id: int,
    payload: ReadingUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    meter = _get_owned_meter(db, meter_id, current_user)
    reading = _get_meter_reading(db, meter, reading_id)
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


@router.delete(
    "/{meter_id}/readings/{reading_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_reading(
    meter_id: int,
    reading_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    meter = _get_owned_meter(db, meter_id, current_user)
    reading = _get_meter_reading(db, meter, reading_id)
    db.delete(reading)
    meter.updated_at = datetime.now(timezone.utc)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
