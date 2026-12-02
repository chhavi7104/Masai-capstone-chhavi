from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from models.mixins import TimestampMixin


class MenuItem(TimestampMixin, Base):
    __tablename__ = "menu_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(
        ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("menu_categories.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(String(500))
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, index=True)
    image_url: Mapped[str | None] = mapped_column(String(500))
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    is_vegetarian: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    prep_time_minutes: Mapped[int | None] = mapped_column(Integer)

    restaurant: Mapped["Restaurant"] = relationship(back_populates="menu_items")  # noqa: F821
    category: Mapped["MenuCategory | None"] = relationship(back_populates="items")  # noqa: F821

    __table_args__ = (
        UniqueConstraint("restaurant_id", "name", name="uq_menu_item_restaurant_name"),
        CheckConstraint("price >= 0", name="ck_menu_item_price_non_negative"),
        CheckConstraint(
            "prep_time_minutes IS NULL OR prep_time_minutes > 0", name="ck_menu_item_prep_positive"
        ),
        Index("ix_menu_items_restaurant_available", "restaurant_id", "is_available"),
        Index("ix_menu_items_restaurant_price", "restaurant_id", "price"),
    )

    @property
    def restaurant_name(self) -> str | None:
        return self.restaurant.name if self.restaurant is not None else None

    @property
    def category_name(self) -> str | None:
        return self.category.name if self.category is not None else None
