from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from models.enums import OrderStatus, PaymentStatus
from schemas.common import MoneyOut
from schemas.payment import PaymentOut


class OrderCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    address_id: int = Field(gt=0)
    notes: str | None = Field(default=None, max_length=300)
    expected_total: Decimal | None = Field(default=None, description="Total the customer saw; the order is refused (409 price_changed) if the server total differs")


class StatusUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    status: OrderStatus
    reason: str | None = Field(default=None, max_length=300)


class CancelRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str | None = Field(default=None, max_length=300)


class AssignRequest(BaseModel):
    delivery_partner_id: int | None = Field(default=None, gt=0, description="Omit to let the server pick the least-busy partner")


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    menu_item_id: int | None
    item_name: str
    unit_price: MoneyOut
    quantity: int
    line_total: MoneyOut


class StatusEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: str | None
    to_status: str
    note: str | None
    actor_role: str | None
    created_at: datetime


class PartnerBrief(BaseModel):
    id: int
    full_name: str
    phone: str | None


class RefundBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    reason: str
    rejection_reason: str | None
    amount: MoneyOut
    created_at: datetime
    decided_at: datetime | None


class ReviewBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rating: int
    comment: str | None
    created_at: datetime


class OrderSummaryOut(BaseModel):
    id: int
    order_number: str
    status: OrderStatus
    payment_status: PaymentStatus
    total_amount: MoneyOut
    item_count: int
    items_text: str
    restaurant_id: int
    restaurant_name: str
    restaurant_image_url: str | None
    customer_name: str
    created_at: datetime
    delivered_at: datetime | None
    delivery_partner_name: str | None
    actions: list[str]


class OrderDetailOut(OrderSummaryOut):
    items: list[OrderItemOut]
    subtotal: MoneyOut
    delivery_fee: MoneyOut
    tax_amount: MoneyOut
    delivery_name: str
    delivery_phone: str
    delivery_address: str
    delivery_landmark: str | None
    notes: str | None
    rejection_reason: str | None
    cancellation_reason: str | None
    payment_method: str | None
    restaurant_address: str
    restaurant_phone: str | None
    delivery_partner: PartnerBrief | None
    delivery_accepted: bool
    history: list[StatusEventOut]
    payments: list[PaymentOut]
    refund: RefundBrief | None
    review: ReviewBrief | None
    refund_window_days: int


class OrderStatsOut(BaseModel):
    total_orders: int
    by_status: dict[str, int]
    active_orders: int
    pending_orders: int
    today_orders: int
    gross_sales: MoneyOut | None = None      # owners/admin
    total_spent: MoneyOut | None = None      # customers
    average_order_value: MoneyOut | None = None
    average_rating: float | None = None
    rating_count: int | None = None
    pending_refunds: int | None = None
