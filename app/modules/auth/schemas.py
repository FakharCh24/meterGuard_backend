import re
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _clean_name(value: Optional[str]) -> str:
    value = (value or "").strip()
    if not value:
        raise ValueError("Name cannot be blank")
    return value


def _check_new_password(value: str) -> str:
    if not value.strip():
        raise ValueError("Password cannot be only spaces")
    return value


class UserCreate(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    household_size: int = Field(default=4, ge=1, le=50)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL_PATTERN.fullmatch(value):
            raise ValueError("Invalid email address")
        return value

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return _clean_name(value)

    @field_validator("password")
    @classmethod
    def password_not_blank(cls, value: str) -> str:
        return _check_new_password(value)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class UserUpdate(BaseModel):
    """Partial update: fields left out stay as they are."""

    name: Optional[str] = Field(default=None, max_length=120)
    household_size: Optional[int] = Field(default=None, ge=1, le=50)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> str:
        return _clean_name(value)

    @field_validator("household_size")
    @classmethod
    def not_null(cls, value):
        if value is None:
            raise ValueError("Cannot be null")
        return value


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)

    @field_validator("new_password")
    @classmethod
    def password_not_blank(cls, value: str) -> str:
        return _check_new_password(value)


class AccountDelete(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    household_size: int


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
