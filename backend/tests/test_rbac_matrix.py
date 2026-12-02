"""Every endpoint x every role. Anonymous -> 401 unless public; a role that isn't allowed -> 403;
an allowed role must get past authentication/authorization (any other status is fine).
The last test fails if a route is added without being listed here, so new endpoints can't ship unprotected."""
import re

import pytest

from main import app

ROLES = ("anon", "CUSTOMER", "OWNER", "PARTNER", "ADMIN")
ANY = set(ROLES[1:])
OWNERS = {"OWNER", "ADMIN"}
PUBLIC = "public"
CUST = {"CUSTOMER"}
PART = {"PARTNER"}
CUST_OWN = {"CUSTOMER", "OWNER", "ADMIN"}

# (method, path template, access)
MATRIX = [
    ("GET", "/health", PUBLIC),
    ("POST", "/auth/register", PUBLIC), ("POST", "/auth/login", PUBLIC), ("GET", "/auth/me", ANY), ("POST", "/auth/logout", ANY),
    ("GET", "/users/me", ANY), ("PATCH", "/users/me", ANY), ("POST", "/users/me/avatar", ANY), ("DELETE", "/users/me/avatar", ANY),
    ("POST", "/users/me/password", ANY), ("GET", "/users", {"ADMIN"}),
    ("GET", "/restaurants", PUBLIC), ("GET", "/restaurants/cuisines", PUBLIC), ("GET", "/restaurants/mine", OWNERS), ("GET", "/restaurants/{id}", PUBLIC),
    ("POST", "/restaurants", OWNERS), ("PATCH", "/restaurants/{id}", OWNERS), ("POST", "/restaurants/{id}/image", OWNERS), ("DELETE", "/restaurants/{id}", OWNERS),
    ("GET", "/categories", PUBLIC), ("POST", "/categories", OWNERS), ("PATCH", "/categories/{id}", OWNERS), ("DELETE", "/categories/{id}", OWNERS),
    ("GET", "/menu", PUBLIC), ("GET", "/menu/{id}", PUBLIC), ("POST", "/menu", OWNERS), ("PATCH", "/menu/{id}", OWNERS),
    ("PATCH", "/menu/{id}/availability", OWNERS), ("POST", "/menu/{id}/image", OWNERS), ("DELETE", "/menu/{id}", OWNERS),
    ("GET", "/cart", CUST), ("POST", "/cart/items", CUST), ("PATCH", "/cart/items/{id}", CUST), ("DELETE", "/cart/items/{id}", CUST), ("DELETE", "/cart", CUST),
    ("GET", "/addresses", CUST), ("POST", "/addresses", CUST), ("PATCH", "/addresses/{id}", CUST), ("DELETE", "/addresses/{id}", CUST),
    ("POST", "/orders", CUST), ("GET", "/orders", CUST_OWN), ("GET", "/orders/stats", CUST_OWN), ("GET", "/orders/{id}", ANY),
    ("POST", "/orders/{id}/cancel", CUST), ("PATCH", "/orders/{id}/status", OWNERS), ("POST", "/orders/{id}/assign", OWNERS),
    ("POST", "/payments/orders/{id}/pay", CUST), ("GET", "/payments/orders/{id}", CUST),
    ("GET", "/deliveries/partners", OWNERS), ("GET", "/deliveries/stats", PART), ("GET", "/deliveries", PART), ("GET", "/deliveries/{id}", PART),
    ("POST", "/deliveries/{id}/accept", PART), ("POST", "/deliveries/{id}/decline", PART), ("PATCH", "/deliveries/{id}/status", PART),
    ("POST", "/reviews", CUST), ("GET", "/reviews/mine", CUST), ("GET", "/reviews/owner", OWNERS), ("GET", "/reviews/summary", PUBLIC),
    ("GET", "/reviews/owner/summary", OWNERS), ("GET", "/reviews", PUBLIC),
    ("POST", "/refunds", CUST), ("GET", "/refunds", CUST_OWN), ("GET", "/refunds/{id}", CUST_OWN),
    ("POST", "/refunds/{id}/approve", OWNERS), ("POST", "/refunds/{id}/reject", OWNERS),
    ("GET", "/notifications", ANY), ("GET", "/notifications/unread-count", ANY), ("POST", "/notifications/read-all", ANY), ("PATCH", "/notifications/{id}/read", ANY),
    ("GET", "/insights/me", CUST),
]


def concrete(path: str) -> str:
    p = re.sub(r"\{[^}]+\}", "999999", path)
    return p + "?restaurant_id=1" if path in ("/categories", "/reviews", "/reviews/summary") else p


@pytest.fixture(scope="module")
def tokens(make_account, make_admin):
    return {"anon": {}, "CUSTOMER": make_account("CUSTOMER").headers, "OWNER": make_account("RESTAURANT_OWNER").headers,
            "PARTNER": make_account("DELIVERY_PARTNER").headers, "ADMIN": make_admin().headers}


@pytest.mark.parametrize("method,path,access", MATRIX, ids=[f"{m} {p}" for m, p, _ in MATRIX])
def test_endpoint_access_by_role(client, tokens, method, path, access):
    for role in ROLES:
        # an empty JSON body is invalid for POSTs (-> 422 for allowed roles, so nothing is created) and harmless for the rest
        kwargs = {"json": {}} if method in ("POST", "PATCH") and path not in ("/users/me/avatar",) and "/image" not in path else {}
        r = client.request(method, concrete(path), headers=tokens[role], **kwargs)
        if access == PUBLIC:
            assert r.status_code not in (401, 403), f"{role} {method} {path} -> {r.status_code}"
        elif role == "anon":
            assert r.status_code == 401, f"anon {method} {path} -> {r.status_code}"
        elif role in access:
            assert r.status_code not in (401, 403), f"{role} should be allowed on {method} {path}, got {r.status_code} {r.text[:120]}"
        else:
            assert r.status_code == 403, f"{role} must be forbidden on {method} {path}, got {r.status_code}"


def test_every_route_is_covered_by_the_matrix():
    norm = lambda p: re.sub(r"\{[^}]+\}", "{id}", p)  # parameter names differ (order_id, item_id ...); only the shape matters
    documented = {(m.upper(), norm(p)) for p, ops in app.openapi()["paths"].items() for m in ops}
    covered = {(m, p) for m, p, _ in MATRIX}
    assert documented - covered == set(), f"routes missing from the RBAC matrix: {sorted(documented - covered)}"
    assert covered - documented == set(), f"matrix lists routes that no longer exist: {sorted(covered - documented)}"


def test_root_is_public_and_hidden_from_the_schema(client):
    assert client.get("/").status_code == 200 and "/" not in app.openapi()["paths"]
