from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from models.enums import OrderStatus, PaymentStatus
from schemas.common import MoneyOut


class DeliveryItem(BaseModel):
    name: str
    quantity: int


class DeliveryOut(BaseModel):
    order_id: int
    order_number: str
    status: OrderStatus
    payment_status: PaymentStatus
    accepted: bool
    assigned_at: datetime | None
    created_at: datetime
    delivered_at: datetime | None
    # pickup
    restaurant_name: str
    restaurant_address: str
    restaurant_phone: str | None
    # drop-off
    customer_name: str
    customer_phone: str
    customer_address: str
    landmark: str | None
    notes: str | None
    items: list[DeliveryItem]
    total_amount: MoneyOut
    actions: list[str]


class DeliveryStatusUpdate(BaseModel):
    status: Literal["OUT_FOR_DELIVERY", "DELIVERED"]


class DeclineRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class DeliveryStats(BaseModel):
    awaiting_acceptance: int
    active: int
    out_for_delivery: int
    completed: int
    completed_today: int
    total_assigned: int


class PartnerOption(BaseModel):
    id: int
    full_name: str
    phone: str | None
    active_deliveries: int
