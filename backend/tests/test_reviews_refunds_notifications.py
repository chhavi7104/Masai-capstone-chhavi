import pytest

from tests.helpers import age_delivery, deliver, get_order, make_shop, place, set_status, types


@pytest.fixture(scope="module")
def kit(client, make_account):
    owner, partner = make_account("RESTAURANT_OWNER"), make_account("DELIVERY_PARTNER")
    return {"owner": owner, "partner": partner, "shop": make_shop(client, owner, "Review Kitchen", (("Burger", 100), ("Fries", 50)))}


def delivered(client, kit, cust, lines=(("Burger", 1),)):
    oid = place(client, cust, kit["shop"], lines)["id"]
    deliver(client, kit["owner"], kit["partner"], oid)
    return oid


# ------------------------------------------------------------------ reviews
def test_review_rules(client, kit, make_account):
    c, other, owner = make_account("CUSTOMER"), make_account("CUSTOMER"), kit["owner"]
    pending = place(client, c, kit["shop"])["id"]
    r = client.post("/reviews", json={"order_id": pending, "rating": 5}, headers=c.headers)
    assert r.status_code == 409 and "delivered" in r.json()["error"]["message"]  # only delivered orders

    oid = delivered(client, kit, c)
    assert "review" in get_order(client, c, oid)["actions"]
    assert client.post("/reviews", json={"order_id": oid, "rating": 5}).status_code == 401
    assert client.post("/reviews", json={"order_id": oid, "rating": 5}, headers=owner.headers).status_code == 403
    assert client.post("/reviews", json={"order_id": oid, "rating": 5}, headers=other.headers).status_code == 404  # not their order
    for bad in (0, 6, -1):
        assert client.post("/reviews", json={"order_id": oid, "rating": bad}, headers=c.headers).status_code == 422
    assert client.post("/reviews", json={"order_id": oid, "rating": "x"}, headers=c.headers).status_code == 422
    assert client.post("/reviews", json={"order_id": oid, "rating": 4, "comment": "x" * 1001}, headers=c.headers).status_code == 422
    assert client.post("/reviews", json={"order_id": 99999999, "rating": 4}, headers=c.headers).status_code == 404

    r = client.post("/reviews", json={"order_id": oid, "rating": 4, "comment": "  Tasty, a bit slow  "}, headers=c.headers)
    assert r.status_code == 201
    rv = r.json()
    assert rv["rating"] == 4 and rv["comment"] == "Tasty, a bit slow" and rv["restaurant_name"] == "Review Kitchen"
    assert rv["reviewer_name"].startswith(c.user["full_name"].split()[0]) and c.user["email"] not in str(rv)  # no PII leak
    dup = client.post("/reviews", json={"order_id": oid, "rating": 1}, headers=c.headers)
    assert dup.status_code == 409 and "already reviewed" in dup.json()["error"]["message"]  # no duplicates
    d = get_order(client, c, oid)
    assert d["review"]["rating"] == 4 and "review" not in d["actions"]
    assert "NEW_REVIEW" in types(client, owner, oid)
    mine = client.get("/reviews/mine", headers=c.headers).json()
    assert mine["total"] == 1 and mine["items"][0]["order_id"] == oid
    assert client.get("/reviews/mine", headers=owner.headers).status_code == 403
    assert client.get("/reviews/mine", headers=other.headers).json()["total"] == 0


