from datetime import datetime, timedelta, timezone

from jose import jwt
from sqlalchemy import select, text

from config import settings
from database import SessionLocal, check_connection
from models import User
from tests.conftest import PASSWORD


def test_database_connectivity(client):
    assert check_connection() is True
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["database"] == "connected"
    assert set(r.json()["services"]) == {"storage", "gemini_configured", "reminders_running"}  # configuration flags only, never keys
    with SessionLocal() as db:
        assert db.scalar(text("SELECT 1")) == 1


def test_register_returns_token_and_no_password(client):
    r = client.post("/auth/register", json={"email": "New.User@Campus.edu", "password": PASSWORD,
                                            "full_name": "New User", "phone": "+91 98765 43210"})
    assert r.status_code == 201
    body = r.json()
    assert body["token_type"] == "bearer" and body["access_token"]
    assert body["user"]["email"] == "new.user@campus.edu"  # normalized
    assert body["user"]["role"] == "CUSTOMER"
    assert "password" not in body["user"] and "hashed_password" not in body["user"]


def test_password_is_bcrypt_hashed_in_db(client):
    client.post("/auth/register", json={"email": "hash@campus.edu", "password": PASSWORD, "full_name": "Hash Me"})
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "hash@campus.edu"))
        assert u.hashed_password.startswith("$2b$") and PASSWORD not in u.hashed_password


def test_register_duplicate_email_conflict(client):
    p = {"email": "dup@campus.edu", "password": PASSWORD, "full_name": "Dup User"}
    assert client.post("/auth/register", json=p).status_code == 201
    r = client.post("/auth/register", json={**p, "email": "DUP@campus.edu"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"


def test_register_validation(client):
    base = {"email": "v@campus.edu", "password": PASSWORD, "full_name": "Valid Name"}
    assert client.post("/auth/register", json={**base, "password": "short1"}).status_code == 422
    assert client.post("/auth/register", json={**base, "password": "nodigitsHere"}).status_code == 422
    assert client.post("/auth/register", json={**base, "password": "a1" * 40}).status_code == 422  # >72 bytes
    assert client.post("/auth/register", json={**base, "email": "not-an-email"}).status_code == 422
    assert client.post("/auth/register", json={**base, "full_name": "x"}).status_code == 422
    assert client.post("/auth/register", json={**base, "phone": "abc"}).status_code == 422
    r = client.post("/auth/register", json={**base, "role": "ADMIN"})  # privilege escalation attempt
    assert r.status_code == 422
    assert client.post("/auth/register", json={**base, "role": "SUPERUSER"}).status_code == 422


def test_login_success_and_failures(client, customer):
    ok = client.post("/auth/login", json={"email": customer.user["email"], "password": PASSWORD})
    assert ok.status_code == 200 and ok.json()["user"]["id"] == customer.id
    bad = client.post("/auth/login", json={"email": customer.user["email"], "password": "Wrong-pass1"})
    unknown = client.post("/auth/login", json={"email": "nobody@campus.edu", "password": PASSWORD})
    assert bad.status_code == unknown.status_code == 401
    assert bad.json()["error"]["message"] == unknown.json()["error"]["message"]  # no user enumeration


def test_jwt_protected_route(client, customer):
    assert client.get("/auth/me").status_code == 401
    r = client.get("/auth/me", headers=customer.headers)
    assert r.status_code == 200 and r.json()["email"] == customer.user["email"]


def _token(sub, **over):
    now = datetime.now(timezone.utc)
    claims = {"sub": str(sub), "type": "access", "iat": now, "exp": now + timedelta(minutes=5), **over}
    return jwt.encode(claims, settings.JWT_SECRET_KEY.get_secret_value(), algorithm="HS256")


def test_jwt_rejects_bad_tokens(client, customer):
    def status(tok):
        return client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code

    assert status(_token(customer.id)) == 200  # control: helper produces valid tokens
    assert status(_token(customer.id, exp=datetime.now(timezone.utc) - timedelta(seconds=5))) == 401  # expired
    assert status(jwt.encode({"sub": str(customer.id), "type": "access",
                              "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
                             "some-other-secret-" + "y" * 40, algorithm="HS256")) == 401  # wrong key
    tampered = customer.token[:-4] + ("AAAA" if not customer.token.endswith("AAAA") else "BBBB")
    assert status(tampered) == 401
    assert status("garbage.token.value") == 401
    assert status(_token(customer.id, type="refresh")) == 401  # wrong token type
    assert status(_token(999999)) == 401  # user doesn't exist
    # alg=none forgery
    import base64, json
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    forged = f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64({'sub': str(customer.id), 'type': 'access', 'exp': 9999999999})}."
    assert status(forged) == 401
    # wrong scheme / missing header
    assert client.get("/auth/me", headers={"Authorization": f"Basic {customer.token}"}).status_code == 401


def test_role_claim_in_token_is_not_trusted(client, customer):
    """A customer forging role=ADMIN in a validly-signed token still gets customer rights."""
    forged = _token(customer.id, role="ADMIN")
    r = client.get("/users", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 403


def test_deactivated_user_token_stops_working(client, make_account):
    acc = make_account("CUSTOMER")
    assert client.get("/auth/me", headers=acc.headers).status_code == 200
    with SessionLocal() as db:
        db.get(User, acc.id).is_active = False
        db.commit()
    assert client.get("/auth/me", headers=acc.headers).status_code == 401
    r = client.post("/auth/login", json={"email": acc.user["email"], "password": PASSWORD})
    assert r.status_code == 401


def test_logout_endpoint(client, customer):
    assert client.post("/auth/logout", headers=customer.headers).status_code == 204
    assert client.post("/auth/logout").status_code == 401


def test_error_shape_for_unknown_route_and_method(client):
    r = client.get("/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = client.delete("/auth/login")
    assert r.status_code == 405 and r.json()["error"]["code"] == "method_not_allowed"
