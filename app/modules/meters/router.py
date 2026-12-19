from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_current_user
from app.modules.auth.models import User
from app.modules.meters import service
from app.modules.meters.schemas import (
    MeterCreate,
    MeterOut,
    MeterUpdate,
    ReadingCreate,
    ReadingOut,
    ReadingUpdate,
)

router = APIRouter(prefix="/meters", tags=["meters"])


# --- Meters ---

@router.get("", response_model=list[MeterOut])
def list_meters(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.list_meters(db, current_user.id)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=MeterOut)
def create_meter(
    payload: MeterCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.create_meter(db, current_user.id, payload)


@router.get("/{meter_id}", response_model=MeterOut)
def get_meter(
    meter_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.get_meter(db, current_user.id, meter_id)


@router.patch("/{meter_id}", response_model=MeterOut)
def update_meter(
    meter_id: int,
    payload: MeterUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.update_meter(db, current_user.id, meter_id, payload)


@router.delete("/{meter_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_meter(
    meter_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    service.delete_meter(db, current_user.id, meter_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Readings ---

@router.get("/{meter_id}/readings", response_model=list[ReadingOut])
def list_readings(
    meter_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.list_readings(db, current_user.id, meter_id)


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
    return service.create_reading(db, current_user.id, meter_id, payload)


@router.patch("/{meter_id}/readings/{reading_id}", response_model=ReadingOut)
def update_reading(
    meter_id: int,
    reading_id: int,
    payload: ReadingUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.update_reading(db, current_user.id, meter_id, reading_id, payload)


@router.delete(
    "/{meter_id}/readings/{reading_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_reading(
    meter_id: int,
    reading_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    service.delete_reading(db, current_user.id, meter_id, reading_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
