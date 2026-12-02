from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    title: str
    message: str
    order_id: int | None
    is_read: bool
    created_at: datetime


class UnreadCount(BaseModel):
    unread: int