def test_review_visibility_ratings_and_owner_views(client, kit, make_account):
    owner = make_account("RESTAURANT_OWNER")
    shop = make_shop(client, owner, "Rated Place")
    sh = {"owner": owner, "partner": kit["partner"], "shop": shop}
    ratings = [5, 4, 3, 5]
    custs = [make_account("CUSTOMER") for _ in ratings]
    for cu, rt in zip(custs, ratings):
        oid = delivered(client, sh, cu)
        assert client.post("/reviews", json={"order_id": oid, "rating": rt, "comment": f"rated {rt}"}, headers=cu.headers).status_code == 201

    rid = shop["id"]
    pub = client.get(f"/reviews?restaurant_id={rid}")  # public, no login needed
    assert pub.status_code == 200 and pub.json()["total"] == 4
    assert client.get(f"/reviews?restaurant_id={rid}&rating=5").json()["total"] == 2
    assert client.get(f"/reviews?restaurant_id={rid}&page_size=2").json()["pages"] == 2
    assert client.get("/reviews").status_code == 422 and client.get("/reviews?restaurant_id=99999999").status_code == 404
    s = client.get(f"/reviews/summary?restaurant_id={rid}").json()
    assert s["count"] == 4 and s["average"] == 4.25 and s["distribution"] == {"1": 0, "2": 0, "3": 1, "4": 1, "5": 2}
    r = client.get(f"/restaurants/{rid}").json()  # Part 1 endpoint now carries ratings
    assert r["rating_avg"] == 4.3 and r["rating_count"] == 4  # 4.25 rounds half-up for display
    listing = client.get("/restaurants?q=Rated%20Place").json()["items"][0]
    assert listing["rating_count"] == 4
    assert client.get("/restaurants/%d" % kit["shop"]["id"]).json()["rating_count"] == 1

    # owner dashboards
    ov = client.get("/reviews/owner", headers=owner.headers).json()
    assert ov["total"] == 4 and all(i["restaurant_id"] == rid for i in ov["items"])
    assert client.get("/reviews/owner?rating=3", headers=owner.headers).json()["total"] == 1
    assert client.get(f"/reviews/owner?restaurant_id={rid}", headers=owner.headers).json()["total"] == 4
    assert client.get("/reviews/owner/summary", headers=owner.headers).json()["average"] == 4.25
    assert client.get("/reviews/owner", headers=kit["owner"].headers).json()["total"] == 1  # another owner sees only their own
    for who in (custs[0], kit["partner"]):
        assert client.get("/reviews/owner", headers=who.headers).status_code == 403
    assert client.get("/reviews/owner").status_code == 401
    st = client.get("/orders/stats", headers=owner.headers).json()
    assert st["average_rating"] == 4.25 and st["rating_count"] == 4


# ------------------------------------------------------------------ refunds
def test_refund_request_rules(client, kit, make_account):
    c, other, owner = make_account("CUSTOMER"), make_account("CUSTOMER"), kit["owner"]
    pending = place(client, c, kit["shop"])["id"]
    r = client.post("/refunds", json={"order_id": pending, "reason": "Changed my mind"}, headers=c.headers)
    assert r.status_code == 409  # only after delivery

    oid = delivered(client, kit, c)
    assert "request_refund" in get_order(client, c, oid)["actions"]
    body = {"order_id": oid, "reason": "Food arrived cold and spilled"}
    assert client.post("/refunds", json=body).status_code == 401
    assert client.post("/refunds", json=body, headers=owner.headers).status_code == 403
    assert client.post("/refunds", json=body, headers=other.headers).status_code == 404
    assert client.post("/refunds", json={**body, "reason": "no"}, headers=c.headers).status_code == 422  # reason required
    assert client.post("/refunds", json={"order_id": oid}, headers=c.headers).status_code == 422

    r = client.post("/refunds", json=body, headers=c.headers)
    assert r.status_code == 201
    rf = r.json()
    assert rf["status"] == "REQUESTED" and rf["amount"] == 125 and rf["order_number"] and rf["customer_name"] == c.user["full_name"]
    assert get_order(client, c, oid)["status"] == "REFUND_REQUESTED"
    assert get_order(client, c, oid)["refund"]["status"] == "REQUESTED"
    assert "REFUND_REQUESTED" in types(client, owner, oid)
    assert client.post("/refunds", json=body, headers=c.headers).status_code == 409  # one request per order
    assert client.post("/reviews", json={"order_id": oid, "rating": 5}, headers=c.headers).status_code == 409  # no longer DELIVERED

    # window: a delivery older than the refund window can't be refunded
    old = delivered(client, kit, c)
    age_delivery(old, 8)
    assert "request_refund" not in get_order(client, c, old)["actions"]
    r = client.post("/refunds", json={"order_id": old, "reason": "Too late probably"}, headers=c.headers)
    assert r.status_code == 409 and "within 7 days" in r.json()["error"]["message"]
    # a refunded-then-cancelled style order can't be refunded either: rejected orders have no delivery
    rej = place(client, c, kit["shop"])["id"]
    set_status(client, owner, rej, "REJECTED", "no stock")
    assert client.post("/refunds", json={"order_id": rej, "reason": "Refund please"}, headers=c.headers).status_code == 409


