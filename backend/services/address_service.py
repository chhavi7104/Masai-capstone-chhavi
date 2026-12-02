from sqlalchemy import select, update
from sqlalchemy.orm import Session

from models import Address, User
from schemas.address import AddressCreate, AddressUpdate
from utils.exceptions import BadRequestError, NotFoundError

MAX_ADDRESSES = 10


def list_addresses(db: Session, user: User) -> list[Address]:
    return list(db.scalars(select(Address).where(Address.user_id == user.id).order_by(Address.is_default.desc(), Address.id.desc())))


def get_owned(db: Session, user: User, address_id: int) -> Address:
    a = db.get(Address, address_id)
    if a is None or a.user_id != user.id:
        raise NotFoundError("Address not found")
    return a


def _clear_default(db: Session, user: User, except_id: int | None = None) -> None:
    stmt = update(Address).where(Address.user_id == user.id, Address.is_default.is_(True))
    if except_id:
        stmt = stmt.where(Address.id != except_id)
    db.execute(stmt.values(is_default=False))


def create_address(db: Session, user: User, data: AddressCreate) -> Address:
    existing = list_addresses(db, user)
    if len(existing) >= MAX_ADDRESSES:
        raise BadRequestError(f"You can save up to {MAX_ADDRESSES} addresses. Delete one first.")
    make_default = data.is_default or not existing  # the first address is always the default
    if make_default:
        _clear_default(db, user)
    a = Address(user_id=user.id, **{**data.model_dump(), "is_default": make_default})
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


def update_address(db: Session, user: User, address_id: int, data: AddressUpdate) -> Address:
    a = get_owned(db, user, address_id)
    changes = data.model_dump(exclude_unset=True)
    make_default = changes.pop("is_default", None)
    for k, v in changes.items():
        if v is None and k in {"label", "recipient_name", "phone", "address_line"}:
            continue
        setattr(a, k, v)
    if make_default:
        _clear_default(db, user, except_id=a.id)
        a.is_default = True
    db.commit()
    db.refresh(a)
    return a


def delete_address(db: Session, user: User, address_id: int) -> None:
    a = get_owned(db, user, address_id)
    was_default = a.is_default
    db.delete(a)  # orders keep their own address snapshot; orders.address_id -> NULL
    db.flush()
    if was_default:
        nxt = db.scalar(select(Address).where(Address.user_id == user.id).order_by(Address.id.desc()))
        if nxt:
            nxt.is_default = True
    db.commit()
