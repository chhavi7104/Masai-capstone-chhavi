from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from database import get_db
from middleware.auth import require_customer
from models import User
from schemas.cart import CartItemAdd, CartItemUpdate, CartOut
from services import cart_service as svc

router = APIRouter(prefix="/cart", tags=["Cart"])


@router.get("", response_model=CartOut)
def view_cart(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """Current cart with live prices, availability flags and computed totals."""
    return svc.view_for(db, user)


@router.post("/items", response_model=CartOut, status_code=status.HTTP_201_CREATED)
def add_item(data: CartItemAdd, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """Add (or increase) an item. 409 `cart_restaurant_conflict` if the cart holds another
    restaurant's items, unless `replace_cart` is true."""
    return svc.add_item(db, user, data.menu_item_id, data.quantity, data.replace_cart)


@router.patch("/items/{menu_item_id}", response_model=CartOut)
def update_item(menu_item_id: int, data: CartItemUpdate, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """Set an absolute `quantity` or apply a `delta` (increase / decrease). 0 removes the item."""
    return svc.update_item(db, user, menu_item_id, data.quantity, data.delta)


@router.delete("/items/{menu_item_id}", response_model=CartOut)
def remove_item(menu_item_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return svc.remove_item(db, user, menu_item_id)


@router.delete("", response_model=CartOut)
def clear_cart(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return svc.clear_cart(db, user)
