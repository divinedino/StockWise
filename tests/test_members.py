"""Membership tests: staff access, owner-only management, tenant scoping."""

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Business, Membership, Product, User

REGISTER_OWNER = {
    "full_name": "Ada Okafor",
    "email": "ada@example.com",
    "business_name": "Ada Stores",
    "password": "correct-horse-1",
    "password_confirm": "correct-horse-1",
}

REGISTER_STAFF = {
    "full_name": "Tunde Bello",
    "email": "tunde@example.com",
    "business_name": "Tunde Holdings",
    "password": "correct-horse-1",
    "password_confirm": "correct-horse-1",
}

REGISTER_OTHER_OWNER = {
    "full_name": "Bola Ade",
    "email": "bola@example.com",
    "business_name": "Bola Mart",
    "password": "correct-horse-1",
    "password_confirm": "correct-horse-1",
}


def _db():
    return SessionLocal()


def _business_id(business_name):
    db = _db()
    try:
        return db.scalar(select(Business.id).where(Business.name == business_name))
    finally:
        db.close()


def _membership_id(business_name, email):
    db = _db()
    try:
        user = db.scalar(select(User).where(User.email == email))
        business = db.scalar(select(Business).where(Business.name == business_name))
        return db.scalar(
            select(Membership.id).where(
                Membership.user_id == user.id, Membership.business_id == business.id
            )
        )
    finally:
        db.close()


def _register(client, payload):
    client.post("/register", data=payload)


def _login(client, payload):
    client.post("/login", data={"email": payload["email"], "password": payload["password"]})


def _logout(client):
    client.post("/logout")


