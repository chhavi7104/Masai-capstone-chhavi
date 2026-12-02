import concurrent.futures as cf

import pytest

from database import SessionLocal
from models import MenuItem
from tests.helpers import (
    advance_to_ready, cart_add, deactivate_other_partners, default_address, deliver, get_order, make_address,
    make_shop, place, set_status, types,
)


@pytest.fixture(scope="module")
def world(client, make_account):
    owner, other_owner = make_account("RESTAURANT_OWNER"), make_account("RESTAURANT_OWNER")
    return {"owner": owner, "other_owner": other_owner, "shop": make_shop(client, owner, "Order Kitchen", (("Burger", 100), ("Fries", 50))),
            "other_shop": make_shop(client, other_owner, "Elsewhere Eats")}


# ------------------------------------------------------------------ placing
def test_place_order_validations(client, world, make_account):
    c, shop = make_account("CUSTOMER"), world["shop"]
    addr = make_address(client, c)
    assert client.post("/orders", json={"address_id": addr["id"]}).status_code == 401
    assert client.post("/orders", json={"address_id": addr["id"]}, headers=world["owner"].headers).status_code == 403
    r = client.post("/orders", json={"address_id": addr["id"]}, headers=c.headers)
    assert r.status_code == 400 and "empty" in r.json()["error"]["message"]

    cart_add(client, c, shop["items"]["Burger"], 2)
    assert client.post("/orders", json={}, headers=c.headers).status_code == 422
    assert client.post("/orders", json={"address_id": 99999999}, headers=c.headers).status_code == 400
    other = make_account("CUSTOMER")
    foreign = make_address(client, other)
    r = client.post("/orders", json={"address_id": foreign["id"]}, headers=c.headers)  # someone else's address
    assert r.status_code == 400
    assert client.post("/orders", json={"address_id": addr["id"], "notes": "x" * 301}, headers=c.headers).status_code == 422

    # price shown to the customer no longer matches -> refused with the new total
    r = client.post("/orders", json={"address_id": addr["id"], "expected_total": "1.00"}, headers=c.headers)
    assert r.status_code == 409 and r.json()["error"]["code"] == "price_changed" and r.json()["error"]["details"]["new_total"] == 230
    assert client.get("/cart", headers=c.headers).json()["item_count"] == 2  # cart untouched by refusals


def test_place_order_success_snapshots_and_clears_cart(client, world, make_account):
    c, owner, shop = make_account("CUSTOMER"), world["owner"], world["shop"]
    cart_add(client, c, shop["items"]["Burger"], 2)
    cart_add(client, c, shop["items"]["Fries"], 1)
    addr = make_address(client, c)
    r = client.post("/orders", json={"address_id": addr["id"], "notes": "No onions", "expected_total": "282.50"}, headers=c.headers)
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["order_number"].startswith("CB-") and len(o["order_number"]) == 11
    assert (o["status"], o["payment_status"]) == ("PENDING", "PENDING")
    assert (o["subtotal"], o["delivery_fee"], o["tax_amount"], o["total_amount"]) == (250, 20, 12.5, 282.5)
    assert [(i["item_name"], i["quantity"], i["line_total"]) for i in o["items"]] == [("Burger", 2, 200), ("Fries", 1, 50)]
    assert o["delivery_name"] == "Rohan Gupta" and "Room 214" in o["delivery_address"] and o["notes"] == "No onions"
    assert o["actions"] == ["pay", "cancel"]
    assert [(h["from_status"], h["to_status"]) for h in o["history"]] == [(None, "PENDING")]
    assert client.get("/cart", headers=c.headers).json()["items"] == []  # cart emptied
    assert "ORDER_PLACED" in types(client, c, o["id"])

    # history is immune to later edits of menu, address and saved address
    client.patch(f"/menu/{shop['items']['Burger']}", json={"price": "999", "name": "Renamed Burger"}, headers=owner.headers)
    client.patch(f"/addresses/{addr['id']}", json={"address_line": "Somewhere totally different"}, headers=c.headers)
    again = get_order(client, c, o["id"])
    assert again["items"][0]["item_name"] == "Burger" and again["items"][0]["unit_price"] == 100 and again["total_amount"] == 282.5
    assert "Room 214" in again["delivery_address"]
    client.patch(f"/menu/{shop['items']['Burger']}", json={"price": "100", "name": "Burger"}, headers=owner.headers)


