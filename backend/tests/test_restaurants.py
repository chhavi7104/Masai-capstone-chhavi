from sqlalchemy import func, select

from database import SessionLocal
from models import MenuItem
from tests.conftest import RESTAURANT
from tests.test_users import png_bytes


def test_only_owners_can_create(client, customer, make_account):
    assert client.post("/restaurants", json=RESTAURANT).status_code == 401
    assert client.post("/restaurants", json=RESTAURANT, headers=customer.headers).status_code == 403
    courier = make_account("DELIVERY_PARTNER")
    assert client.post("/restaurants", json=RESTAURANT, headers=courier.headers).status_code == 403
    assert client.get("/restaurants/mine", headers=customer.headers).status_code == 403


def test_create_and_get(client, owner, restaurant):
    assert restaurant["owner_id"] == owner.id  # owner comes from the token, never the body
    assert restaurant["name"] == "Spice Garden" and restaurant["is_open"] is True
    assert restaurant["opening_time"] == "09:00:00" and restaurant["item_count"] == 0
    r = client.get(f"/restaurants/{restaurant['id']}")  # public
    assert r.status_code == 200 and r.json()["id"] == restaurant["id"]
    assert client.get("/restaurants/99999999").status_code == 404
    assert client.get("/restaurants/abc").status_code == 422


def test_owner_id_in_body_is_ignored(client, make_account):
    a, b = make_account("RESTAURANT_OWNER"), make_account("RESTAURANT_OWNER")
    r = client.post("/restaurants", json={**RESTAURANT, "name": "Spoof", "owner_id": b.id}, headers=a.headers)
    assert r.status_code == 201 and r.json()["owner_id"] == a.id


def test_duplicate_name_per_owner_but_not_across_owners(client, owner, other_owner, restaurant):
    r = client.post("/restaurants", json=RESTAURANT, headers=owner.headers)
    assert r.status_code == 409
    r = client.post("/restaurants", json={**RESTAURANT, "name": "Spice Garden"}, headers=other_owner.headers)
    assert r.status_code == 201  # different owner may reuse the name
    client.delete(f"/restaurants/{r.json()['id']}", headers=other_owner.headers)


