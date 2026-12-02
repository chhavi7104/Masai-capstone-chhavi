import io
import logging

import httpx
import pytest
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select

from config import settings
from database import SessionLocal
from models import MenuItem, Restaurant, User
from services import storage_service
from tests.conftest import FAKE_SUPABASE, RESTAURANT, SUPABASE_TEST_KEY
from tests.helpers import make_shop
from tests.test_users import png_bytes

PUBLIC = "/storage/v1/object/public/test-bucket/"


def upload_avatar(client, acc, data=None, name="me.png", ctype="image/png"):
    return client.post("/users/me/avatar", files={"file": (name, data or png_bytes(), ctype)}, headers=acc.headers)


def posts(fake):
    return [r for r in fake.requests if r["method"] == "POST" and "/storage/v1/object/" in r["path"]]


def db_avatar(user_id):
    with SessionLocal() as db:
        return db.get(User, user_id).profile_picture_url


def test_profile_image_is_stored_in_supabase_and_url_in_postgres(client, supabase_storage, make_account):
    acc = make_account("CUSTOMER")
    r = upload_avatar(client, acc)
    assert r.status_code == 200
    url = r.json()["profile_picture_url"]
    assert url.startswith(supabase_storage.url + PUBLIC + "avatars/") and url.endswith(".png")
    assert db_avatar(acc.id) == url  # persisted in PostgreSQL
    (bucket, path), (data, ctype) = next(iter(supabase_storage.objects.items()))
    assert (bucket, ctype) == ("test-bucket", "image/png") and path.startswith("avatars/")
    assert max(Image.open(io.BytesIO(data)).size) <= 512  # validated + resized before upload
    pub = httpx.get(url)  # the stored URL is directly viewable
    assert pub.status_code == 200 and pub.headers["content-type"] == "image/png"
    req = posts(supabase_storage)[0]
    assert req["headers"]["apikey"] == SUPABASE_TEST_KEY and "authorization" not in req["headers"]  # sb_secret_ keys aren't bearer tokens
    assert req["headers"]["content-type"] == "image/png" and req["headers"]["x-upsert"] == "false"
    assert acc.token not in str(req["headers"])  # the user's JWT is never forwarded to Supabase
    assert client.get("/users/me", headers=acc.headers).json()["profile_picture_url"] == url


def test_legacy_jwt_style_keys_are_also_sent_as_bearer(client, supabase_storage, monkeypatch, make_account):
    legacy = "eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.legacy_signature_value"
    monkeypatch.setattr(settings, "SUPABASE_KEY", SecretStr(legacy))
    supabase_storage.key = legacy
    try:
        assert upload_avatar(client, make_account("CUSTOMER")).status_code == 200
        h = posts(supabase_storage)[0]["headers"]
        assert h["apikey"] == legacy and h["authorization"] == f"Bearer {legacy}"
    finally:
        supabase_storage.key = SUPABASE_TEST_KEY


def test_replacing_and_removing_an_image_cleans_up_storage(client, supabase_storage, make_account):
    acc = make_account("RESTAURANT_OWNER")  # restaurant owners have profile pictures too
    u1 = upload_avatar(client, acc).json()["profile_picture_url"]
    u2 = upload_avatar(client, acc, png_bytes(color=(0, 0, 255))).json()["profile_picture_url"]
    assert u1 != u2 and len(supabase_storage.objects) == 1 and httpx.get(u1).status_code == 404 and httpx.get(u2).status_code == 200
    assert client.delete("/users/me/avatar", headers=acc.headers).json()["profile_picture_url"] is None
    assert supabase_storage.objects == {} and db_avatar(acc.id) is None


def test_food_and_restaurant_images_and_cascade_cleanup(client, supabase_storage, make_account):
    owner = make_account("RESTAURANT_OWNER")
    shop = make_shop(client, owner, "Bucket Bistro")
    item = shop["items"]["Burger"]
    r1 = client.post(f"/menu/{item}/image", files={"file": ("f.png", png_bytes(), "image/png")}, headers=owner.headers)
    r2 = client.post(f"/restaurants/{shop['id']}/image", files={"file": ("c.jpg", png_bytes(), "image/png")}, headers=owner.headers)
    assert r1.status_code == r2.status_code == 200
    assert r1.json()["image_url"].startswith(supabase_storage.url + PUBLIC + "food/")
    assert r2.json()["image_url"].startswith(supabase_storage.url + PUBLIC + "restaurants/")
    with SessionLocal() as db:
        assert db.get(MenuItem, item).image_url == r1.json()["image_url"] and db.get(Restaurant, shop["id"]).image_url == r2.json()["image_url"]
    assert len(supabase_storage.objects) == 2
    assert client.delete(f"/restaurants/{shop['id']}", headers=owner.headers).status_code == 204  # deleting the restaurant removes its images
    assert supabase_storage.objects == {}


