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
    assert response.status_code == 200
    assert b"already exists" in response.content
    assert b'role="alert"' in response.content
    assert b"data-loading-button" in response.content
    assert response.content.count(b'class="password-toggle"') == 2


def test_register_password_mismatch_and_short_password_fail(client):
    bad = dict(REGISTER, password_confirm="different")
    mismatch = client.post("/register", data=bad)
    assert b"do not match" in mismatch.content
    assert b'role="alert"' in mismatch.content

    short = dict(REGISTER, password="short", password_confirm="short")
    assert b"at least 8" in client.post("/register", data=short).content


def test_login_logout_flow(client):
    client.post("/register", data=REGISTER)

    # Wrong password gets the generic message and stays on the form.
    bad = {"email": REGISTER["email"], "password": "wrong-password"}
    response = client.post("/login", data=bad, follow_redirects=False)
    assert response.status_code == 200
    assert b"Incorrect email or password" in response.content
    assert b'role="alert"' in response.content
    assert b"Account created. You can sign in now." not in response.content

    good = {"email": REGISTER["email"], "password": REGISTER["password"]}
    response = client.post("/login", data=good, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/dashboard"

    home = client.get("/", follow_redirects=False)
    assert home.status_code == 303
    assert home.headers["location"] == "/dashboard"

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
    assert b"Know what's in stock and what to order next." in response.content
    assert b"Built for retail stores - Naira-ready" in response.content
    assert b'href="#features"' in response.content
    assert b'href="#how-it-works"' in response.content
    assert b'href="#under-the-hood"' in response.content
    assert b'href="#faq"' in response.content
    assert b"Track stock live" in response.content
    assert b"Record sales fast" in response.content
    assert b"Reports and insights" in response.content
    assert b"Demand forecasting" in response.content
    assert b"Get reorder suggestions" in response.content
    assert b"Get a suggested quantity based on recent demand, current stock, lead time and safety stock." in response.content
    assert b"Sample data" in response.content
    assert b"Notebook (A5)" in response.content
    assert b"Olive oil (250 ml)" in response.content
    assert b"Coffee beans (250 g)" in response.content
    assert b"not a real store or current price list" in response.content
    assert b"simple exponential smoothing across the daily history" in response.content
    assert b"simple exponential smoothing (alpha = 0.3)" in response.content
    assert b"role=\"tablist\"" in response.content
    assert b"Built for reliability" in response.content
    assert b"https://github.com/divinedino" in response.content
    assert response.content.count(b"<details") == 4
    assert response.content.count(b'action="/demo"') == 2

    login_page = client.get("/login")
    assert login_page.status_code == 200
    assert b"auth-layout" in login_page.content
    assert b"Welcome back" in login_page.content
    assert b"novalidate" in login_page.content
    assert b"login-email-error" in login_page.content
    assert b"login-password-error" in login_page.content
    assert b"Google" not in login_page.content
    assert b"Forgot password" not in login_page.content
    assert b"auth-panel-wordmark" not in login_page.content
    assert b"auth-brand-art" not in login_page.content
    assert b"Sample preview" in login_page.content
    assert b"/static/favicon.svg" in login_page.content

    register_page = client.get("/register")
    assert register_page.status_code == 200
    assert b"auth-layout" in register_page.content
    assert b"Create your account" in register_page.content
    assert b"novalidate" in register_page.content
    assert b"auth-brand-art" not in register_page.content
    assert b"Sample preview" in register_page.content
    for error_id in (
        b"register-name-error",
        b"register-email-error",
        b"register-business-error",
        b"register-password-error",
        b"register-password-confirm-error",
    ):
        assert error_id in register_page.content
