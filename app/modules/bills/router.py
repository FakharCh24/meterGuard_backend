from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_current_user
from app.modules.auth.models import User
from app.modules.bills import service
from app.modules.bills.schemas import (
    BillActual,
    BillActualResult,
    BillCreate,
    BillEstimate,
    BillOut,
    BillUpdate,
)
from app.modules.bills.tariff import calculate_bill

router = APIRouter(prefix="/bills", tags=["bills"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=BillOut)
def create_bill(
    payload: BillCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.create_bill(db, current_user.id, payload)


@router.get("", response_model=list[BillOut])
def list_bills(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.list_bills(db, current_user.id)[::-1]  # newest first


@router.get("/calculate", response_model=BillEstimate)
def calculate(
    units: float = Query(ge=0, le=100000),
    current_user: User = Depends(get_current_user),
):
    """Estimate the bill for any number of units. Nothing is saved."""
    return {"units": units, **calculate_bill(units)}


@router.patch("/{bill_id}", response_model=BillOut)
def update_bill(
    bill_id: int,
    payload: BillUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.update_bill(db, current_user.id, bill_id, payload)


@router.delete("/{bill_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_bill(
    bill_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    service.delete_bill(db, current_user.id, bill_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{bill_id}/actual", response_model=BillActualResult)
def confirm_actual_bill(
    bill_id: int,
    payload: BillActual,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bill, prediction = service.confirm_actual(db, current_user.id, bill_id, payload)
    prediction_info = None
    if prediction is not None:
        prediction_info = {
            "id": prediction.id,
            "target_month": prediction.target_month,
            "predicted_units": prediction.predicted_units,
            "actual_units": prediction.actual_units,
            "prediction_error": prediction.prediction_error,
        }
    return BillActualResult(bill=bill, prediction=prediction_info)
