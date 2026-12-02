import pytest

from tests.helpers import cart_add, make_address, make_shop


@pytest.fixture(scope="module")
def shops(client, make_account):
    o1, o2 = make_account("RESTAURANT_OWNER"), make_account("RESTAURANT_OWNER")
    return {"o1": o1, "o2": o2,
            "a": make_shop(client, o1, "Cart Cafe A", (("Burger", 100), ("Fries", 50), ("Shake", 80))),
            "b": make_shop(client, o2, "Cart Cafe B", (("Pizza", 300),))}


def test_cart_is_customer_only(client, shops, customer, owner, make_account):
    assert client.get("/cart").status_code == 401
    assert client.get("/cart", headers=owner.headers).status_code == 403
    assert client.get("/cart", headers=make_account("DELIVERY_PARTNER").headers).status_code == 403
    assert cart_add(client, owner, shops["a"]["items"]["Burger"]).status_code == 403
    empty = client.get("/cart", headers=customer.headers).json()
    assert empty["items"] == [] and empty["total_amount"] == 0 and empty["can_checkout"] is False and empty["restaurant"] is None


def test_add_increase_decrease_remove_and_totals(client, shops, make_account):
    c, a = make_account("CUSTOMER"), shops["a"]
    burger, fries = a["items"]["Burger"], a["items"]["Fries"]
    r = cart_add(client, c, burger, 2)
    assert r.status_code == 201
    assert cart_add(client, c, fries, 1).status_code == 201
    cart = client.get("/cart", headers=c.headers).json()
    assert cart["restaurant"]["id"] == a["id"] and cart["item_count"] == 3
    # subtotal 250; fee 20 (< free-delivery threshold); GST 5% = 12.50
    assert (cart["subtotal"], cart["delivery_fee"], cart["tax_amount"], cart["total_amount"]) == (250, 20, 12.5, 282.5)
    assert cart["can_checkout"] is True and cart["issues"] == []
    assert [l["line_total"] for l in cart["items"]] == [200, 50]

    # adding the same item again increases its quantity
    assert cart_add(client, c, burger, 1).json()["items"][0]["quantity"] == 3
    # increase / decrease with delta
    r = client.patch(f"/cart/items/{burger}", json={"delta": 1}, headers=c.headers)
    assert r.json()["items"][0]["quantity"] == 4
    r = client.patch(f"/cart/items/{burger}", json={"delta": -1}, headers=c.headers)
    assert r.json()["items"][0]["quantity"] == 3
    # absolute quantity
    assert client.patch(f"/cart/items/{burger}", json={"quantity": 1}, headers=c.headers).json()["items"][0]["quantity"] == 1
    # decreasing to zero removes the line
    r = client.patch(f"/cart/items/{fries}", json={"delta": -1}, headers=c.headers).json()
    assert [l["menu_item_id"] for l in r["items"]] == [burger]
    # explicit delete; last item frees the restaurant binding
    r = client.delete(f"/cart/items/{burger}", headers=c.headers).json()
    assert r["items"] == [] and r["restaurant"] is None and r["total_amount"] == 0
    assert client.delete(f"/cart/items/{burger}", headers=c.headers).status_code == 404
    assert client.patch(f"/cart/items/{burger}", json={"delta": 1}, headers=c.headers).status_code == 404


def test_free_delivery_threshold(client, shops, make_account):
    c = make_account("CUSTOMER")
    cart = cart_add(client, c, shops["a"]["items"]["Burger"], 6).json()  # 600 >= 500
    assert (cart["subtotal"], cart["delivery_fee"], cart["tax_amount"], cart["total_amount"]) == (600, 0, 30, 630)


def test_quantity_validation(client, shops, make_account):
    c, burger = make_account("CUSTOMER"), shops["a"]["items"]["Burger"]
    assert cart_add(client, c, burger, 0).status_code == 422
    assert cart_add(client, c, burger, 21).status_code == 422
    assert cart_add(client, c, 99999999).status_code == 404
    assert client.post("/cart/items", json={"menu_item_id": "x"}, headers=c.headers).status_code == 422
    cart_add(client, c, burger, 20)
    assert cart_add(client, c, burger, 1).status_code == 400  # would exceed 20
    assert client.patch(f"/cart/items/{burger}", json={"delta": 1}, headers=c.headers).status_code == 400
    assert client.patch(f"/cart/items/{burger}", json={}, headers=c.headers).status_code == 422
    assert client.patch(f"/cart/items/{burger}", json={"quantity": 2, "delta": 1}, headers=c.headers).status_code == 422
    assert client.patch(f"/cart/items/{burger}", json={"quantity": -1}, headers=c.headers).status_code == 422


