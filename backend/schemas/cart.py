from pydantic import BaseModel, ConfigDict, Field, model_validator

from config import settings
from schemas.common import MoneyOut


class CartItemAdd(BaseModel):
    menu_item_id: int = Field(gt=0)
    quantity: int = Field(default=1, ge=1, le=settings.MAX_ITEM_QUANTITY)
    replace_cart: bool = Field(default=False, description="Discard the current cart if it holds another restaurant's items")


class CartItemUpdate(BaseModel):
    """Send exactly one of: quantity (absolute) or delta (+1 / -1 for stepper buttons).
    A resulting quantity of 0 removes the item."""
    quantity: int | None = Field(default=None, ge=0, le=settings.MAX_ITEM_QUANTITY)
    delta: int | None = Field(default=None, ge=-settings.MAX_ITEM_QUANTITY, le=settings.MAX_ITEM_QUANTITY)

    @model_validator(mode="after")
    def exactly_one(self):
        if (self.quantity is None) == (self.delta is None):
            raise ValueError("Provide exactly one of 'quantity' or 'delta'")
        return self


class CartLineOut(BaseModel):
    menu_item_id: int
    name: str
    image_url: str | None
    is_vegetarian: bool
    unit_price: MoneyOut
    quantity: int
    line_total: MoneyOut
    is_available: bool
    issues: list[str]


class CartRestaurantOut(BaseModel):
    id: int
    name: str
    image_url: str | None
    is_open: bool


class CartOut(BaseModel):
    restaurant: CartRestaurantOut | None
    items: list[CartLineOut]
    item_count: int
    subtotal: MoneyOut
    delivery_fee: MoneyOut
    tax_amount: MoneyOut
    total_amount: MoneyOut
    free_delivery_above: MoneyOut
    can_checkout: bool
    issues: list[str]
