"""Hardening tests: CSRF enforcement on mutating routes, login throttling."""

REGISTER = {
    "full_name": "Ada Okafor",
    "email": "ada@example.com",
    "business_name": "Ada Stores",
    "password": "correct-horse-1",
    "password_confirm": "correct-horse-1",
}


def _register(client):
    client.post("/register", data=REGISTER)


def test_post_without_csrf_token_is_rejected(client):
    _register(client)

    # Prime a session token the way a browser would, then omit it on purpose.
    client.get("/login")
    from fastapi.testclient import TestClient  # noqa: F401  (kept off the hot path)

    raw = client._inner  # the wrapped TestClient, for token-less requests
    response = raw.post("/login", data={"email": REGISTER["email"], "password": REGISTER["password"]})
    assert response.status_code == 400
    assert b"CSRF" in response.content


def test_post_with_valid_csrf_token_succeeds(client):
    _register(client)
    login = client.post("/login", data={"email": REGISTER["email"], "password": REGISTER["password"]})
    assert login.status_code == 200  # followed redirect lands on the dashboard
    created = client.post("/categories", data={"name": "Beverages"})
    assert b"Beverages" in created.content or created.status_code == 200


def test_all_form_templates_carry_the_token_field():
    from pathlib import Path

    template_dir = Path(__file__).resolve().parents[1] / "app" / "templates"
    forms = [
        (path, line)
        for path in template_dir.rglob("*.html")
        for line in path.read_text(encoding="utf-8").splitlines()
        if "<form" in line and 'method="post"' in line
    ]
    assert forms, "expected at least one POST form in the templates"
    for path, _ in forms:
        body = path.read_text(encoding="utf-8")
        assert 'include "_csrf.html"' in body, f"missing CSRF include in {path.name}"


def test_login_locks_after_repeated_failures(client):
    _register(client)

    bad = {"email": REGISTER["email"], "password": "wrong-password"}
    for _ in range(4):
        page = client.post("/login", data=bad)
        assert b"Incorrect email or password" in page.content

    # Four failures leave the door open for the correct password.
    ok = client.post("/login", data={"email": REGISTER["email"], "password": REGISTER["password"]})
    assert ok.status_code == 200
    assert client.get("/dashboard", follow_redirects=False).status_code == 200

    # Start over: five consecutive failures lock the account.
    client.post("/logout")
    from app.services import auth_service

    auth_service.reset_login_failures(REGISTER["email"])
    for _ in range(5):
        client.post("/login", data=bad)
    page = client.post("/login", data=bad)  # the attempt that meets the lock
    assert b"Too many failed sign-in attempts" in page.content

    # Even the right password is refused while locked out.
    locked = client.post("/login", data={"email": REGISTER["email"], "password": REGISTER["password"]})
    assert b"Too many failed sign-in attempts" in locked.content
    assert client.get("/dashboard", follow_redirects=False).status_code == 303

    # Unlocking restores normal behaviour.
    auth_service.reset_login_failures(REGISTER["email"])
    unlocked = client.post("/login", data={"email": REGISTER["email"], "password": REGISTER["password"]})
    assert unlocked.status_code == 200


def test_failure_counter_is_per_account(client):
    _register(client)
    from app.services import auth_service

    for _ in range(5):
        client.post("/login", data={"email": REGISTER["email"], "password": "wrong-password"})

    # A different account is unaffected by this lock.
    other = client.post("/login", data={"email": "other@example.com", "password": "whatever-1"})
    assert b"Incorrect email or password" in other.content

    auth_service.reset_login_failures(REGISTER["email"])
