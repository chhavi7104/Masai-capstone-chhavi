import pytest

from tests.conftest import RESTAURANT
from tests.test_users import png_bytes


@pytest.fixture(scope="module")
def shop(client, make_account):
    """A fresh owner + restaurant + two categories for menu tests."""
    o = make_account("RESTAURANT_OWNER")
    rest = client.post("/restaurants", json={**RESTAURANT, "name": "Menu Test Cafe"}, headers=o.headers).json()
    cats = {}
    for name, order in (("Starters", 2), ("Mains", 1), ("Drinks", 3)):
        r = client.post("/categories", json={"restaurant_id": rest["id"], "name": name, "display_order": order},
                        headers=o.headers)
        assert r.status_code == 201, r.text
        cats[name] = r.json()
    return {"owner": o, "rest": rest, "cats": cats}


def item_payload(shop, **over):
    return {"restaurant_id": shop["rest"]["id"], **over}


# ---------- categories ----------
def test_category_crud_and_ownership(client, shop, other_owner, customer):
    rid, cats, o = shop["rest"]["id"], shop["cats"], shop["owner"]
    listed = client.get(f"/categories?restaurant_id={rid}").json()  # public, ordered by display_order
    assert [c["name"] for c in listed] == ["Mains", "Starters", "Drinks"]
    assert client.get("/categories").status_code == 422
    assert client.get("/categories?restaurant_id=99999999").status_code == 404

    assert client.post("/categories", json={"restaurant_id": rid, "name": "Mains"}, headers=o.headers).status_code == 409
    assert client.post("/categories", json={"restaurant_id": rid, "name": "X"}, headers=o.headers).status_code == 422
    assert client.post("/categories", json={"restaurant_id": 99999999, "name": "Ghost"}, headers=o.headers).status_code == 404

    cid = cats["Drinks"]["id"]
    for acc in (other_owner, customer):
        assert client.post("/categories", json={"restaurant_id": rid, "name": "Evil"}, headers=acc.headers).status_code == 403
        assert client.patch(f"/categories/{cid}", json={"name": "Hacked"}, headers=acc.headers).status_code == 403
        assert client.delete(f"/categories/{cid}", headers=acc.headers).status_code == 403
    assert client.post("/categories", json={"restaurant_id": rid, "name": "Anon"}).status_code == 401

    r = client.patch(f"/categories/{cid}", json={"name": "Beverages", "description": "Hot & cold"}, headers=o.headers)
    assert r.status_code == 200 and r.json()["name"] == "Beverages"
    assert client.patch(f"/categories/{cid}", json={"name": "Mains"}, headers=o.headers).status_code == 409
    client.patch(f"/categories/{cid}", json={"name": "Drinks"}, headers=o.headers)
    assert client.patch("/categories/99999999", json={"name": "Nope"}, headers=o.headers).status_code == 404


# ---------- items ----------
def test_create_item_and_validation(client, shop, customer, other_owner):
    o, cats = shop["owner"], shop["cats"]
    r = client.post("/menu", json=item_payload(shop, name="Paneer Tikka", price="249.50", category_id=cats["Starters"]["id"],
                                               is_vegetarian=True, prep_time_minutes=15, description="Charred cottage cheese"),
                    headers=o.headers)
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["price"] == 249.5 and isinstance(b["price"], float)  # JSON number, not string
    assert b["restaurant_name"] == "Menu Test Cafe" and b["category_name"] == "Starters"
    assert b["is_available"] is True and b["is_vegetarian"] is True

    bad = lambda **kw: client.post("/menu", json=item_payload(shop, **{"name": "Bad Item", "price": "10", **kw}), headers=o.headers)
    assert bad(price="0").status_code == 422
    assert bad(price="-5").status_code == 422
    assert bad(price="10.999").status_code == 422
    assert bad(price="1000000").status_code == 422
    assert bad(price="abc").status_code == 422
    assert bad(prep_time_minutes=0).status_code == 422
    assert bad(name="A").status_code == 422
    assert client.post("/menu", json=item_payload(shop, name="Same", price="1"), headers=o.headers).status_code == 201
    assert client.post("/menu", json=item_payload(shop, name="Same", price="2"), headers=o.headers).status_code == 409
    assert client.post("/menu", json={"restaurant_id": 99999999, "name": "Orphan", "price": "5"}, headers=o.headers).status_code == 404
    # permissions
    p = item_payload(shop, name="Intruder Dish", price="5")
    assert client.post("/menu", json=p).status_code == 401
    assert client.post("/menu", json=p, headers=customer.headers).status_code == 403
    assert client.post("/menu", json=p, headers=other_owner.headers).status_code == 403


