"""Rules for monthly bills."""
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.bills import repository
from app.modules.bills.models import Bill
from app.modules.bills.schemas import BillActual, BillCreate, BillUpdate
from app.modules.predictions import service as predictions
from app.modules.predictions.models import Prediction

# Older months are almost certainly typing mistakes.
_OLDEST_MONTH = "2000-01"


def list_bills(db: Session, user_id: int) -> list[Bill]:
    """The user's bills, oldest month first."""
    return repository.list_for_user(db, user_id)


def create_bill(db: Session, user_id: int, payload: BillCreate) -> Bill:
    _ensure_month_in_range(payload.billing_month)
    _ensure_month_free(db, user_id, payload.billing_month)
    bill = Bill(
        user_id=user_id,
        billing_month=payload.billing_month,
        units=payload.units,
        amount_paid=payload.amount_paid,
    )
    repository.add(db, bill)
    db.commit()
    db.refresh(bill)
    return bill


def update_bill(db: Session, user_id: int, bill_id: int, payload: BillUpdate) -> Bill:
    bill = _get_owned_bill(db, user_id, bill_id)
    changes = payload.model_dump(exclude_unset=True)
    old_month = bill.billing_month
    new_month = changes.get("billing_month", old_month)
    if new_month != old_month:
        _ensure_month_in_range(new_month)
        _ensure_month_free(db, user_id, new_month)

    for field, value in changes.items():
        setattr(bill, field, value)
    if new_month != old_month:
        predictions.clear_actual(db, user_id, old_month)
    _sync_forecast(db, bill)
    db.commit()
    db.refresh(bill)
    return bill


def delete_bill(db: Session, user_id: int, bill_id: int) -> None:
    bill = _get_owned_bill(db, user_id, bill_id)
    predictions.clear_actual(db, user_id, bill.billing_month)
    repository.delete(db, bill)
    db.commit()


def confirm_actual(
    db: Session, user_id: int, bill_id: int, payload: BillActual
) -> tuple[Bill, Prediction | None]:
    """Mark a bill as the real one and compare it with that month's forecast."""
    bill = _get_owned_bill(db, user_id, bill_id)
    bill.units = payload.actual_units
    if payload.actual_amount is not None:
        bill.amount_paid = payload.actual_amount
    bill.is_confirmed = True
    bill.confirmed_at = datetime.now(timezone.utc)
    prediction = _sync_forecast(db, bill)
    db.commit()
    db.refresh(bill)
    return bill, prediction


def _get_owned_bill(db: Session, user_id: int, bill_id: int) -> Bill:
    bill = repository.get(db, bill_id)
    if bill is None or bill.user_id != user_id:
        raise AppError(404, "bill_not_found", "Bill not found")
    return bill


def _ensure_month_in_range(month: str) -> None:
    if month < _OLDEST_MONTH:
        raise AppError(
            422, "month_too_old", f"{month} is too old; bills start from {_OLDEST_MONTH}"
        )
    # The server runs in UTC; +14h is the furthest-ahead time zone, so a user
    # whose local month has already started is never rejected.
    latest = (datetime.now(timezone.utc) + timedelta(hours=14)).strftime("%Y-%m")
    if month > latest:
        raise AppError(
            422, "future_month", f"{month} has not started yet; bills cannot be in the future"
        )


def _ensure_month_free(db: Session, user_id: int, month: str) -> None:
    if repository.get_for_month(db, user_id, month) is not None:
        raise AppError(409, "duplicate_month", f"A bill for {month} already exists")


def _sync_forecast(db: Session, bill: Bill) -> Prediction | None:
    """Make the month's forecast record match its bill; only confirmed bills count."""
    if bill.is_confirmed:
        return predictions.record_actual(
            db, bill.user_id, bill.billing_month, bill.units, bill.amount_paid
        )
    predictions.clear_actual(db, bill.user_id, bill.billing_month)
    return None
