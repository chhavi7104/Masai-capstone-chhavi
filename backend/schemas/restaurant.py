from datetime import datetime, time

from pydantic import BaseModel, ConfigDict, Field, field_validator

from schemas.user import validate_phone


class RestaurantBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    cuisine_type: str = Field(min_length=2, max_length=60)
    address: str = Field(min_length=3, max_length=255)
    phone: str | None = None
    opening_time: time | None = None
    closing_time: time | None = None
    is_open: bool = True

    _phone = field_validator("phone")(validate_phone)


class RestaurantCreate(RestaurantBase):
    pass


class RestaurantUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    cuisine_type: str | None = Field(default=None, min_length=2, max_length=60)
    address: str | None = Field(default=None, min_length=3, max_length=255)
    phone: str | None = None
    opening_time: time | None = None
    closing_time: time | None = None
    is_open: bool | None = None

    _phone = field_validator("phone")(validate_phone)


class RestaurantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    name: str
    description: str | None
    cuisine_type: str
    address: str
    phone: str | None
    image_url: str | None
    opening_time: time | None
    closing_time: time | None
    is_open: bool
    item_count: int = 0
    rating_avg: float | None = None
    rating_count: int = 0
    created_at: datetime
    updated_at: datetime
