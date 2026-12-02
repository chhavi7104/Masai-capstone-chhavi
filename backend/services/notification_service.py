"""In-app notifications. `notify()` only adds a row to the current transaction: it is
committed (or rolled back) together with the change that triggered it."""
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from models import Notification, User
from utils.exceptions import NotFoundError
from utils.pagination import PageParams, paginate


def notify(db: Session, user_id: int | None, type_: str, title: str, message: str, order_id: int | None = None) -> None:
    if user_id is None:
        return
    db.add(Notification(user_id=user_id, type=type_, title=title, message=message, order_id=order_id))


def list_notifications(db: Session, user: User, params: PageParams, unread_only: bool) -> dict:
    filters = [Notification.user_id == user.id]
    if unread_only:
        filters.append(Notification.is_read.is_(False))
    stmt = select(Notification).where(*filters).order_by(Notification.created_at.desc(), Notification.id.desc())
    count = select(func.count(Notification.id)).where(*filters)
    return paginate(db, stmt, count, params)


def unread_count(db: Session, user: User) -> int:
    return db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id, Notification.is_read.is_(False))) or 0


def mark_read(db: Session, user: User, notification_id: int) -> Notification:
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:  # other users' notifications look nonexistent
        raise NotFoundError("Notification not found")
    n.is_read = True
    db.commit()
    return n


def mark_all_read(db: Session, user: User) -> int:
    res = db.execute(update(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False)).values(is_read=True))
    db.commit()
    return res.rowcount or 0
