"""Profile page tests: info update, avatar upload/remove, password change."""

from sqlalchemy import select

from app.database import SessionLocal
from app.models import User

REGISTER_A = {
    "full_name": "Ada Okafor",
    "email": "ada@example.com",
    "business_name": "Ada Stores",
    "password": "correct-horse-1",
    "password_confirm": "correct-horse-1",
}


def _register_and_login(client):
    client.post("/register", data=REGISTER_A)
    client.post("/login", data={"email": REGISTER_A["email"], "password": REGISTER_A["password"]})


def test_profile_requires_authentication(client):
    resp = client.get("/profile", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


def test_update_profile_info_and_password(client):
    _register_and_login(client)

    page = client.get("/profile")
    assert page.status_code == 200
    assert b"Ada Okafor" in page.content
    assert b">Active</span>" not in page.content

    resp = client.post(
        "/profile",
        data={"full_name": "Ada Nwosu", "email": "ada.nwosu@example.com"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert b"Ada Nwosu" in client.get("/profile").content

    # Wrong current password is rejected.
    bad_pw = client.post(
        "/profile/password",
        data={
            "current_password": "wrong-password",
            "new_password": "new-secure-password",
            "password_confirm": "new-secure-password",
        },
        follow_redirects=False,
    )
    assert bad_pw.status_code == 303
    assert b"incorrect" in client.get("/profile").content

    # Valid password change succeeds and works on re-login.
    good_pw = client.post(
        "/profile/password",
        data={
            "current_password": "correct-horse-1",
            "new_password": "new-secure-password",
            "password_confirm": "new-secure-password",
        },
        follow_redirects=False,
    )
    assert good_pw.status_code == 303
    assert b"Password updated" in client.get("/profile").content

    client.post("/logout")
    relogin = client.post(
        "/login",
        data={"email": "ada.nwosu@example.com", "password": "new-secure-password"},
        follow_redirects=False,
    )
    assert relogin.status_code == 303
    assert relogin.headers["location"] == "/dashboard"


def test_upload_and_remove_avatar(client):
    _register_and_login(client)

    # 1x1 transparent PNG bytes
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\rIDATx\x9cc`\x00\x00\x00"
        b"\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    resp = client.post(
        "/profile/avatar",
        files={"avatar": ("avatar.png", png_bytes, "image/png")},
        follow_redirects=False,
    )
    assert resp.status_code == 303

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "ada@example.com"))
        avatar_url = user.avatar_url
        assert avatar_url and avatar_url.startswith("/static/uploads/avatars/")
    finally:
        db.close()

    assert avatar_url.encode() in client.get("/profile").content

    removed = client.post("/profile/avatar/remove", follow_redirects=False)
    assert removed.status_code == 303

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "ada@example.com"))
        assert user.avatar_url is None
    finally:
        db.close()


def test_update_store_settings_and_preferences(client):
    _register_and_login(client)

    store_resp = client.post(
        "/profile/store",
        data={"business_name": "Ada Mart", "currency": "USD"},
        follow_redirects=False,
    )
    assert store_resp.status_code == 303
    page = client.get("/profile").text
    assert "Ada Mart" in page
    assert "USD" in page

    pref_resp = client.post(
        "/profile/preferences",
        data={"default_days": "90"},
        follow_redirects=False,
    )
    assert pref_resp.status_code == 303
    assert "Preferences saved." in client.get("/profile").text
