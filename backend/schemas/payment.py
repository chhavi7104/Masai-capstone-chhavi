from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from models.enums import OrderStatus, PaymentMethod, PaymentStatus
from schemas.common import MoneyOut


class PayRequest(BaseModel):
    method: PaymentMethod
    # Test-mode switch of the DUMMY gateway: choose what the fake bank should do.
    outcome: Literal["SUCCESS", "FAILURE"] = "SUCCESS"


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    amount: MoneyOut
    method: PaymentMethod
    status: PaymentStatus
    transaction_ref: str
    failure_reason: str | None
    created_at: datetime


class PayResult(BaseModel):
    payment: PaymentOut
    order_id: int
    order_number: str
    order_status: OrderStatus
    payment_status: PaymentStatus
    message: str