def test_members_page_requires_authentication(client):
    response = client.get("/members", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_owner_adds_staff_who_then_shares_the_business(client):
    _register(client, REGISTER_OWNER)
    _register(client, REGISTER_STAFF)

    _login(client, REGISTER_OWNER)
    response = client.post(
        "/members/add", data={"email": REGISTER_STAFF["email"], "role": "staff"},
        follow_redirects=False,
    )
    assert response.status_code == 303

    page = client.get("/members").content
    assert b"tunde@example.com" in page and b"Staff" in page

    # Staff signs in and lands in the owner's business, not their own signup one.
    _logout(client)
    _login(client, REGISTER_STAFF)
    dashboard = client.get("/dashboard").content
    assert b"Ada Stores" in dashboard
    assert b"Tunde Holdings" not in dashboard

    # Staff can do daily inventory work inside the shared business.
    response = client.post(
        "/products",
        data={
            "name": "Cola 35cl", "sku": "CL-1", "description": "", "category_id": "",
            "unit_price": "100.00", "quantity_in_stock": "5", "low_stock_threshold": "2",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303

    db = _db()
    business_id = _business_id("Ada Stores")
    product = db.scalar(
        select(Product).where(Product.business_id == business_id, Product.name == "Cola 35cl")
    )
    db.close()
    assert product is not None

    # Staff sees the member list, but without owner-only controls.
    members_page = client.get("/members").content
    assert b"tunde@example.com" in members_page
    assert b"/members/add" not in members_page


def test_staff_cannot_manage_members(client):
    _register(client, REGISTER_OWNER)
    _register(client, REGISTER_STAFF)
    _register(client, REGISTER_OTHER_OWNER)

    _login(client, REGISTER_OWNER)
    client.post("/members/add", data={"email": REGISTER_STAFF["email"], "role": "staff"})

    _logout(client)
    _login(client, REGISTER_STAFF)

    blocked_add = client.post(
        "/members/add",
        data={"email": REGISTER_OTHER_OWNER["email"], "role": "staff"},
        follow_redirects=False,
    )
    assert blocked_add.status_code == 303
    # The followed redirect page carries the refusal message.
    refusal = client.post("/members/add", data={"email": REGISTER_OTHER_OWNER["email"], "role": "staff"})
    assert b"Only owners" in refusal.content

    owner_membership_id = _membership_id("Ada Stores", REGISTER_OWNER["email"])
    blocked_remove = client.post(
        f"/members/{owner_membership_id}/remove", follow_redirects=False
    )
    assert blocked_remove.status_code == 303

    # Neither blocked action changed Ada Stores' roster.
    assert _membership_id("Ada Stores", REGISTER_OTHER_OWNER["email"]) is None
    db = _db()
    business_id = _business_id("Ada Stores")
    roles = sorted(
        db.scalars(
            select(Membership.role).where(Membership.business_id == business_id)
        ).all()
    )
    db.close()
    assert roles == ["owner", "staff"]


def test_add_member_validates_input(client):
    _register(client, REGISTER_OWNER)
    _register(client, REGISTER_STAFF)

    _login(client, REGISTER_OWNER)

    # Each POST follows its redirect, so its response page carries the flash.
    unknown = client.post("/members/add", data={"email": "ghost@example.com", "role": "staff"})
    assert b"sign up first" in unknown.content

    duplicate_first = client.post("/members/add", data={"email": REGISTER_STAFF["email"], "role": "staff"})
    assert duplicate_first.status_code == 200  # landed back on the members page
    duplicate = client.post("/members/add", data={"email": REGISTER_STAFF["email"], "role": "staff"})
    assert b"already a member" in duplicate.content

    bad_role = client.post("/members/add", data={"email": REGISTER_STAFF["email"], "role": "admin"})
    assert b"staff or owner" in bad_role.content


def test_last_owner_cannot_be_removed(client):
    _register(client, REGISTER_OWNER)
    _register(client, REGISTER_STAFF)
    _login(client, REGISTER_OWNER)
    client.post("/members/add", data={"email": REGISTER_STAFF["email"], "role": "staff"})

    owner_membership_id = _membership_id("Ada Stores", REGISTER_OWNER["email"])
    blocked = client.post(f"/members/{owner_membership_id}/remove", follow_redirects=False)
    assert blocked.status_code == 303
    blocked_followed = client.post(f"/members/{owner_membership_id}/remove")
    assert b"at least one owner" in blocked_followed.content

    # A second owner may be removed; a staff member may be removed.
    _register(client, REGISTER_OTHER_OWNER)
    client.post("/members/add", data={"email": REGISTER_OTHER_OWNER["email"], "role": "owner"})
    second_owner_id = _membership_id("Ada Stores", REGISTER_OTHER_OWNER["email"])
    removed_owner = client.post(f"/members/{second_owner_id}/remove", follow_redirects=False)
    assert removed_owner.status_code == 303

    staff_membership_id = _membership_id("Ada Stores", REGISTER_STAFF["email"])
    removed_staff = client.post(f"/members/{staff_membership_id}/remove", follow_redirects=False)
    assert removed_staff.status_code == 303

    db = _db()
    business_id = _business_id("Ada Stores")
    remaining = db.scalars(
        select(Membership.role).where(Membership.business_id == business_id)
    ).all()
    db.close()
    assert remaining == ["owner"]


def test_removed_member_without_any_business_cannot_log_in(client):
    _register(client, REGISTER_OWNER)
    _register(client, REGISTER_STAFF)
    _login(client, REGISTER_OWNER)
    client.post("/members/add", data={"email": REGISTER_STAFF["email"], "role": "staff"})

    # Strip the staff member's own signup business, leaving their account
    # attached only to Ada Stores as staff.
    own_business_id = _business_id("Tunde Holdings")
    db = _db()
    db.query(Membership).filter(Membership.business_id == own_business_id).delete()
    db.commit()
    db.close()

    _logout(client)
    _login(client, REGISTER_STAFF)
    # Still a member of Ada Stores, so the shared dashboard renders.
    assert client.get("/dashboard", follow_redirects=False).status_code == 200

    # Removing their Ada Stores membership too leaves the account stranded,
    # and a fresh login attempt says so instead of half-opening a session.
    ada_business_id = _business_id("Ada Stores")
    db = _db()
    db.query(Membership).filter(
        Membership.business_id == ada_business_id,
        Membership.user_id == db.scalar(select(User.id).where(User.email == REGISTER_STAFF["email"])),
    ).delete()
    db.commit()
    db.close()

    _logout(client)
    stranded_login = client.post("/login", data={"email": REGISTER_STAFF["email"], "password": REGISTER_STAFF["password"]})
    assert b"no business access" in stranded_login.content
    assert client.get("/dashboard", follow_redirects=False).status_code == 303
