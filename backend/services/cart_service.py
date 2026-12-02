"""Cart rules: one restaurant per cart, live prices, availability checked on the server."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from config import settings
from models import Cart, CartItem, MenuItem, Restaurant, User
from utils.exceptions import BadRequestError, CartConflictError, ItemUnavailableError, NotFoundError
from utils.money import compute_totals, q


def get_cart(db: Session, user: User, lock: bool = False) -> Cart:
    stmt = select(Cart).where(Cart.user_id == user.id)
    if lock:
        stmt = stmt.with_for_update()
    cart = db.scalar(stmt)
    if cart is None:
        try:
            with db.begin_nested():
                cart = Cart(user_id=user.id)
                db.add(cart)
        except IntegrityError:  # created concurrently by another request
            cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    return cart


def load_lines(db: Session, cart: Cart) -> list[CartItem]:
    return list(db.scalars(
        select(CartItem).options(joinedload(CartItem.menu_item)).where(CartItem.cart_id == cart.id).order_by(CartItem.id)
    ).unique())


def build_view(db: Session, cart: Cart) -> dict:
    lines = load_lines(db, cart)
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id and lines else None
    out_lines, issues = [], []
    subtotal = Decimal(0)
    for ci in lines:
        mi = ci.menu_item
        line_issues = []
        if not mi.is_available:
            line_issues.append("unavailable")
            issues.append(f"{mi.name} is currently unavailable. Remove it to continue.")
        line_total = q(mi.price * ci.quantity)
        subtotal += line_total
        out_lines.append({
            "menu_item_id": mi.id, "name": mi.name, "image_url": mi.image_url, "is_vegetarian": mi.is_vegetarian,
            "unit_price": mi.price, "quantity": ci.quantity, "line_total": line_total,
            "is_available": mi.is_available, "issues": line_issues,
        })
    if restaurant and not restaurant.is_open:
        issues.append(f"{restaurant.name} is closed right now. You can keep your cart and order when it opens.")
    fee, tax, total = compute_totals(subtotal)
    return {
        "restaurant": {"id": restaurant.id, "name": restaurant.name, "image_url": restaurant.image_url, "is_open": restaurant.is_open} if restaurant else None,
        "items": out_lines,
        "item_count": sum(ci.quantity for ci in lines),
        "subtotal": q(subtotal), "delivery_fee": fee, "tax_amount": tax, "total_amount": total,
        "free_delivery_above": q(settings.FREE_DELIVERY_ABOVE),
        "can_checkout": bool(lines) and not issues,
        "issues": issues,
    }


def view_for(db: Session, user: User) -> dict:
    cart = get_cart(db, user)
    db.commit()  # persists a freshly created cart
    return build_view(db, cart)


def add_item(db: Session, user: User, menu_item_id: int, quantity: int, replace_cart: bool) -> dict:
    item = db.get(MenuItem, menu_item_id)
    if item is None:
        raise NotFoundError("Menu item not found")
    if not item.is_available:
        raise ItemUnavailableError(f"{item.name} is currently unavailable")

    cart = get_cart(db, user, lock=True)
    existing = load_lines(db, cart)
    if existing and cart.restaurant_id != item.restaurant_id:
        if not replace_cart:
            current = db.get(Restaurant, cart.restaurant_id)
            raise CartConflictError(
                "Your cart has items from another restaurant. A cart can only hold one restaurant's items.",
                details={"current_restaurant_id": cart.restaurant_id, "current_restaurant_name": current.name if current else None,
                         "new_restaurant_id": item.restaurant_id},
            )
        for ci in existing:
            db.delete(ci)
        db.flush()
        existing = []
    cart.restaurant_id = item.restaurant_id

    current = next((ci for ci in existing if ci.menu_item_id == item.id), None)
    new_qty = (current.quantity if current else 0) + quantity
    if new_qty > settings.MAX_ITEM_QUANTITY:
        raise BadRequestError(f"You can order at most {settings.MAX_ITEM_QUANTITY} of one item")
    if current:
        current.quantity = new_qty
    else:
        db.add(CartItem(cart_id=cart.id, menu_item_id=item.id, quantity=new_qty))
    db.commit()
    return build_view(db, cart)


def update_item(db: Session, user: User, menu_item_id: int, quantity: int | None, delta: int | None) -> dict:
    cart = get_cart(db, user, lock=True)
    ci = db.scalar(select(CartItem).options(joinedload(CartItem.menu_item)).where(CartItem.cart_id == cart.id, CartItem.menu_item_id == menu_item_id))
    if ci is None:
        raise NotFoundError("That item isn't in your cart")
    new_qty = quantity if quantity is not None else ci.quantity + delta
    if new_qty > settings.MAX_ITEM_QUANTITY:
        raise BadRequestError(f"You can order at most {settings.MAX_ITEM_QUANTITY} of one item")
    if new_qty > ci.quantity and not ci.menu_item.is_available:
        raise ItemUnavailableError(f"{ci.menu_item.name} is currently unavailable")
    if new_qty <= 0:
        db.delete(ci)
    else:
        ci.quantity = new_qty
    db.flush()
    _release_if_empty(db, cart)
    db.commit()
    return build_view(db, cart)


def remove_item(db: Session, user: User, menu_item_id: int) -> dict:
    cart = get_cart(db, user, lock=True)
    ci = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.menu_item_id == menu_item_id))
    if ci is None:
        raise NotFoundError("That item isn't in your cart")
    db.delete(ci)
    db.flush()
    _release_if_empty(db, cart)
    db.commit()
    return build_view(db, cart)


def clear_cart(db: Session, user: User) -> dict:
    cart = get_cart(db, user, lock=True)
    for ci in load_lines(db, cart):
        db.delete(ci)
    cart.restaurant_id = None
    db.commit()
    return build_view(db, cart)


def _release_if_empty(db: Session, cart: Cart) -> None:
    if not load_lines(db, cart):
        cart.restaurant_id = None