def test_refund_approval_flow(client, kit, make_account):
    c, owner, partner = make_account("CUSTOMER"), kit["owner"], kit["partner"]
    oid = delivered(client, kit, c)
    rid = client.post("/refunds", json={"order_id": oid, "reason": "Wrong item delivered"}, headers=c.headers).json()["id"]

    # owner sees it; others don't
    lst = client.get("/refunds?status=REQUESTED", headers=owner.headers).json()
    assert rid in [x["id"] for x in lst["items"]]
    assert client.get(f"/refunds/{rid}", headers=owner.headers).json()["reason"] == "Wrong item delivered"
    other_owner = make_account("RESTAURANT_OWNER")
    assert client.get(f"/refunds/{rid}", headers=other_owner.headers).status_code == 404
    assert client.get(f"/refunds/{rid}", headers=make_account("CUSTOMER").headers).status_code == 404
    assert rid not in [x["id"] for x in client.get("/refunds", headers=other_owner.headers).json()["items"]]
    assert client.get("/orders/stats", headers=owner.headers).json()["pending_refunds"] >= 1

    # customers / partners / strangers can't decide
    for who in (c, partner):
        assert client.post(f"/refunds/{rid}/approve", headers=who.headers).status_code == 403
        assert client.post(f"/refunds/{rid}/reject", json={"reason": "nope nope"}, headers=who.headers).status_code == 403
    assert client.post(f"/refunds/{rid}/approve", headers=other_owner.headers).status_code == 404
    assert client.post(f"/refunds/{rid}/approve").status_code == 401

    r = client.post(f"/refunds/{rid}/approve", headers=owner.headers)
    assert r.status_code == 200 and r.json()["status"] == "APPROVED" and r.json()["decided_at"]
    d = get_order(client, c, oid)
    assert d["status"] == "REFUNDED" and d["payment_status"] == "REFUNDED" and d["payments"][-1]["status"] == "REFUNDED"
    assert d["refund"]["status"] == "APPROVED" and d["actions"] == []
    assert "REFUND_APPROVED" in types(client, c, oid)
    assert client.get(f"/refunds/{rid}", headers=c.headers).json()["status"] == "APPROVED"  # customer can track it
    assert client.get("/refunds?status=APPROVED", headers=c.headers).json()["total"] >= 1
    # decisions are final
    assert client.post(f"/refunds/{rid}/approve", headers=owner.headers).status_code == 409
    assert client.post(f"/refunds/{rid}/reject", json={"reason": "changed my mind"}, headers=owner.headers).status_code == 409
    assert set_status(client, owner, oid, "DELIVERED").status_code == 403


def test_refund_rejection_flow(client, kit, make_account):
    c, owner = make_account("CUSTOMER"), kit["owner"]
    oid = delivered(client, kit, c)
    rid = client.post("/refunds", json={"order_id": oid, "reason": "I just didn't like it"}, headers=c.headers).json()["id"]
    assert client.post(f"/refunds/{rid}/reject", json={}, headers=owner.headers).status_code == 422  # reason required
    assert client.post(f"/refunds/{rid}/reject", json={"reason": "no"}, headers=owner.headers).status_code == 422
    r = client.post(f"/refunds/{rid}/reject", json={"reason": "Order matched the description; no fault found"}, headers=owner.headers)
    assert r.status_code == 200 and r.json()["status"] == "REJECTED" and "no fault" in r.json()["rejection_reason"]
    d = get_order(client, c, oid)
    assert d["status"] == "DELIVERED" and d["payment_status"] == "SUCCESS"  # money stays, order back to delivered
    assert d["refund"]["status"] == "REJECTED" and "request_refund" not in d["actions"]  # can't re-request
    assert "review" in d["actions"]
    assert any(h["to_status"] == "DELIVERED" and "Refund rejected" in (h["note"] or "") for h in d["history"])
    assert "REFUND_REJECTED" in types(client, c, oid)
    assert client.post("/refunds", json={"order_id": oid, "reason": "Trying again please"}, headers=c.headers).status_code == 409
    assert client.post("/reviews", json={"order_id": oid, "rating": 3}, headers=c.headers).status_code == 201


