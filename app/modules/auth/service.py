"""Account rules: sign-up, login, profile, password and deletion."""
import hmac

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    password_fingerprint,
    verify_password,
)
from app.modules.auth import login_limit, repository
from app.modules.auth.models import User
from app.modules.auth.schemas import UserCreate, UserUpdate


def issue_token(user: User) -> str:
    return create_access_token(str(user.id), user.hashed_password)


def get_user_from_token(db: Session, token: str) -> User:
    payload = decode_access_token(token)
    if payload is None:
        raise _unauthorized("Invalid or expired token")
    subject = str(payload.get("sub", ""))
    user = repository.get(db, int(subject)) if subject.isdigit() else None
    # The fingerprint rejects tokens from before a password change, and tokens of
    # a deleted account whose id was given to a new one.
    if user is None or not hmac.compare_digest(
        str(payload.get("pwd", "")), password_fingerprint(user.hashed_password)
    ):
        raise _unauthorized("Please log in again")
    return user


def register(db: Session, payload: UserCreate) -> User:
    if repository.get_by_email(db, payload.email) is not None:
        raise AppError(409, "email_taken", "An account with this email already exists")
    user = User(
        email=payload.email,
        name=payload.name,
        hashed_password=hash_password(payload.password),
        household_size=payload.household_size,
    )
    repository.add(db, user)
    db.commit()
    db.refresh(user)
    return user


def login(db: Session, email: str, password: str, client_host: str) -> User:
    user = repository.get_by_email(db, email)
    if not _password_matches(user, email, password, client_host):
        raise AppError(401, "invalid_credentials", "Incorrect email or password")
    return user


def update_profile(db: Session, user: User, payload: UserUpdate) -> User:
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


def change_password(
    db: Session, user: User, current_password: str, new_password: str, client_host: str
) -> User:
    _require_password(user, current_password, client_host)
    user.hashed_password = hash_password(new_password)
    db.commit()
    db.refresh(user)
    return user


def delete_account(db: Session, user: User, password: str, client_host: str) -> None:
    _require_password(user, password, client_host)
    repository.delete(db, user)
    db.commit()


def _unauthorized(message: str) -> AppError:
    return AppError(401, "invalid_token", message, headers={"WWW-Authenticate": "Bearer"})


def _password_matches(user: User | None, email: str, password: str, client_host: str) -> bool:
    """Check a password, refusing to try again after too many wrong ones."""
    key = (client_host, email)
    wait = login_limit.seconds_until_allowed(key)
    if wait:
        raise AppError(
            429,
            "too_many_attempts",
            f"Too many wrong passwords. Try again in {-(-wait // 60)} minutes.",
            headers={"Retry-After": str(wait)},
            retry_after_seconds=wait,
        )
    if user is None or not verify_password(password, user.hashed_password):
        login_limit.record_failure(key)
        return False
    login_limit.clear(key)
    return True


def _require_password(user: User, password: str, client_host: str) -> None:
    # 403, not 401: the user is still logged in, only the typed password is wrong.
    if not _password_matches(user, user.email, password, client_host):
        raise AppError(403, "wrong_password", "Current password is incorrect")
