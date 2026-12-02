"""Tests run against a real PostgreSQL database (no mocks).

    createdb campusbite_test   # or set TEST_DATABASE_URL
    pytest -v
"""
import os
import tempfile

# Must be set before the app is imported.
os.environ["DATABASE_URL"] = os.getenv(
    "TEST_DATABASE_URL", "postgresql://campusbite:campusbite_pw@localhost:5432/campusbite_test"
)
os.environ["JWT_SECRET_KEY"] = "test-secret-" + "x" * 48
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="campusbite_uploads_")
os.environ["RATE_LIMIT_REGISTER"] = "10000/minute"
os.environ["RATE_LIMIT_LOGIN"] = "10000/minute"
os.environ["RATE_LIMIT_DEFAULT"] = "100000/minute"
os.environ["RATE_LIMIT_ORDER"] = "10000/minute"
os.environ["RATE_LIMIT_PAYMENT"] = "10000/minute"

import itertools  # noqa: E402

import pytest  # noqa: E402

from tests.fakes import FakeGemini, FakeSupabase  # noqa: E402

# Local fakes for the two external services (started before the app reads its settings)
FAKE_GEMINI = FakeGemini()
SUPABASE_TEST_KEY = "sb_secret_test_key_0123456789"
FAKE_SUPABASE = FakeSupabase(SUPABASE_TEST_KEY)
os.environ["GEMINI_API_BASE_URL"] = FAKE_GEMINI.url
os.environ["SUPABASE_URL"] = FAKE_SUPABASE.url
os.environ["SUPABASE_KEY"] = SUPABASE_TEST_KEY
os.environ["GEMINI_API_KEY"] = ""          # not configured unless a test opts in (see the `gemini` fixture)
os.environ["STORAGE_BACKEND"] = "local"    # supabase only when a test opts in (see `supabase_storage`)
os.environ["REMINDERS_ENABLED"] = "false"  # reminder tests drive the service/scheduler explicitly
os.environ["RATE_LIMIT_UPLOAD"] = "10000/minute"
os.environ["RATE_LIMIT_INSIGHTS"] = "10000/minute"
os.environ["GEMINI_TIMEOUT_SECONDS"] = "1.5"
os.environ["STORAGE_TIMEOUT_SECONDS"] = "1.5"
from fastapi.testclient import TestClient  # noqa: E402

from database import Base, SessionLocal, engine  # noqa: E402
from config import settings  # noqa: E402
from pydantic import SecretStr  # noqa: E402
from main import app  # noqa: E402
from models import User, UserRole  # noqa: E402
from utils.security import hash_password  # noqa: E402

PASSWORD = "Passw0rd!x"
_counter = itertools.count(1)


@pytest.fixture(scope="session")
def client():
    Base.metadata.drop_all(bind=engine)
    with TestClient(app) as c:  # runs lifespan -> create_all
        yield c
    Base.metadata.drop_all(bind=engine)


class Account:
    def __init__(self, user, token):
        self.user, self.token = user, token
        self.id = user["id"]
        self.headers = {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def make_account(client):
    def _make(role="CUSTOMER", **extra):
        n = next(_counter)
        payload = {"email": f"user{n}@campus.edu", "password": PASSWORD,
                   "full_name": f"Test User {n}", "role": role, **extra}
        r = client.post("/auth/register", json=payload)
        assert r.status_code == 201, r.text
        body = r.json()
        return Account(body["user"], body["access_token"])
    return _make


@pytest.fixture(scope="session")
def make_admin(client):
    def _make():
        n = next(_counter)
        email = f"admin{n}@campus.edu"
        with SessionLocal() as db:
            db.add(User(email=email, hashed_password=hash_password(PASSWORD),
                        full_name="Admin", role=UserRole.ADMIN))
            db.commit()
        r = client.post("/auth/login", json={"email": email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        return Account(r.json()["user"], r.json()["access_token"])
    return _make


@pytest.fixture(scope="session")
def owner(make_account):
    return make_account("RESTAURANT_OWNER")


@pytest.fixture(scope="session")
def other_owner(make_account):
    return make_account("RESTAURANT_OWNER")


@pytest.fixture(scope="session")
def customer(make_account):
    return make_account("CUSTOMER")


RESTAURANT = {"name": "Spice Garden", "cuisine_type": "Indian", "address": "Hostel Block C, Campus Road",
              "description": "North Indian thalis and chaat", "opening_time": "09:00", "closing_time": "22:30"}


@pytest.fixture(scope="session")
def restaurant(client, owner):
    r = client.post("/restaurants", json=RESTAURANT, headers=owner.headers)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture()
def gemini(monkeypatch):
    """Turn Gemini 'on' against the local fake; the fake is reset around each test."""
    FAKE_GEMINI.reset()
    monkeypatch.setattr(settings, "GEMINI_API_KEY", SecretStr("test-gemini-key-0123456789abcdef"))
    monkeypatch.setattr(settings, "GEMINI_MODEL", "fake-model-1")
    monkeypatch.setattr(settings, "GEMINI_FALLBACK_MODEL", "")
    yield FAKE_GEMINI
    FAKE_GEMINI.reset()


@pytest.fixture()
def supabase_storage(monkeypatch):
    """Use Supabase Storage (the local fake) as the image backend for one test."""
    FAKE_SUPABASE.reset()
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_BUCKET", "test-bucket")
    yield FAKE_SUPABASE
    FAKE_SUPABASE.reset()