def test_upload_permissions_and_validation_are_enforced_before_storage(client, supabase_storage, make_account):
    owner, other, cust = make_account("RESTAURANT_OWNER"), make_account("RESTAURANT_OWNER"), make_account("CUSTOMER")
    shop = make_shop(client, owner, "Guarded Grill")
    item = shop["items"]["Burger"]
    png = ("a.png", png_bytes(), "image/png")
    assert client.post(f"/menu/{item}/image", files={"file": png}).status_code == 401
    assert client.post(f"/menu/{item}/image", files={"file": png}, headers=other.headers).status_code == 403   # someone else's dish
    assert client.post(f"/menu/{item}/image", files={"file": png}, headers=cust.headers).status_code == 403    # wrong role
    assert client.post(f"/restaurants/{shop['id']}/image", files={"file": png}, headers=other.headers).status_code == 403
    assert client.post("/users/me/avatar", files={"file": png}).status_code == 401
    mine = {"headers": owner.headers}
    assert client.post(f"/menu/{item}/image", files={"file": ("x.png", b"<?php echo 1;?>", "image/png")}, **mine).status_code == 415
    gif = io.BytesIO(); Image.new("RGB", (8, 8)).save(gif, "GIF")
    assert client.post(f"/menu/{item}/image", files={"file": ("x.gif", gif.getvalue(), "image/gif")}, **mine).status_code == 415
    assert client.post(f"/menu/{item}/image", files={"file": ("big.png", b"0" * (5 * 1024 * 1024 + 10), "image/png")}, **mine).status_code == 413
    assert client.post(f"/menu/{item}/image", files={"file": ("e.png", b"", "image/png")}, **mine).status_code == 400
    assert client.post(f"/menu/{item}/image", **mine).status_code == 422
    assert posts(supabase_storage) == [] and supabase_storage.objects == {}  # nothing invalid ever reached Supabase


def test_supabase_failures_return_502_and_keep_the_old_image(client, supabase_storage, make_account, caplog):
    caplog.set_level(logging.DEBUG)
    acc = make_account("CUSTOMER")
    old = upload_avatar(client, acc).json()["profile_picture_url"]
    for injected in ([500], [503], [403]):
        supabase_storage.fail_next[:] = injected
        r = upload_avatar(client, acc, png_bytes(color=(9, 9, 9)))
        assert r.status_code == 502 and r.json()["error"]["code"] == "storage_unavailable"
        assert db_avatar(acc.id) == old and httpx.get(old).status_code == 200  # DB and storage untouched
    # wrong service key -> clean 502 and the key never appears in the response or the logs
    supabase_storage.key = "different-key"
    r = upload_avatar(client, acc)
    supabase_storage.key = SUPABASE_TEST_KEY
    assert r.status_code == 502 and SUPABASE_TEST_KEY not in r.text
    assert all(SUPABASE_TEST_KEY not in rec.getMessage() for rec in caplog.records)


def test_a_transient_network_failure_is_retried_once(client, supabase_storage, make_account):
    acc = make_account("CUSTOMER")
    supabase_storage.fail_next[:] = ["hang"]  # first attempt times out (1.5 s), the retry succeeds
    assert upload_avatar(client, acc).status_code == 200 and len(supabase_storage.objects) == 1
    supabase_storage.fail_next[:] = ["hang", "hang"]  # both attempts time out
    r = upload_avatar(client, acc, png_bytes(color=(1, 2, 3)))
    assert r.status_code == 502 and len(supabase_storage.objects) == 1


def test_bucket_bootstrap_is_idempotent_and_tolerates_outages(supabase_storage, monkeypatch):
    storage_service.ensure_bucket()
    created = [r for r in supabase_storage.requests if r["path"] == "/storage/v1/bucket"]
    assert len(created) == 1 and supabase_storage.bucket_exists
    storage_service.ensure_bucket()  # 409 "already exists" is fine
    monkeypatch.setattr(settings, "SUPABASE_URL", "http://127.0.0.1:9")  # nothing listens here
    storage_service.ensure_bucket()  # must not raise: the app can still start


def test_foreign_and_legacy_urls_are_handled_safely(supabase_storage, make_account):
    storage_service.delete_image("https://evil.example/storage/v1/object/public/test-bucket/avatars/x.png")
    storage_service.delete_image(supabase_storage.url + "/storage/v1/object/public/other-bucket/avatars/x.png")
    storage_service.delete_image(None)
    assert [r for r in supabase_storage.requests if r["method"] == "DELETE"] == []  # only OUR bucket's URLs trigger a delete
    # a pre-migration local file is still deleted from disk when the backend is supabase
    (settings.upload_path / "avatars").mkdir(parents=True, exist_ok=True)
    f = settings.upload_path / "avatars" / "legacy.png"
    f.write_bytes(b"x")
    storage_service.delete_image("/uploads/avatars/legacy.png")
    assert not f.exists()
    storage_service.delete_image("/uploads/../../etc/passwd")  # path traversal attempts do nothing
