from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CategoryCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    restaurant_id: int = Field(gt=0)
    name: str = Field(min_length=2, max_length=60)
    description: str | None = Field(default=None, max_length=300)
    display_order: int = Field(default=0, ge=0, le=1000)


class CategoryUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=60)
    description: str | None = Field(default=None, max_length=300)
    display_order: int | None = Field(default=None, ge=0, le=1000)


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    restaurant_id: int
    name: str
    description: str | None
    display_order: int
    created_at: datetime
