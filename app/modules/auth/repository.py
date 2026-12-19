"""Database queries for users."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.models import User


def get(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


def get_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


def add(db: Session, user: User) -> None:
    db.add(user)


def delete(db: Session, user: User) -> None:
    """Also deletes the user's bills, forecasts, alerts and meters (cascade)."""
    db.delete(user)