def test_place_order_rejects_unavailable_items_and_closed_restaurants(client, make_account):
    o, c = make_account("RESTAURANT_OWNER"), make_account("CUSTOMER")
    shop = make_shop(client, o, "Picky Place")
    addr = make_address(client, c)
    cart_add(client, c, shop["items"]["Fries"])
    client.patch(f"/menu/{shop['items']['Fries']}/availability", json={"is_available": False}, headers=o.headers)
    r = client.post("/orders", json={"address_id": addr["id"]}, headers=c.headers)
    assert r.status_code == 409 and r.json()["error"]["code"] == "item_unavailable" and "Fries" in r.json()["error"]["message"]
    client.patch(f"/menu/{shop['items']['Fries']}/availability", json={"is_available": True}, headers=o.headers)
    client.patch(f"/restaurants/{shop['id']}", json={"is_open": False}, headers=o.headers)
    r = client.post("/orders", json={"address_id": addr["id"]}, headers=c.headers)
    assert r.status_code == 409 and "closed" in r.json()["error"]["message"]


def test_double_submit_creates_exactly_one_order(client, world, make_account):
    c, shop = make_account("CUSTOMER"), world["shop"]
    cart_add(client, c, shop["items"]["Burger"], 1)
    addr = make_address(client, c)
    with cf.ThreadPoolExecutor(2) as ex:
        res = list(ex.map(lambda _: client.post("/orders", json={"address_id": addr["id"]}, headers=c.headers), range(2)))
    assert sorted(r.status_code for r in res) == [201, 400]  # the loser sees an empty cart
    assert client.get("/orders", headers=c.headers).json()["total"] == 1


# ------------------------------------------------------------------ dummy payment
def test_dummy_payment_failure_retry_success(client, world, make_account):
    c, owner, shop = make_account("CUSTOMER"), world["owner"], world["shop"]
    o = place(client, c, shop, pay=False)
    oid = o["id"]
    pay = lambda outcome, method="CARD": client.post(f"/payments/orders/{oid}/pay", json={"method": method, "outcome": outcome}, headers=c.headers)

    # the restaurant can't see an unpaid order
    assert client.get(f"/orders/{oid}", headers=owner.headers).status_code == 404
    assert oid not in [x["id"] for x in client.get("/orders?page_size=100", headers=owner.headers).json()["items"]]

    assert pay("SUCCESS", "BITCOIN").status_code == 422  # unknown method
    assert pay("MAYBE").status_code == 422
    f = pay("FAILURE")
    assert f.status_code == 200 and f.json()["payment_status"] == "FAILED" and f.json()["payment"]["status"] == "FAILED"
    assert f.json()["payment"]["failure_reason"] and f.json()["payment"]["transaction_ref"].startswith("DUMMY-")
    assert get_order(client, c, oid)["payment_status"] == "FAILED"
    assert "PAYMENT_FAILED" in types(client, c, oid)
    assert client.get(f"/orders/{oid}", headers=owner.headers).status_code == 404  # still invisible

    s = pay("SUCCESS", "UPI")
    assert s.status_code == 200 and s.json()["payment_status"] == "SUCCESS" and s.json()["order_status"] == "PENDING"
    d = get_order(client, c, oid)
    assert d["payment_status"] == "SUCCESS" and d["payment_method"] == "UPI" and "pay" not in d["actions"]
    assert [p["status"] for p in d["payments"]] == ["FAILED", "SUCCESS"]
    assert {"PAYMENT_SUCCESS"} <= set(types(client, c, oid)) and "NEW_ORDER" in types(client, owner, oid)
    assert get_order(client, owner, oid)["actions"] == ["accept", "reject"]  # now visible to the owner

    assert pay("SUCCESS").status_code == 409  # can't pay twice
    attempts = client.get(f"/payments/orders/{oid}", headers=c.headers).json()
    assert len(attempts) == 2
    # permissions
    other = make_account("CUSTOMER")
    assert client.post(f"/payments/orders/{oid}/pay", json={"method": "UPI"}, headers=other.headers).status_code == 404
    assert client.get(f"/payments/orders/{oid}", headers=other.headers).status_code == 404
    assert client.post(f"/payments/orders/{oid}/pay", json={"method": "UPI"}, headers=owner.headers).status_code == 403
    assert client.post(f"/payments/orders/{oid}/pay", json={"method": "UPI"}).status_code == 401


