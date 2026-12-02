from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ReviewCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    order_id: int = Field(gt=0)
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class ReviewOut(BaseModel):
    id: int
    order_id: int
    order_number: str
    restaurant_id: int
    restaurant_name: str
    reviewer_name: str
    rating: int
    comment: str | None
    created_at: datetime


class ReviewSummary(BaseModel):
    restaurant_id: int | None
    average: float | None
    count: int
    distribution: dict[str, int]
