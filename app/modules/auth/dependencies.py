"""FastAPI dependency that every protected route uses."""
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.modules.auth import service
from app.modules.auth.models import User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise AppError(
            401,
            "unauthenticated",
            "Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return service.get_user_from_token(db, credentials.credentials)