def test_validation(client, owner):
    h = owner.headers
    assert client.post("/restaurants", json={**RESTAURANT, "name": "A"}, headers=h).status_code == 422
    assert client.post("/restaurants", json={**RESTAURANT, "phone": "xx"}, headers=h).status_code == 422
    assert client.post("/restaurants", json={**RESTAURANT, "opening_time": "25:99"}, headers=h).status_code == 422
    assert client.post("/restaurants", json={"name": "Only Name"}, headers=h).status_code == 422
    r = client.post("/restaurants", json={**RESTAURANT, "name": "Z" * 121}, headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_update_by_owner(client, owner, restaurant):
    rid = restaurant["id"]
    r = client.patch(f"/restaurants/{rid}", json={"description": "Updated", "is_open": False, "closing_time": "23:00"},
                     headers=owner.headers)
    assert r.status_code == 200
    body = r.json()
    assert body["description"] == "Updated" and body["is_open"] is False and body["closing_time"] == "23:00:00"
    assert body["name"] == "Spice Garden"  # untouched fields preserved
    client.patch(f"/restaurants/{rid}", json={"is_open": True}, headers=owner.headers)


def test_other_owner_and_customer_cannot_modify(client, other_owner, customer, restaurant):
    rid = restaurant["id"]
    for acc in (other_owner, customer):
        assert client.patch(f"/restaurants/{rid}", json={"name": "Hacked"}, headers=acc.headers).status_code == 403
        assert client.delete(f"/restaurants/{rid}", headers=acc.headers).status_code == 403
        assert client.post(f"/restaurants/{rid}/image", files={"file": ("a.png", png_bytes(), "image/png")},
                           headers=acc.headers).status_code == 403
    assert client.patch(f"/restaurants/{rid}", json={"name": "Hacked"}).status_code == 401
    assert client.get(f"/restaurants/{rid}").json()["name"] == "Spice Garden"


def test_admin_can_manage_any(client, make_admin, restaurant):
    admin = make_admin()
    r = client.patch(f"/restaurants/{restaurant['id']}", json={"phone": "+911234567890"}, headers=admin.headers)
    assert r.status_code == 200
    assert client.post("/restaurants", json={**RESTAURANT, "name": "Admin Made"}, headers=admin.headers).status_code == 201


def test_listing_search_sort_filter_pagination(client, make_account):
    o = make_account("RESTAURANT_OWNER")
    rows = [("Pizza Planet", "Italian", True), ("Pasta Point", "Italian", True), ("Dragon Wok", "Chinese", False),
            ("Taco Tuesday", "Mexican", True), ("100% Juice Bar", "Beverages", True)]
    for name, cuisine, is_open in rows:
        r = client.post("/restaurants", json={**RESTAURANT, "name": name, "cuisine_type": cuisine, "is_open": is_open},
                        headers=o.headers)
        assert r.status_code == 201, r.text

    mine_names = {n for n, _, _ in rows}  # other test modules also create restaurants in the shared DB
    names = lambda r: [x["name"] for x in r.json()["items"]]
    mine = lambda r: [n for n in names(r) if n in mine_names]
    assert set(mine(client.get("/restaurants?q=pizza&page_size=100"))) == {"Pizza Planet"}
    assert set(names(client.get("/restaurants?q=ITALIAN"))) >= {"Pizza Planet", "Pasta Point"}  # case-insens, cuisine match
    assert names(client.get("/restaurants?q=%25")) == ["100% Juice Bar"]  # '%' is literal, not wildcard
    assert names(client.get("/restaurants?q=_")) == []  # '_' is literal too
    assert names(client.get("/restaurants?cuisine_type=chinese")) == ["Dragon Wok"]
    assert "Dragon Wok" not in names(client.get("/restaurants?is_open=true&page_size=100"))
    assert [n for n in names(client.get("/restaurants?is_open=false&page_size=100")) if n in mine_names] == ["Dragon Wok"]

    asc = names(client.get("/restaurants?sort_by=name&order=asc&page_size=100"))
    assert asc == sorted(asc, key=str.lower) or asc == sorted(asc)
    assert names(client.get("/restaurants?sort_by=name&order=desc&page_size=100")) == asc[::-1]
    assert client.get("/restaurants?sort_by=password").status_code == 422
    assert client.get("/restaurants?order=sideways").status_code == 422

    p1 = client.get("/restaurants?page=1&page_size=2").json()
    p2 = client.get("/restaurants?page=2&page_size=2").json()
    assert p1["page_size"] == 2 and len(p1["items"]) == 2 and p1["total"] >= 6
    assert p1["pages"] == -(-p1["total"] // 2)
    assert {x["id"] for x in p1["items"]}.isdisjoint({x["id"] for x in p2["items"]})
    assert client.get("/restaurants?page=0").status_code == 422
    assert client.get("/restaurants?page_size=101").status_code == 422
    assert client.get("/restaurants?page=9999").json()["items"] == []

    assert "Italian" in client.get("/restaurants/cuisines").json()
    mine = client.get("/restaurants/mine", headers=o.headers).json()
    assert len(mine) == 5 and all(r["owner_id"] == o.id for r in mine)


def test_delete_restaurant_cascades(client, make_account):
    o = make_account("RESTAURANT_OWNER")
    rest = client.post("/restaurants", json={**RESTAURANT, "name": "Doomed Diner"}, headers=o.headers).json()
    cat = client.post("/categories", json={"restaurant_id": rest["id"], "name": "Mains"}, headers=o.headers).json()
    item = client.post("/menu", json={"restaurant_id": rest["id"], "category_id": cat["id"], "name": "Burger", "price": "99"},
                       headers=o.headers).json()
    assert client.get(f"/restaurants/{rest['id']}").json()["item_count"] == 1
    assert client.delete(f"/restaurants/{rest['id']}", headers=o.headers).status_code == 204
    assert client.get(f"/restaurants/{rest['id']}").status_code == 404
    assert client.get(f"/menu/{item['id']}").status_code == 404
    with SessionLocal() as db:
        assert db.scalar(select(func.count(MenuItem.id)).where(MenuItem.restaurant_id == rest["id"])) == 0


def test_restaurant_image_upload(client, owner, restaurant):
    r = client.post(f"/restaurants/{restaurant['id']}/image", files={"file": ("r.jpg", png_bytes(), "image/png")},
                    headers=owner.headers)
    assert r.status_code == 200 and r.json()["image_url"].startswith("/uploads/restaurants/")
    assert client.get(r.json()["image_url"]).status_code == 200