def test_category_must_belong_to_same_restaurant(client, shop, other_owner):
    foreign_rest = client.post("/restaurants", json={**RESTAURANT, "name": "Foreign Place"}, headers=other_owner.headers).json()
    foreign_cat = client.post("/categories", json={"restaurant_id": foreign_rest["id"], "name": "Theirs"},
                              headers=other_owner.headers).json()
    r = client.post("/menu", json=item_payload(shop, name="Cross Cat", price="10", category_id=foreign_cat["id"]),
                    headers=shop["owner"].headers)
    assert r.status_code == 400
    ok = client.post("/menu", json=item_payload(shop, name="Own Cat", price="10"), headers=shop["owner"].headers).json()
    r = client.patch(f"/menu/{ok['id']}", json={"category_id": foreign_cat["id"]}, headers=shop["owner"].headers)
    assert r.status_code == 400
    assert client.post("/menu", json=item_payload(shop, name="Ghost Cat", price="10", category_id=99999999),
                       headers=shop["owner"].headers).status_code == 400


def test_update_availability_delete_and_ownership(client, shop, other_owner, customer):
    o = shop["owner"]
    item = client.post("/menu", json=item_payload(shop, name="Masala Dosa", price="80"), headers=o.headers).json()
    iid = item["id"]

    r = client.patch(f"/menu/{iid}", json={"price": "95", "description": "Crispy"}, headers=o.headers)
    assert r.status_code == 200 and r.json()["price"] == 95 and r.json()["name"] == "Masala Dosa"
    assert client.patch(f"/menu/{iid}", json={"price": "-1"}, headers=o.headers).status_code == 422
    r = client.patch(f"/menu/{iid}", json={"category_id": shop["cats"]["Mains"]["id"]}, headers=o.headers)
    assert r.json()["category_name"] == "Mains"
    r = client.patch(f"/menu/{iid}", json={"category_id": None}, headers=o.headers)
    assert r.json()["category_id"] is None and r.json()["category_name"] is None
    assert client.patch(f"/menu/{iid}", json={"name": "Same"}, headers=o.headers).status_code == 409  # dup name

    r = client.patch(f"/menu/{iid}/availability", json={"is_available": False}, headers=o.headers)
    assert r.status_code == 200 and r.json()["is_available"] is False
    assert client.get(f"/menu/{iid}").json()["is_available"] is False

    for acc in (other_owner, customer):
        assert client.patch(f"/menu/{iid}", json={"price": "1"}, headers=acc.headers).status_code == 403
        assert client.patch(f"/menu/{iid}/availability", json={"is_available": True}, headers=acc.headers).status_code == 403
        assert client.delete(f"/menu/{iid}", headers=acc.headers).status_code == 403
        assert client.post(f"/menu/{iid}/image", files={"file": ("a.png", png_bytes(), "image/png")},
                           headers=acc.headers).status_code == 403
    assert client.delete(f"/menu/{iid}").status_code == 401
    assert client.get(f"/menu/{iid}").json()["price"] == 95  # unchanged by rejected attempts

    assert client.delete(f"/menu/{iid}", headers=o.headers).status_code == 204
    assert client.get(f"/menu/{iid}").status_code == 404
    assert client.delete(f"/menu/{iid}", headers=o.headers).status_code == 404


def test_item_image_upload_replace_and_cleanup(client, shop):
    o = shop["owner"]
    item = client.post("/menu", json=item_payload(shop, name="Photogenic Pie", price="120"), headers=o.headers).json()
    r1 = client.post(f"/menu/{item['id']}/image", files={"file": ("a.png", png_bytes(), "image/png")}, headers=o.headers)
    assert r1.status_code == 200
    u1 = r1.json()["image_url"]
    assert u1.startswith("/uploads/food/") and client.get(u1).status_code == 200
    u2 = client.post(f"/menu/{item['id']}/image", files={"file": ("b.png", png_bytes(color=(0, 0, 255)), "image/png")},
                     headers=o.headers).json()["image_url"]
    assert u2 != u1 and client.get(u1).status_code == 404 and client.get(u2).status_code == 200
    assert client.post(f"/menu/{item['id']}/image", files={"file": ("x.png", b"not an image", "image/png")},
                       headers=o.headers).status_code == 415
    client.delete(f"/menu/{item['id']}", headers=o.headers)
    assert client.get(u2).status_code == 404  # image removed with the item


