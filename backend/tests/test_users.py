import io

from PIL import Image

from tests.conftest import PASSWORD


def png_bytes(size=(1200, 800), color=(200, 40, 40)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def test_profile_view_and_update(client, make_account):
    acc = make_account("CUSTOMER")
    assert client.get("/users/me", headers=acc.headers).json()["id"] == acc.id
    r = client.patch("/users/me", json={"full_name": "  Riya Sharma ", "phone": "9876543210"}, headers=acc.headers)
    assert r.status_code == 200 and r.json()["full_name"] == "Riya Sharma" and r.json()["phone"] == "9876543210"
    # role/email cannot be changed through profile update (mass-assignment)
    r = client.patch("/users/me", json={"role": "ADMIN", "email": "x@y.com", "is_active": False}, headers=acc.headers)
    assert r.status_code == 200 and r.json()["role"] == "CUSTOMER" and r.json()["email"] == acc.user["email"]
    assert client.patch("/users/me", json={"phone": "bad"}, headers=acc.headers).status_code == 422
    assert client.patch("/users/me", json={"full_name": "A"}, headers=acc.headers).status_code == 422
    assert client.patch("/users/me", json={"phone": None}, headers=acc.headers).json()["phone"] is None
    assert client.patch("/users/me", json={}).status_code == 401


def test_change_password(client, make_account):
    acc = make_account("CUSTOMER")
    h = acc.headers
    assert client.post("/users/me/password", json={"current_password": "nope", "new_password": "Newpass123"}, headers=h).status_code == 400
    assert client.post("/users/me/password", json={"current_password": PASSWORD, "new_password": "weak"}, headers=h).status_code == 422
    assert client.post("/users/me/password", json={"current_password": PASSWORD, "new_password": PASSWORD}, headers=h).status_code == 400
    assert client.post("/users/me/password", json={"current_password": PASSWORD, "new_password": "Newpass123"}, headers=h).status_code == 200
    assert client.post("/auth/login", json={"email": acc.user["email"], "password": PASSWORD}).status_code == 401
    assert client.post("/auth/login", json={"email": acc.user["email"], "password": "Newpass123"}).status_code == 200


def test_avatar_upload_serve_replace_delete(client, make_account):
    acc = make_account("CUSTOMER")
    r = client.post("/users/me/avatar", files={"file": ("me.png", png_bytes(), "image/png")}, headers=acc.headers)
    assert r.status_code == 200
    url = r.json()["profile_picture_url"]
    assert url.startswith("/uploads/avatars/") and url.endswith(".png")
    served = client.get(url)
    assert served.status_code == 200 and served.headers["content-type"] == "image/png"
    assert max(Image.open(io.BytesIO(served.content)).size) <= 512  # resized

    r2 = client.post("/users/me/avatar", files={"file": ("me.jpg", png_bytes(), "image/png")}, headers=acc.headers)
    assert r2.status_code == 200 and r2.json()["profile_picture_url"] != url
    assert client.get(url).status_code == 404  # old file cleaned up

    r3 = client.delete("/users/me/avatar", headers=acc.headers)
    assert r3.json()["profile_picture_url"] is None


def test_upload_rejects_non_images_and_large_files(client, make_account):
    acc = make_account("CUSTOMER")
    h = acc.headers
    r = client.post("/users/me/avatar", files={"file": ("x.png", b"<?php echo 1;?>", "image/png")}, headers=h)
    assert r.status_code == 415
    gif = io.BytesIO(); Image.new("RGB", (10, 10)).save(gif, "GIF")
    r = client.post("/users/me/avatar", files={"file": ("x.gif", gif.getvalue(), "image/gif")}, headers=h)
    assert r.status_code == 415  # valid image, disallowed format
    r = client.post("/users/me/avatar", files={"file": ("big.png", b"0" * (5 * 1024 * 1024 + 500), "image/png")}, headers=h)
    assert r.status_code == 413
    r = client.post("/users/me/avatar", files={"file": ("big.png", b"0" * (8 * 1024 * 1024), "image/png")}, headers=h)
    assert r.status_code == 413  # rejected by body-size middleware
    assert client.post("/users/me/avatar", files={"file": ("e.png", b"", "image/png")}, headers=h).status_code == 400
    assert client.post("/users/me/avatar", headers=h).status_code == 422  # missing file
    assert client.post("/users/me/avatar", files={"file": ("a.png", png_bytes(), "image/png")}).status_code == 401


def test_admin_user_listing_and_rbac(client, make_admin, customer, owner):
    admin = make_admin()
    r = client.get("/users?page_size=5", headers=admin.headers)
    assert r.status_code == 200 and r.json()["total"] >= 3 and len(r.json()["items"]) <= 5
    assert all("hashed_password" not in u for u in r.json()["items"])
    assert client.get("/users?role=RESTAURANT_OWNER", headers=admin.headers).json()["items"][0]["role"] == "RESTAURANT_OWNER"
    assert client.get("/users", headers=customer.headers).status_code == 403
    assert client.get("/users", headers=owner.headers).status_code == 403
    assert client.get("/users").status_code == 401