def test_single_restaurant_rule_and_explicit_replace(client, shops, make_account):
    c, a, b = make_account("CUSTOMER"), shops["a"], shops["b"]
    cart_add(client, c, a["items"]["Burger"], 2)
    r = cart_add(client, c, b["items"]["Pizza"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "cart_restaurant_conflict"
    d = r.json()["error"]["details"]
    assert d["current_restaurant_name"] == "Cart Cafe A" and d["new_restaurant_id"] == b["id"]
    assert client.get("/cart", headers=c.headers).json()["item_count"] == 2  # unchanged by the refused add
    r = cart_add(client, c, b["items"]["Pizza"], replace_cart=True)
    assert r.status_code == 201
    cart = r.json()
    assert cart["restaurant"]["id"] == b["id"] and [l["name"] for l in cart["items"]] == ["Pizza"]


def test_availability_and_live_prices(client, shops, make_account):
    c, o, a = make_account("CUSTOMER"), shops["o1"], shops["a"]
    shake = a["items"]["Shake"]
    client.patch(f"/menu/{shake}/availability", json={"is_available": False}, headers=o.headers)
    r = cart_add(client, c, shake)
    assert r.status_code == 409 and r.json()["error"]["code"] == "item_unavailable"
    client.patch(f"/menu/{shake}/availability", json={"is_available": True}, headers=o.headers)
    cart_add(client, c, shake, 1)
    # owner changes price + marks the item unavailable after it was carted
    client.patch(f"/menu/{shake}", json={"price": "90"}, headers=o.headers)
    cart = client.get("/cart", headers=c.headers).json()
    assert cart["items"][0]["unit_price"] == 90 and cart["subtotal"] == 90  # live price, not a stale copy
    client.patch(f"/menu/{shake}/availability", json={"is_available": False}, headers=o.headers)
    cart = client.get("/cart", headers=c.headers).json()
    assert cart["can_checkout"] is False and cart["items"][0]["issues"] == ["unavailable"] and cart["issues"]
    assert client.patch(f"/cart/items/{shake}", json={"delta": 1}, headers=c.headers).status_code == 409  # can't increase
    assert client.patch(f"/cart/items/{shake}", json={"delta": -1}, headers=c.headers).status_code == 200  # can remove
    client.patch(f"/menu/{shake}/availability", json={"is_available": True}, headers=o.headers)
    client.patch(f"/menu/{shake}", json={"price": "80"}, headers=o.headers)


def test_closed_restaurant_blocks_checkout_flag(client, make_account):
    o, c = make_account("RESTAURANT_OWNER"), make_account("CUSTOMER")
    shop = make_shop(client, o, "Sleepy Diner")
    cart_add(client, c, shop["items"]["Burger"])
    client.patch(f"/restaurants/{shop['id']}", json={"is_open": False}, headers=o.headers)
    cart = client.get("/cart", headers=c.headers).json()
    assert cart["can_checkout"] is False and any("closed" in i for i in cart["issues"])


def test_carts_are_isolated_and_clearable(client, shops, make_account):
    c1, c2, burger = make_account("CUSTOMER"), make_account("CUSTOMER"), shops["a"]["items"]["Burger"]
    cart_add(client, c1, burger, 3)
    assert client.get("/cart", headers=c2.headers).json()["items"] == []
    assert client.patch(f"/cart/items/{burger}", json={"delta": 1}, headers=c2.headers).status_code == 404
    r = client.delete("/cart", headers=c1.headers).json()
    assert r["items"] == [] and r["restaurant"] is None


# ------------------------------------------------------------------ addresses
def test_address_crud_and_default_rules(client, make_account):
    c, other = make_account("CUSTOMER"), make_account("CUSTOMER")
    a1 = make_address(client, c, label="Hostel")
    assert a1["is_default"] is True  # first address is automatically the default
    a2 = make_address(client, c, label="Dept", address_line="CS Department, Room 12")
    assert a2["is_default"] is False
    a3 = make_address(client, c, label="Home", address_line="12 Park Street, City", is_default=True)
    listed = client.get("/addresses", headers=c.headers).json()
    assert [a["id"] for a in listed][0] == a3["id"] and sum(a["is_default"] for a in listed) == 1

    r = client.patch(f"/addresses/{a2['id']}", json={"is_default": True, "landmark": "Opp. canteen", "pincode": "110001"}, headers=c.headers)
    assert r.status_code == 200 and r.json()["is_default"] and r.json()["pincode"] == "110001"
    assert sum(a["is_default"] for a in client.get("/addresses", headers=c.headers).json()) == 1

    # others can't see or touch my addresses
    assert client.get("/addresses", headers=other.headers).json() == []
    assert client.patch(f"/addresses/{a1['id']}", json={"label": "Mine"}, headers=other.headers).status_code == 404
    assert client.delete(f"/addresses/{a1['id']}", headers=other.headers).status_code == 404

    # deleting the default promotes another one
    assert client.delete(f"/addresses/{a2['id']}", headers=c.headers).status_code == 204
    left = client.get("/addresses", headers=c.headers).json()
    assert len(left) == 2 and sum(a["is_default"] for a in left) == 1


def test_address_validation_and_roles(client, make_account, owner):
    c = make_account("CUSTOMER")
    good = {"label": "Hostel", "recipient_name": "Asha Rao", "phone": "9876543210", "address_line": "Block A, Room 1"}
    assert client.post("/addresses", json={**good, "phone": "abc"}, headers=c.headers).status_code == 422
    assert client.post("/addresses", json={**good, "address_line": "x"}, headers=c.headers).status_code == 422
    assert client.post("/addresses", json={**good, "pincode": "12ab"}, headers=c.headers).status_code == 422
    assert client.post("/addresses", json={**good, "is_default": "nope"}, headers=c.headers).status_code == 422
    assert client.post("/addresses", json=good).status_code == 401
    assert client.post("/addresses", json=good, headers=owner.headers).status_code == 403
    for i in range(10):
        assert client.post("/addresses", json=good, headers=c.headers).status_code == 201
    assert client.post("/addresses", json=good, headers=c.headers).status_code == 400  # max 10
