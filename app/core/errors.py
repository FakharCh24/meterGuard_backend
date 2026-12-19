"""Errors raised by the service layer, without depending on FastAPI.

``app.main`` turns them into ``{"detail": {"code": ..., "message": ...}}``.
"""
from __future__ import annotations


class AppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
        **extra,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.detail = {"code": code, "message": message, **extra}
        self.headers = headers
