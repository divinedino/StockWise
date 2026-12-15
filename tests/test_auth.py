"""Phase 1 tests: registration creates user+business+membership; login gates pages."""

REGISTER = {
    "full_name": "Ada Okafor",
    "email": "ada@example.com",
    "business_name": "Ada Stores",
    "password": "correct-horse-1",
    "password_confirm": "correct-horse-1",
}


def test_register_creates_user_business_and_membership(client):
    response = client.post("/register", data=REGISTER, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"

    from sqlalchemy import select

    from app.database import SessionLocal
    from app.models import Business, Membership, User

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "ada@example.com"))
        assert user is not None and user.id == int(user.id)
        assert user.hashed_password != REGISTER["password"]

        business = db.scalar(select(Business).where(Business.name == "Ada Stores"))
        assert business is not None and business.currency == "NGN"

        membership = db.scalar(select(Membership))
        assert membership is not None
        assert (membership.user_id, membership.business_id, membership.role) == (
            user.id,
            business.id,
            "owner",
        )
    finally:
        db.close()


def test_register_duplicate_email_is_rejected(client):
    client.post("/register", data=REGISTER)
    response = client.post("/register", data=REGISTER)
    assert response.status_code == 200  # form re-rendered with a flash message
    assert b"already exists" in response.content


def test_register_password_mismatch_and_short_password_fail(client):
    bad = dict(REGISTER, password_confirm="different")
    assert b"do not match" in client.post("/register", data=bad).content

    short = dict(REGISTER, password="short", password_confirm="short")
    assert b"at least 8" in client.post("/register", data=short).content


def test_login_logout_flow(client):
    client.post("/register", data=REGISTER)

    # Wrong password gets the generic message and stays on the form.
    bad = {"email": REGISTER["email"], "password": "wrong-password"}
    response = client.post("/login", data=bad, follow_redirects=False)
    assert response.status_code == 200
    assert b"Incorrect email or password" in response.content

    good = {"email": REGISTER["email"], "password": REGISTER["password"]}
    response = client.post("/login", data=good, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/dashboard"

    response = client.get("/dashboard")
    assert response.status_code == 200
    assert b"Ada Stores" in response.content

    response = client.post("/logout", follow_redirects=False)
    assert response.status_code == 303
    assert client.get("/dashboard", follow_redirects=False).status_code == 303


def test_dashboard_requires_authentication(client):
    response = client.get("/dashboard", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_landing_page_renders(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Create your business account" in response.content