def test_browse_search_filter_sort_paginate(client, make_account):
    o = make_account("RESTAURANT_OWNER")
    rest = client.post("/restaurants", json={**RESTAURANT, "name": "Filter Hall"}, headers=o.headers).json()
    rid = rest["id"]
    cat_a = client.post("/categories", json={"restaurant_id": rid, "name": "Burgers"}, headers=o.headers).json()["id"]
    cat_b = client.post("/categories", json={"restaurant_id": rid, "name": "Shakes"}, headers=o.headers).json()["id"]
    data = [("Cheese Burger", 150, cat_a, True, True), ("Veg Burger", 99, cat_a, True, True),
            ("Chicken Burger", 180, cat_a, False, True), ("Mango Shake", 120, cat_b, True, True),
            ("Oreo Shake", 140, cat_b, True, False), ("100% Cocoa Brownie", 60, None, True, True)]
    for name, price, cat, veg, avail in data:
        r = client.post("/menu", json={"restaurant_id": rid, "name": name, "price": str(price), "category_id": cat,
                                       "is_vegetarian": veg, "is_available": avail,
                                       "description": f"Tasty {name.lower()}"}, headers=o.headers)
        assert r.status_code == 201, r.text
    get = lambda qs: client.get(f"/menu?restaurant_id={rid}&{qs}").json()
    names = lambda d: [i["name"] for i in d["items"]]

    assert get("")["total"] == 6
    assert set(names(get("q=burger"))) == {"Cheese Burger", "Veg Burger", "Chicken Burger"}
    assert names(get("q=TASTY%20mango")) == ["Mango Shake"]  # searches description, case-insensitive
    assert names(get("q=%25")) == ["100% Cocoa Brownie"]  # literal percent
    assert set(names(get(f"category_id={cat_b}"))) == {"Mango Shake", "Oreo Shake"}
    assert set(names(get("min_price=100&max_price=150"))) == {"Cheese Burger", "Mango Shake", "Oreo Shake"}
    assert set(names(get("max_price=99"))) == {"Veg Burger", "100% Cocoa Brownie"}
    assert names(get("min_price=180")) == ["Chicken Burger"]
    assert set(names(get("is_vegetarian=false"))) == {"Chicken Burger"}
    assert "Oreo Shake" not in names(get("is_available=true"))
    assert names(get("is_available=false")) == ["Oreo Shake"]
    assert names(get(f"category_id={cat_a}&max_price=150&is_vegetarian=true&sort_by=price&order=desc")) == ["Cheese Burger", "Veg Burger"]
    assert names(get("sort_by=price&order=asc"))[:2] == ["100% Cocoa Brownie", "Veg Burger"]
    assert names(get("sort_by=price&order=desc"))[0] == "Chicken Burger"
    assert get("min_price=1&max_price=2")["items"] == []

    assert client.get(f"/menu?restaurant_id={rid}&min_price=200&max_price=100").status_code == 400
    assert client.get("/menu?min_price=-1").status_code == 422
    assert client.get("/menu?sort_by=hacked").status_code == 422
    assert client.get("/menu?category_id=abc").status_code == 422

    p1, p2, p3 = (get(f"page={n}&page_size=2&sort_by=name") for n in (1, 2, 3))
    assert [len(p["items"]) for p in (p1, p2, p3)] == [2, 2, 2]
    assert p1["total"] == 6 and p1["pages"] == 3
    all_ids = [i["id"] for p in (p1, p2, p3) for i in p["items"]]
    assert len(set(all_ids)) == 6
    assert get("page=4&page_size=2")["items"] == []

    # cross-restaurant search (no restaurant_id) works for browsing
    cross = client.get("/menu?q=Oreo").json()
    assert any(i["restaurant_name"] == "Filter Hall" for i in cross["items"])


def test_deleting_category_keeps_items(client, shop):
    o = shop["owner"]
    cat = client.post("/categories", json={"restaurant_id": shop["rest"]["id"], "name": "Temp Cat"}, headers=o.headers).json()
    item = client.post("/menu", json=item_payload(shop, name="Survivor Snack", price="30", category_id=cat["id"]),
                       headers=o.headers).json()
    assert client.delete(f"/categories/{cat['id']}", headers=o.headers).status_code == 204
    after = client.get(f"/menu/{item['id']}").json()
    assert after["category_id"] is None and after["name"] == "Survivor Snack"
    assert client.delete(f"/categories/{cat['id']}", headers=o.headers).status_code == 404
