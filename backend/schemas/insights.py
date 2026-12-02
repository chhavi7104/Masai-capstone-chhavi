from datetime import datetime

from pydantic import BaseModel

from schemas.common import MoneyOut


class InsightSummary(BaseModel):
    order_count: int
    total_spent: MoneyOut
    average_order_value: MoneyOut
    first_order_at: datetime | None
    last_order_at: datetime | None
    orders_this_month: int
    spent_this_month: MoneyOut


class TopItem(BaseModel):
    name: str
    restaurant_name: str
    quantity: int
    orders: int


class FavoriteRestaurant(BaseModel):
    restaurant_id: int
    name: str
    orders: int
    spent: MoneyOut


class MonthSpend(BaseModel):
    month: str  # YYYY-MM
    label: str  # "Nov 2026"
    orders: int
    spent: MoneyOut


class OrderPatterns(BaseModel):
    busiest_day: str | None
    busiest_time_slot: str | None
    vegetarian_share_percent: int | None
    average_items_per_order: float | None
    repeat_restaurant_share_percent: int | None


class Recommendation(BaseModel):
    item_id: int
    name: str
    restaurant_id: int
    restaurant_name: str
    price: MoneyOut
    is_vegetarian: bool
    image_url: str | None
    reason: str


class AiPart(BaseModel):
    status: str  # ok | partial | no_data | not_configured | rate_limited | unavailable | blocked | invalid_response
    source: str  # gemini | rules
    cached: bool
    model: str | None
    message: str | None
    summary: str
    patterns: list[str]
    recommendations: list[Recommendation]
    disclaimer: str


class InsightsOut(BaseModel):
    generated_at: datetime
    has_orders: bool
    facts: list[str]
    summary: InsightSummary
    top_items: list[TopItem]
    top_items_this_month: list[TopItem]
    favorite_restaurants: list[FavoriteRestaurant]
    monthly_spend: list[MonthSpend]
    patterns: OrderPatterns
    ai: AiPart
