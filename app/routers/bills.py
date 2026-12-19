from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_by_id, get_db
from ..deps import get_current_user
from ..models import Bill, Prediction, User
from ..schemas import (
    BillActual,
    BillActualResult,
    BillCreate,
    BillEstimate,
    BillOut,
    BillUpdate,
)
from ..services.tariff import calculate_bill

router = APIRouter(prefix="/bills", tags=["bills"])

# Older months are almost certainly typing mistakes.
_OLDEST_MONTH = "2000-01"


def _get_owned_bill(db: Session, bill_id: int, user: User) -> Bill:
    bill = get_by_id(db, Bill, bill_id)
    if bill is None or bill.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "bill_not_found", "message": "Bill not found"},
        )
    return bill


def _ensure_month_in_range(billing_month: str) -> None:
    if billing_month < _OLDEST_MONTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "month_too_old",
                "message": f"{billing_month} is too old; bills start from {_OLDEST_MONTH}",
            },
        )
    # The server runs in UTC; +14h is the furthest-ahead time zone, so a user
    # whose local month has already started is never rejected.
    latest = (datetime.now(timezone.utc) + timedelta(hours=14)).strftime("%Y-%m")
    if billing_month > latest:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "future_month",
                "message": f"{billing_month} has not started yet; bills cannot be in the future",
            },
        )


def _ensure_month_free(
    db: Session, user: User, billing_month: str, exclude_id: int | None = None
) -> None:
    query = select(Bill).where(
        Bill.user_id == user.id, Bill.billing_month == billing_month
    )
    if exclude_id is not None:
        query = query.where(Bill.id != exclude_id)
    if db.scalar(query) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "duplicate_month",
                "message": f"A bill for {billing_month} already exists",
            },
        )


def _sync_prediction_feedback(
    db: Session, user: User, billing_month: str, bill: Bill | None
) -> Prediction | None:
    """Make the month's forecast record match its confirmed bill, if it has one."""
    prediction = db.scalar(
        select(Prediction).where(
            Prediction.user_id == user.id,
            Prediction.target_month == billing_month,
        )
    )
    if prediction is None:
        return None
    if bill is not None and bill.is_confirmed:
        prediction.actual_units = bill.units
        prediction.actual_bill = bill.amount_paid
        prediction.prediction_error = round(bill.units - prediction.predicted_units, 3)
        prediction.actualized_at = datetime.now(timezone.utc)
    else:
        prediction.actual_units = None
        prediction.actual_bill = None
        prediction.prediction_error = None
        prediction.actualized_at = None
    return prediction


@router.post("", status_code=status.HTTP_201_CREATED, response_model=BillOut)
def create_bill(
    payload: BillCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_month_in_range(payload.billing_month)
    _ensure_month_free(db, current_user, payload.billing_month)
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
    bill = _get_owned_bill(db, bill_id, current_user)
    changes = payload.model_dump(exclude_unset=True)
    old_month = bill.billing_month
    new_month = changes.get("billing_month", old_month)
    if new_month != old_month:
        _ensure_month_in_range(new_month)
        _ensure_month_free(db, current_user, new_month, exclude_id=bill.id)

    for field, value in changes.items():
        setattr(bill, field, value)
    if new_month != old_month:
        _sync_prediction_feedback(db, current_user, old_month, None)
    _sync_prediction_feedback(db, current_user, new_month, bill)
    db.commit()
    db.refresh(bill)
    return bill


@router.delete("/{bill_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_bill(
    bill_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bill = _get_owned_bill(db, bill_id, current_user)
    _sync_prediction_feedback(db, current_user, bill.billing_month, None)
    db.delete(bill)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{bill_id}/actual", response_model=BillActualResult)
def confirm_actual_bill(
    bill_id: int,
    payload: BillActual,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bill = _get_owned_bill(db, bill_id, current_user)

    bill.units = payload.actual_units
    if payload.actual_amount is not None:
        bill.amount_paid = payload.actual_amount
    bill.is_confirmed = True
    bill.confirmed_at = datetime.now(timezone.utc)

    prediction_info = None
    prediction = _sync_prediction_feedback(db, current_user, bill.billing_month, bill)
    if prediction is not None:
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
