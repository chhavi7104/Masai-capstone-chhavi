from datetime import datetime

from pydantic import BaseModel, Field

from models.enums import RefundStatus
from schemas.common import MoneyOut


class RefundCreate(BaseModel):
    order_id: int = Field(gt=0)
    reason: str = Field(min_length=5, max_length=500)


class RefundReject(BaseModel):
    reason: str = Field(min_length=5, max_length=400)


class RefundOut(BaseModel):
    id: int
    order_id: int
    order_number: str
    restaurant_id: int
    restaurant_name: str
    customer_name: str
    amount: MoneyOut
    reason: str
    status: RefundStatus
    rejection_reason: str | None
    created_at: datetime
    decided_at: datetime | None
