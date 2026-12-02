"""Small helpers that drive the real API (no mocks) to build up order scenarios."""
from datetime import datetime, timedelta, timezone

from database import SessionLocal
from models import Order, User
from tests.conftest import RESTAURANT


def make_shop(client, owner, name, items=(("Burger", 100), ("Fries", 50)), is_open=True):
    r = client.post("/restaurants", json={**RESTAURANT, "name": name, "is_open": is_open}, headers=owner.headers)
    assert r.status_code == 201, r.text
    rest, ids = r.json(), {}
    for n, price in items:
        it = client.post("/menu", json={"restaurant_id": rest["id"], "name": n, "price": str(price)}, headers=owner.headers)
        assert it.status_code == 201, it.text
        ids[n] = it.json()["id"]
    return {"rest": rest, "items": ids, "id": rest["id"]}


def make_address(client, cust, **over):
    body = {"label": "Hostel", "recipient_name": "Rohan Gupta", "phone": "+91 98765 43210",
            "address_line": "Block C, Room 214, Campus Road", "landmark": "Near the library", **over}
    r = client.post("/addresses", json=body, headers=cust.headers)
    assert r.status_code == 201, r.text
    return r.json()


def default_address(client, cust):
    addrs = client.get("/addresses", headers=cust.headers).json()
    return addrs[0] if addrs else make_address(client, cust)


def cart_add(client, cust, item_id, qty=1, **kw):
    return client.post("/cart/items", json={"menu_item_id": item_id, "quantity": qty, **kw}, headers=cust.headers)


def place(client, cust, shop, lines=(("Burger", 1),), pay=True, outcome="SUCCESS", notes=None):
    """Fill the cart, place the order and (optionally) pay it. Returns the order detail dict."""
    client.delete("/cart", headers=cust.headers)
    for name, qty in lines:
        r = cart_add(client, cust, shop["items"][name], qty)
        assert r.status_code == 201, r.text
    body = {"address_id": default_address(client, cust)["id"]}
    if notes:
        body["notes"] = notes
    r = client.post("/orders", json=body, headers=cust.headers)
    assert r.status_code == 201, r.text
    order = r.json()
    if pay:
        p = client.post(f"/payments/orders/{order['id']}/pay", json={"method": "UPI", "outcome": outcome}, headers=cust.headers)
        assert p.status_code == 200, p.text
        order = client.get(f"/orders/{order['id']}", headers=cust.headers).json()
    return order


def set_status(client, owner, order_id, to, reason=None):
    return client.patch(f"/orders/{order_id}/status", json={"status": to, "reason": reason}, headers=owner.headers)


def get_order(client, acc, order_id):
    r = client.get(f"/orders/{order_id}", headers=acc.headers)
    assert r.status_code == 200, r.text
    return r.json()


def advance_to_ready(client, owner, order_id):
    for to in ("ACCEPTED", "PREPARING", "READY_FOR_PICKUP"):
        r = set_status(client, owner, order_id, to)
        assert r.status_code == 200, r.text


def deliver(client, owner, partner, order_id):
    """Run an already-paid order through the whole delivery lifecycle."""
    advance_to_ready(client, owner, order_id)
    r = client.post(f"/orders/{order_id}/assign", json={"delivery_partner_id": partner.id}, headers=owner.headers)
    assert r.status_code == 200, r.text
    assert client.post(f"/deliveries/{order_id}/accept", headers=partner.headers).status_code == 200
    r = client.patch(f"/deliveries/{order_id}/status", json={"status": "OUT_FOR_DELIVERY"}, headers=partner.headers)
    assert r.status_code == 200, r.text
    r = client.patch(f"/deliveries/{order_id}/status", json={"status": "DELIVERED"}, headers=partner.headers)
    assert r.status_code == 200, r.text


def types(client, acc, order_id=None):
    items = client.get("/notifications?page_size=100", headers=acc.headers).json()["items"]
    return [n["type"] for n in items if order_id is None or n["order_id"] == order_id]


def db_update_order(order_id, **fields):
    with SessionLocal() as db:
        o = db.get(Order, order_id)
        for k, v in fields.items():
            setattr(o, k, v)
        db.commit()


def age_delivery(order_id, days):
    db_update_order(order_id, delivered_at=datetime.now(timezone.utc) - timedelta(days=days))


def deactivate_other_partners(keep_ids):
    from models import UserRole
    with SessionLocal() as db:
        for u in db.query(User).filter(User.role == UserRole.DELIVERY_PARTNER, User.id.notin_(keep_ids)):
            u.is_active = False
        db.commit()
