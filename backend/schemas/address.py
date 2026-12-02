import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

from schemas.user import PHONE_RE
from datetime import datetime


def _phone(v: str) -> str:
    if not PHONE_RE.match(v):
        raise ValueError("Enter a valid phone number (7-20 digits, may start with +)")
    return v


def _pin(v: str | None) -> str | None:
    if v in (None, ""):
        return None
    if not re.fullmatch(r"\d{4,10}", v):
        raise ValueError("Pincode must be 4-10 digits")
    return v


class AddressCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    label: str = Field(min_length=2, max_length=30)
    recipient_name: str = Field(min_length=2, max_length=100)
    phone: str
    address_line: str = Field(min_length=5, max_length=255)
    landmark: str | None = Field(default=None, max_length=120)
    pincode: str | None = None
    is_default: bool = False

    _p = field_validator("phone")(_phone)
    _z = field_validator("pincode")(_pin)


class AddressUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    label: str | None = Field(default=None, min_length=2, max_length=30)
    recipient_name: str | None = Field(default=None, min_length=2, max_length=100)
    phone: str | None = None
    address_line: str | None = Field(default=None, min_length=5, max_length=255)
    landmark: str | None = Field(default=None, max_length=120)
    pincode: str | None = None
    is_default: bool | None = None

    @field_validator("phone")
    @classmethod
    def _p(cls, v):
        return None if v is None else _phone(v)

    _z = field_validator("pincode")(_pin)


class AddressOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    recipient_name: str
    phone: str
    address_line: str
    landmark: str | None
    pincode: str | None
    is_default: bool
    created_at: datetime
