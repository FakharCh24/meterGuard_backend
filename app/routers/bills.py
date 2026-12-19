from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Bill, Prediction, User
from ..schemas import BillActual, BillActualResult, BillCreate, BillOut

router = APIRouter(prefix="/bills", tags=["bills"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=BillOut)
def create_bill(
    payload: BillCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    duplicate = db.scalar(
        select(Bill).where(
            Bill.user_id == current_user.id,
            Bill.billing_month == payload.billing_month,
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "duplicate_month",
                "message": f"A bill for {payload.billing_month} already exists",
            },
        )
    bill = Bill(
        user_id=current_user.id,
        billing_month=payload.billing_month,
        units=payload.units,
        amount_paid=payload.amount_paid,
    )
    db.add(bill)
    db.commit()
    db.refresh(bill)
    return bill


@router.get("", response_model=list[BillOut])
def list_bills(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bills = db.scalars(
        select(Bill).where(Bill.user_id == current_user.id).order_by(Bill.billing_month.desc())
    ).all()
    return bills


@router.post("/{bill_id}/actual", response_model=BillActualResult)
def confirm_actual_bill(
    bill_id: int,
    payload: BillActual,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bill = db.get(Bill, bill_id)
    if bill is None or bill.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "bill_not_found", "message": "Bill not found"},
        )

    bill.units = payload.actual_units
    if payload.actual_amount is not None:
        bill.amount_paid = payload.actual_amount
    bill.is_confirmed = True
    bill.confirmed_at = datetime.now(timezone.utc)

    prediction_info = None
    prediction = db.scalar(
        select(Prediction).where(
            Prediction.user_id == current_user.id,
            Prediction.target_month == bill.billing_month,
        )
    )
    if prediction is not None:
        prediction.actual_units = payload.actual_units
        prediction.actual_bill = payload.actual_amount
        prediction.prediction_error = round(payload.actual_units - prediction.predicted_units, 3)
        prediction.actualized_at = datetime.now(timezone.utc)
        prediction_info = {
            "id": prediction.id,
            "target_month": prediction.target_month,
            "predicted_units": prediction.predicted_units,
            "actual_units": prediction.actual_units,
            "prediction_error": prediction.prediction_error,
        }

    db.commit()
    db.refresh(bill)
    return BillActualResult(bill=bill, prediction=prediction_info)
