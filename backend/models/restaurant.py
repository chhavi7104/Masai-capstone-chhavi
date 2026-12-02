from datetime import time

from sqlalchemy import Boolean, ForeignKey, Index, String, Text, Time, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
from models.mixins import TimestampMixin


class Restaurant(TimestampMixin, Base):
    __tablename__ = "restaurants"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    cuisine_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20))
    image_url: Mapped[str | None] = mapped_column(String(500))
    opening_time: Mapped[time | None] = mapped_column(Time)
    closing_time: Mapped[time | None] = mapped_column(Time)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    owner: Mapped["User"] = relationship(back_populates="restaurants")  # noqa: F821
    categories: Mapped[list["MenuCategory"]] = relationship(  # noqa: F821
        back_populates="restaurant", cascade="all, delete-orphan", passive_deletes=True
    )
    menu_items: Mapped[list["MenuItem"]] = relationship(  # noqa: F821
        back_populates="restaurant", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (
        UniqueConstraint("owner_id", "name", name="uq_restaurant_owner_name"),
        Index("ix_restaurants_open_cuisine", "is_open", "cuisine_type"),
    )