# ------------------------------------------------------------------ access control
def test_order_access_control(client, world, make_account):
    c, other, owner, other_owner = make_account("CUSTOMER"), make_account("CUSTOMER"), world["owner"], world["other_owner"]
    partner = make_account("DELIVERY_PARTNER")
    o = place(client, c, world["shop"])
    oid = o["id"]
    assert client.get(f"/orders/{oid}").status_code == 401
    for stranger in (other, other_owner, partner):
        assert client.get(f"/orders/{oid}", headers=stranger.headers).status_code == 404
    assert get_order(client, c, oid)["id"] == oid and get_order(client, owner, oid)["id"] == oid
    assert client.get("/orders/99999999", headers=c.headers).status_code == 404
    assert client.get("/orders", headers=partner.headers).status_code == 403  # partners use /deliveries
    assert oid not in [x["id"] for x in client.get("/orders?page_size=100", headers=other.headers).json()["items"]]
    assert oid not in [x["id"] for x in client.get("/orders?page_size=100", headers=other_owner.headers).json()["items"]]


# ------------------------------------------------------------------ lifecycle
def test_full_lifecycle_with_delivery_and_notifications(client, world, make_account):
    c, owner, shop = make_account("CUSTOMER"), world["owner"], world["shop"]
    partner = make_account("DELIVERY_PARTNER")
    oid = place(client, c, shop, (("Burger", 2),))["id"]

    assert set_status(client, owner, oid, "ACCEPTED").json()["status"] == "ACCEPTED"
    assert set_status(client, owner, oid, "PREPARING").json()["status"] == "PREPARING"
    d = set_status(client, owner, oid, "READY_FOR_PICKUP").json()
    assert d["status"] == "READY_FOR_PICKUP" and "assign" in d["actions"]

    # delivery assignment + partner flow
    r = client.post(f"/orders/{oid}/assign", json={"delivery_partner_id": partner.id}, headers=owner.headers)
    assert r.status_code == 200 and r.json()["delivery_partner_name"] == partner.user["full_name"]
    cust_view = get_order(client, c, oid)
    assert cust_view["delivery_partner"]["id"] == partner.id and cust_view["delivery_partner"]["phone"] is None  # phone hidden until accepted
    pr = client.patch(f"/deliveries/{oid}/status", json={"status": "OUT_FOR_DELIVERY"}, headers=partner.headers)
    assert pr.status_code == 409 and "Accept the delivery" in pr.json()["error"]["message"]
    assert client.post(f"/deliveries/{oid}/accept", headers=partner.headers).status_code == 200
    assert client.post(f"/deliveries/{oid}/accept", headers=partner.headers).status_code == 409
    out = client.patch(f"/deliveries/{oid}/status", json={"status": "OUT_FOR_DELIVERY"}, headers=partner.headers)
    assert out.status_code == 200 and out.json()["status"] == "OUT_FOR_DELIVERY" and out.json()["actions"] == ["deliver"]
    done = client.patch(f"/deliveries/{oid}/status", json={"status": "DELIVERED"}, headers=partner.headers)
    assert done.status_code == 200 and done.json()["delivered_at"]

    final = get_order(client, c, oid)
    assert final["status"] == "DELIVERED" and final["delivery_accepted"] and final["delivered_at"]
    assert "request_refund" in final["actions"] and "review" in final["actions"]
    timeline = [h["to_status"] for h in final["history"] if h["from_status"] != h["to_status"]]
    assert timeline == ["PENDING", "ACCEPTED", "PREPARING", "READY_FOR_PICKUP", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert [h["actor_role"] for h in final["history"] if h["to_status"] == "ACCEPTED"] == ["OWNER"]
    assert any("Delivery partner assigned" in (h["note"] or "") for h in final["history"])

    ct = types(client, c, oid)
    for t in ("ORDER_PLACED", "PAYMENT_SUCCESS", "ORDER_ACCEPTED", "ORDER_PREPARING", "ORDER_READY", "DELIVERY_ASSIGNED", "ORDER_OUT_FOR_DELIVERY", "ORDER_DELIVERED"):
        assert t in ct, f"customer missing {t}: {ct}"
    pt = types(client, partner, oid)
    assert "DELIVERY_ASSIGNED" in pt
    ot = types(client, owner, oid)
    assert {"NEW_ORDER", "DELIVERY_ACCEPTED", "ORDER_OUT_FOR_DELIVERY", "ORDER_DELIVERED"} <= set(ot)


def test_invalid_transitions_are_rejected(client, world, make_account):
    c, owner, shop = make_account("CUSTOMER"), world["owner"], world["shop"]
    oid = place(client, c, shop)["id"]
    for bad in ("PREPARING", "READY_FOR_PICKUP"):  # can't skip ahead
        r = set_status(client, owner, oid, bad)
        assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_transition"
    assert r.json()["error"]["details"]["current"] == "PENDING"
    for forbidden in ("OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED", "REFUNDED", "REFUND_REQUESTED"):
        assert set_status(client, owner, oid, forbidden).status_code == 403  # owner can never set these here
    assert client.patch(f"/orders/{oid}/status", json={"status": "NOPE"}, headers=owner.headers).status_code == 422
    set_status(client, owner, oid, "ACCEPTED")
    assert set_status(client, owner, oid, "ACCEPTED").status_code == 409  # no repeats
    set_status(client, owner, oid, "PREPARING")
    assert set_status(client, owner, oid, "ACCEPTED").status_code == 409  # no going backwards
    assert set_status(client, owner, oid, "REJECTED", "too late").status_code == 409  # can only reject while pending
    assert get_order(client, c, oid)["status"] == "PREPARING"


def test_customers_and_partners_cannot_change_restaurant_statuses(client, world, make_account):
    c, owner, shop = make_account("CUSTOMER"), world["owner"], world["shop"]
    partner, other_owner = make_account("DELIVERY_PARTNER"), world["other_owner"]
    oid = place(client, c, shop)["id"]
    for to in ("ACCEPTED", "PREPARING", "REJECTED", "READY_FOR_PICKUP", "DELIVERED", "CANCELLED"):
        assert set_status(client, c, oid, to, "x").status_code == 403, to
        assert set_status(client, partner, oid, to, "x").status_code == 403, to
    assert client.patch(f"/orders/{oid}/status", json={"status": "ACCEPTED"}).status_code == 401
    assert set_status(client, other_owner, oid, "ACCEPTED").status_code == 404  # another restaurant's order
    assert client.post(f"/orders/{oid}/assign", json={}, headers=c.headers).status_code == 403
    assert get_order(client, c, oid)["status"] == "PENDING"


def test_reject_requires_reason_and_refunds_paid_order(client, world, make_account):
    c, owner, shop = make_account("CUSTOMER"), world["owner"], world["shop"]
    oid = place(client, c, shop)["id"]
    assert set_status(client, owner, oid, "REJECTED").status_code == 400
    assert set_status(client, owner, oid, "REJECTED", "   ").status_code == 400
    r = set_status(client, owner, oid, "REJECTED", "Kitchen is out of buns")
    assert r.status_code == 200 and r.json()["status"] == "REJECTED"
    d = get_order(client, c, oid)
    assert d["rejection_reason"] == "Kitchen is out of buns" and d["payment_status"] == "REFUNDED"
    assert d["payments"][-1]["status"] == "REFUNDED" and d["actions"] == []
    assert "ORDER_REJECTED" in types(client, c, oid)
    assert any("refunded" in n["message"] for n in client.get("/notifications", headers=c.headers).json()["items"] if n["order_id"] == oid)
    assert set_status(client, owner, oid, "ACCEPTED").status_code == 409  # terminal


def test_customer_cancellation_rules(client, world, make_account):
    c, owner, shop = make_account("CUSTOMER"), world["owner"], world["shop"]
    cancel = lambda oid, who=c, reason="changed my mind": client.post(f"/orders/{oid}/cancel", json={"reason": reason}, headers=who.headers)

    unpaid = place(client, c, shop, pay=False)["id"]
    r = cancel(unpaid)
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED" and r.json()["payment_status"] == "PENDING"  # nothing to refund
    assert cancel(unpaid).status_code == 409  # already cancelled

    paid = place(client, c, shop)["id"]
    assert cancel(paid, make_account("CUSTOMER")).status_code == 404  # not their order
    assert cancel(paid, owner).status_code == 403
    r = cancel(paid)
    assert r.status_code == 200 and r.json()["payment_status"] == "REFUNDED" and r.json()["cancellation_reason"] == "changed my mind"
    assert "ORDER_CANCELLED" in types(client, owner, paid)  # the restaurant is told about paid cancellations

    accepted = place(client, c, shop)["id"]
    set_status(client, owner, accepted, "ACCEPTED")
    assert cancel(accepted).status_code == 200  # still allowed after acceptance

    preparing = place(client, c, shop)["id"]
    set_status(client, owner, preparing, "ACCEPTED"); set_status(client, owner, preparing, "PREPARING")
    r = cancel(preparing)
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_transition"
    assert get_order(client, c, preparing)["status"] == "PREPARING"
    assert client.post(f"/orders/{preparing}/cancel", headers=c.headers).status_code == 409  # body is optional


def test_cancel_vs_accept_race_has_one_winner(client, world, make_account):
    c, owner = make_account("CUSTOMER"), world["owner"]
    oid = place(client, c, world["shop"])["id"]
    with cf.ThreadPoolExecutor(2) as ex:
        f1 = ex.submit(lambda: client.post(f"/orders/{oid}/cancel", json={}, headers=c.headers))
        f2 = ex.submit(lambda: set_status(client, owner, oid, "ACCEPTED"))
        r1, r2 = f1.result(), f2.result()
    final = get_order(client, c, oid)["status"]
    # either order is legal (accept then cancel, or cancel then a refused accept) but never a corrupt state
    assert final in ("CANCELLED",) or (final == "ACCEPTED" and r1.status_code == 409)
    assert (r1.status_code, r2.status_code) in [(200, 409), (200, 200), (409, 200)]


# ------------------------------------------------------------------ delivery assignment
def test_assignment_rules_and_auto_pick(client, world, make_account):
    c, owner, shop = make_account("CUSTOMER"), world["owner"], world["shop"]
    p1, p2 = make_account("DELIVERY_PARTNER"), make_account("DELIVERY_PARTNER")
    deactivate_other_partners([p1.id, p2.id])
    o1, o2 = place(client, c, shop)["id"], place(client, c, shop)["id"]
    assign = lambda oid, body, who=owner: client.post(f"/orders/{oid}/assign", json=body, headers=who.headers)

    assert assign(o1, {}).status_code == 409  # still PENDING: nothing to deliver yet
    advance_to_ready(client, owner, o1); advance_to_ready(client, owner, o2)
    assert assign(o1, {"delivery_partner_id": world["owner"].id}).status_code == 400  # not a delivery partner
    assert assign(o1, {"delivery_partner_id": 99999999}).status_code == 400
    assert assign(o1, {}, make_account("CUSTOMER")).status_code == 403
    assert assign(o1, {}, world["other_owner"]).status_code == 404

    pl = client.get("/deliveries/partners", headers=owner.headers).json()
    assert {p["id"] for p in pl} == {p1.id, p2.id} and all(p["active_deliveries"] == 0 for p in pl)
    assert client.get("/deliveries/partners", headers=c.headers).status_code == 403

    first = assign(o1, {}).json()  # auto-pick: both idle -> lowest id
    assert first["delivery_partner_name"] == p1.user["full_name"]
    second = assign(o2, {}).json()  # p1 now busy -> least busy is p2
    assert second["delivery_partner_name"] == p2.user["full_name"]
    counts = {p["id"]: p["active_deliveries"] for p in client.get("/deliveries/partners", headers=owner.headers).json()}
    assert counts == {p1.id: 1, p2.id: 1}

    # reassigning resets acceptance and tells the previous partner
    client.post(f"/deliveries/{o1}/accept", headers=p1.headers)
    r = assign(o1, {"delivery_partner_id": p2.id}).json()
    assert r["delivery_partner_name"] == p2.user["full_name"] and r["delivery_accepted"] is False
    assert "DELIVERY_UNASSIGNED" in types(client, p1, o1)
    assert client.get(f"/deliveries/{o1}", headers=p1.headers).status_code == 404  # p1 lost access

    # no partners at all -> clear error
    deactivate_other_partners([])
    assert assign(o2, {}).status_code == 409


def test_partner_views_filters_and_decline(client, world, make_account):
    c, owner, shop = make_account("CUSTOMER"), world["owner"], world["shop"]
    p, other_p = make_account("DELIVERY_PARTNER"), make_account("DELIVERY_PARTNER")
    ids = [place(client, c, shop, (("Burger", i + 1),))["id"] for i in range(3)]
    for oid in ids:
        advance_to_ready(client, owner, oid)
        client.post(f"/orders/{oid}/assign", json={"delivery_partner_id": p.id}, headers=owner.headers)

    sc = lambda scope, extra="": client.get(f"/deliveries?scope={scope}{extra}", headers=p.headers).json()
    assert sc("assigned")["total"] == 3 and sc("active")["total"] == 0 and sc("completed")["total"] == 0
    st = client.get("/deliveries/stats", headers=p.headers).json()
    assert st["awaiting_acceptance"] == 3 and st["active"] == 0 and st["total_assigned"] == 3

    d = client.get(f"/deliveries/{ids[0]}", headers=p.headers).json()  # pickup + drop-off details
    assert d["restaurant_name"] == "Order Kitchen" and d["restaurant_address"] and d["customer_name"] == "Rohan Gupta"
    assert "Room 214" in d["customer_address"] and d["customer_phone"] and d["items"][0]["name"] == "Burger"
    assert d["actions"] == ["accept_delivery", "decline_delivery"]

    client.post(f"/deliveries/{ids[0]}/accept", headers=p.headers)
    client.post(f"/deliveries/{ids[1]}/accept", headers=p.headers)
    assert sc("assigned")["total"] == 1 and sc("active")["total"] == 2
    # decline hands the order back to the restaurant
    assert client.post(f"/deliveries/{ids[2]}/decline", json={"reason": "bike broke"}, headers=p.headers).status_code == 204
    assert client.get(f"/deliveries/{ids[2]}", headers=p.headers).status_code == 404
    assert get_order(client, owner, ids[2])["delivery_partner"] is None
    assert "DELIVERY_DECLINED" in types(client, owner, ids[2])
    assert client.post(f"/deliveries/{ids[0]}/decline", json={}, headers=p.headers).status_code == 409  # already accepted

    # complete one delivery
    client.patch(f"/deliveries/{ids[0]}/status", json={"status": "OUT_FOR_DELIVERY"}, headers=p.headers)
    assert client.patch(f"/deliveries/{ids[1]}/status", json={"status": "DELIVERED"}, headers=p.headers).status_code == 409  # skipped pickup
    client.patch(f"/deliveries/{ids[0]}/status", json={"status": "DELIVERED"}, headers=p.headers)
    assert sc("completed")["total"] == 1 and sc("active")["total"] == 1 and sc("all")["total"] == 2
    assert sc("all", f"&status=DELIVERED")["total"] == 1
    assert sc("all", "&date_from=2000-01-01&date_to=2000-01-02")["total"] == 0
    assert sc("all", "&date_from=2000-01-01")["total"] == 2
    assert sc("all", f"&q={d['order_number']}")["total"] == 1
    assert sc("all", "&status=DELIVERED&status=READY_FOR_PICKUP")["total"] == 2
    stats = client.get("/deliveries/stats", headers=p.headers).json()
    assert stats["completed"] == 1 and stats["completed_today"] == 1 and stats["active"] == 1 and stats["out_for_delivery"] == 0

    # isolation and permissions
    assert client.get(f"/deliveries/{ids[1]}", headers=other_p.headers).status_code == 404
    assert client.post(f"/deliveries/{ids[1]}/accept", headers=other_p.headers).status_code == 404
    assert client.patch(f"/deliveries/{ids[1]}/status", json={"status": "OUT_FOR_DELIVERY"}, headers=other_p.headers).status_code == 404
    assert sc("all")["total"] == 2 and client.get("/deliveries?scope=all", headers=other_p.headers).json()["total"] == 0
    assert client.get("/deliveries", headers=c.headers).status_code == 403
    assert client.get("/deliveries", headers=owner.headers).status_code == 403
    assert client.get("/deliveries").status_code == 401
    assert client.patch(f"/deliveries/{ids[1]}/status", json={"status": "ACCEPTED"}, headers=p.headers).status_code == 422
    assert client.get("/deliveries?scope=bogus", headers=p.headers).status_code == 422


def test_pickup_requires_ready_status(client, world, make_account):
    c, owner, p = make_account("CUSTOMER"), world["owner"], make_account("DELIVERY_PARTNER")
    oid = place(client, c, world["shop"])["id"]
    set_status(client, owner, oid, "ACCEPTED")
    client.post(f"/orders/{oid}/assign", json={"delivery_partner_id": p.id}, headers=owner.headers)
    client.post(f"/deliveries/{oid}/accept", headers=p.headers)
    r = client.patch(f"/deliveries/{oid}/status", json={"status": "OUT_FOR_DELIVERY"}, headers=p.headers)
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_transition"  # food isn't ready


# ------------------------------------------------------------------ lists, filters, stats
def test_order_lists_filters_and_stats(client, make_account):
    owner, c, c2 = make_account("RESTAURANT_OWNER"), make_account("CUSTOMER"), make_account("CUSTOMER")
    shop = make_shop(client, owner, "Filter Foods", (("Burger", 100), ("Fries", 50)))
    a = place(client, c, shop, (("Burger", 1),))              # 100 + 20 + 5 = 125
    b = place(client, c, shop, (("Burger", 2), ("Fries", 1)))  # 282.5
    d = place(client, c2, shop, (("Fries", 1),))              # 50 + 20 + 2.5 = 72.5
    unpaid = place(client, c, shop, pay=False)
    set_status(client, owner, b["id"], "ACCEPTED")
    set_status(client, owner, d["id"], "REJECTED", "no stock")

    ids = lambda r: [x["id"] for x in r.json()["items"]]
    mine = client.get("/orders?page_size=100", headers=c.headers)
    assert set(ids(mine)) == {a["id"], b["id"], unpaid["id"]} and mine.json()["total"] == 3  # own orders only (incl. unpaid)
    assert ids(client.get("/orders", headers=c.headers))[0] == unpaid["id"]  # newest first
    assert set(ids(client.get("/orders?status=ACCEPTED", headers=c.headers))) == {b["id"]}
    assert set(ids(client.get("/orders?status=ACCEPTED&status=PENDING", headers=c.headers))) == {a["id"], b["id"], unpaid["id"]}
    assert client.get("/orders?status=WRONG", headers=c.headers).status_code == 422
    assert set(ids(client.get("/orders?payment_status=PENDING", headers=c.headers))) == {unpaid["id"]}
    assert ids(client.get(f"/orders?q={b['order_number']}", headers=c.headers)) == [b["id"]]
    asc = client.get("/orders?q=filter%20foods&sort_by=total_amount&order=asc&page_size=100", headers=c.headers).json()["items"]
    assert [x["total_amount"] for x in asc] == sorted(x["total_amount"] for x in asc) and len(asc) == 3  # q matches the restaurant name
    assert client.get("/orders?sort_by=total_amount&order=desc", headers=c.headers).json()["items"][0]["total_amount"] == 282.5
    assert client.get("/orders?date_from=2000-01-01&date_to=2000-01-31", headers=c.headers).json()["total"] == 0
    assert client.get("/orders?date_from=2000-01-01", headers=c.headers).json()["total"] == 3
    assert client.get("/orders?date_from=2999-01-01", headers=c.headers).json()["total"] == 0
    assert client.get("/orders?date_from=nonsense", headers=c.headers).status_code == 422
    p = client.get("/orders?page=2&page_size=2", headers=c.headers).json()
    assert p["total"] == 3 and len(p["items"]) == 1 and p["pages"] == 2

    # owner view: paid orders only, filter by status / customer name
    o_all = client.get("/orders?page_size=100", headers=owner.headers).json()
    assert o_all["total"] == 3 and unpaid["id"] not in [x["id"] for x in o_all["items"]]
    assert ids(client.get("/orders?status=PENDING", headers=owner.headers)) == [a["id"]]
    assert set(ids(client.get(f"/orders?q={c2.user['full_name'].split()[0]}", headers=owner.headers))) >= {d["id"]}
    assert client.get(f"/orders?restaurant_id={shop['id']}&status=REJECTED", headers=owner.headers).json()["total"] == 1
    assert client.get(f"/orders?restaurant_id={shop['id']+9999}", headers=owner.headers).json()["total"] == 0

    s = client.get("/orders/stats", headers=owner.headers).json()
    assert s["total_orders"] == 3 and s["by_status"]["PENDING"] == 1 and s["by_status"]["ACCEPTED"] == 1 and s["by_status"]["REJECTED"] == 1
    assert s["pending_orders"] == 1 and s["active_orders"] == 2 and s["today_orders"] == 3
    assert s["gross_sales"] == 125 + 282.5 and s["average_order_value"] == (125 + 282.5) / 2  # rejected + refunded excluded
    assert s["pending_refunds"] == 0 and s["average_rating"] is None
    assert client.get("/orders/stats?date_from=2000-01-01&date_to=2000-01-02", headers=owner.headers).json()["total_orders"] == 0
    cs = client.get("/orders/stats", headers=c.headers).json()
    assert cs["total_orders"] == 3 and cs["total_spent"] == 125 + 282.5 and cs["gross_sales"] is None


def test_restaurant_with_orders_cannot_be_deleted_but_items_can(client, world, make_account):
    o, c = make_account("RESTAURANT_OWNER"), make_account("CUSTOMER")
    shop = make_shop(client, o, "History Hall")
    oid = place(client, c, shop, (("Burger", 1),))["id"]
    r = client.delete(f"/restaurants/{shop['id']}", headers=o.headers)
    assert r.status_code == 409 and "order history" in r.json()["error"]["message"]
    assert client.get(f"/restaurants/{shop['id']}").status_code == 200
    # deleting a menu item leaves historic orders intact (snapshot)
    assert client.delete(f"/menu/{shop['items']['Burger']}", headers=o.headers).status_code == 204
    d = get_order(client, c, oid)
    assert d["items"][0]["item_name"] == "Burger" and d["items"][0]["menu_item_id"] is None
    # restaurants without orders can still be deleted (Part 1 behaviour)
    empty = make_shop(client, o, "No History Hut")
    assert client.delete(f"/restaurants/{empty['id']}", headers=o.headers).status_code == 204
