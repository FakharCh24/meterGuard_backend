"""Database queries for monthly bills."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_by_id
from app.modules.bills.models import Bill


def get(db: Session, bill_id: int) -> Bill | None:
    return get_by_id(db, Bill, bill_id)


def get_for_month(db: Session, user_id: int, month: str) -> Bill | None:
    return db.scalar(
        select(Bill).where(Bill.user_id == user_id, Bill.billing_month == month)
    )


def list_for_user(db: Session, user_id: int) -> list[Bill]:
    """The user's bills, oldest month first."""
    return list(
        db.scalars(
            select(Bill).where(Bill.user_id == user_id).order_by(Bill.billing_month.asc())
        ).all()
    )


def add(db: Session, bill: Bill) -> None:
    db.add(bill)


def delete(db: Session, bill: Bill) -> None:
    db.delete(bill)