# ------------------------------------------------------------------ notifications
def test_notifications_api(client, kit, make_account):
    c, other, owner = make_account("CUSTOMER"), make_account("CUSTOMER"), kit["owner"]
    assert client.get("/notifications").status_code == 401
    assert client.get("/notifications/unread-count", headers=c.headers).json() == {"unread": 0}
    oid = place(client, c, kit["shop"])["id"]  # placed + payment success
    assert client.get("/notifications/unread-count", headers=c.headers).json()["unread"] == 2
    items = client.get("/notifications", headers=c.headers).json()
    assert items["total"] == 2 and [n["type"] for n in items["items"]] == ["PAYMENT_SUCCESS", "ORDER_PLACED"]  # newest first
    assert all(n["order_id"] == oid and not n["is_read"] for n in items["items"])

    nid = items["items"][0]["id"]
    assert client.patch(f"/notifications/{nid}/read", headers=other.headers).status_code == 404  # not theirs
    assert client.patch(f"/notifications/{nid}/read", headers=c.headers).json()["is_read"] is True
    assert client.get("/notifications/unread-count", headers=c.headers).json()["unread"] == 1
    assert len(client.get("/notifications?unread_only=true", headers=c.headers).json()["items"]) == 1
    assert client.get("/notifications", headers=other.headers).json()["total"] == 0  # isolation
    assert client.patch("/notifications/99999999/read", headers=c.headers).status_code == 404
    assert client.post("/notifications/read-all", headers=c.headers).status_code == 200
    assert client.get("/notifications/unread-count", headers=c.headers).json()["unread"] == 0
    assert client.get("/notifications?page_size=1", headers=c.headers).json()["pages"] == 2
    assert owner.id and client.get("/notifications", headers=owner.headers).status_code == 200  # every role has an inbox


def test_every_required_notification_event_is_generated(client, kit, make_account):
    """The spec's list: placed, accepted, rejected, preparing, ready, partner assigned, out for delivery,
    delivered, refund approved/rejected."""
    c, owner, partner = make_account("CUSTOMER"), kit["owner"], kit["partner"]
    c2 = make_account("CUSTOMER")
    rejected = place(client, c2, kit["shop"])["id"]
    set_status(client, owner, rejected, "REJECTED", "closing early")
    seen = set(types(client, c2, rejected))
    assert {"ORDER_PLACED", "ORDER_REJECTED"} <= seen

    oid = delivered(client, kit, c)
    client.post("/refunds", json={"order_id": oid, "reason": "Something was missing"}, headers=c.headers)
    rid = client.get("/refunds", headers=c.headers).json()["items"][0]["id"]
    client.post(f"/refunds/{rid}/approve", headers=owner.headers)
    required = {"ORDER_PLACED", "ORDER_ACCEPTED", "ORDER_PREPARING", "ORDER_READY", "DELIVERY_ASSIGNED",
                "ORDER_OUT_FOR_DELIVERY", "ORDER_DELIVERED", "REFUND_APPROVED"}
    assert required <= set(types(client, c, oid))
    c3 = make_account("CUSTOMER")
    o3 = delivered(client, kit, c3)
    client.post("/refunds", json={"order_id": o3, "reason": "Not what I ordered"}, headers=c3.headers)
    r3 = client.get("/refunds", headers=c3.headers).json()["items"][0]["id"]
    client.post(f"/refunds/{r3}/reject", json={"reason": "Matches the order"}, headers=owner.headers)
    assert "REFUND_REJECTED" in types(client, c3, o3)
    assert "DELIVERY_ASSIGNED" in set(types(client, partner, oid))  # partner is notified when assigned

    # a partner assigned BEFORE the food is ready is told when it is ready for pickup
    c4 = make_account("CUSTOMER")
    o4 = place(client, c4, kit["shop"])["id"]
    set_status(client, owner, o4, "ACCEPTED")
    client.post(f"/orders/{o4}/assign", json={"delivery_partner_id": partner.id}, headers=owner.headers)
    set_status(client, owner, o4, "PREPARING"); set_status(client, owner, o4, "READY_FOR_PICKUP")
    assert {"DELIVERY_ASSIGNED", "ORDER_READY"} <= set(types(client, partner, o4))
    c5 = make_account("CUSTOMER")  # and when the customer cancels, the assigned partner hears about it
    o5 = place(client, c5, kit["shop"])["id"]
    set_status(client, owner, o5, "ACCEPTED")
    client.post(f"/orders/{o5}/assign", json={"delivery_partner_id": partner.id}, headers=owner.headers)
    client.post(f"/orders/{o5}/cancel", json={}, headers=c5.headers)
    assert "ORDER_CANCELLED" in types(client, partner, o5) and "ORDER_CANCELLED" in types(client, owner, o5)
