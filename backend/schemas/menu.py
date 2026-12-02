from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from schemas.common import MoneyOut

Price = Field(gt=0, le=100000, max_digits=10, decimal_places=2)


class MenuItemCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    restaurant_id: int = Field(gt=0)
    category_id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    price: Decimal = Price
    is_available: bool = True
    is_vegetarian: bool = False
    prep_time_minutes: int | None = Field(default=None, ge=1, le=240)


class MenuItemUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    category_id: int | None = Field(default=None, gt=0)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    price: Decimal | None = Field(default=None, gt=0, le=100000, max_digits=10, decimal_places=2)
    is_available: bool | None = None
    is_vegetarian: bool | None = None
    prep_time_minutes: int | None = Field(default=None, ge=1, le=240)


class AvailabilityUpdate(BaseModel):
    is_available: bool


class MenuItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    restaurant_id: int
    restaurant_name: str | None
    category_id: int | None
    category_name: str | None
    name: str
    description: str | None
    price: MoneyOut
    image_url: str | None
    is_available: bool
    is_vegetarian: bool
    prep_time_minutes: int | None
    created_at: datetime
    updated_at: datetime
