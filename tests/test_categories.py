"""Phase 2 tests: category CRUD and per-business tenant isolation."""

REGISTER_A = {
    "full_name": "Ada Okafor",
    "email": "ada@example.com",
    "business_name": "Ada Stores",
    "password": "correct-horse-1",
    "password_confirm": "correct-horse-1",
}

REGISTER_B = {
    "full_name": "Bola Ade",
    "email": "bola@example.com",
    "business_name": "Bola Mart",
    "password": "correct-horse-1",
    "password_confirm": "correct-horse-1",
}


def _register(client, payload):
    client.post("/register", data=payload)


def _login(client, payload):
    client.post("/login", data={"email": payload["email"], "password": payload["password"]})


def _create(client, name, description=""):
    return client.post(
        "/categories",
        data={"name": name, "description": description},
        follow_redirects=False,
    )


def _category_id(business_name, category_name):
    from sqlalchemy import select

    from app.database import SessionLocal
    from app.models import Business, Category

    db = SessionLocal()
    try:
        business = db.scalar(select(Business).where(Business.name == business_name))
        return db.scalar(
            select(Category.id).where(
                Category.business_id == business.id, Category.name == category_name
            )
        )
    finally:
        db.close()


def test_categories_page_requires_authentication(client):
    response = client.get("/categories", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_create_list_update_delete_flow(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)

    response = _create(client, "Beverages", "Cold drinks")
    assert response.status_code == 303
    assert response.headers["location"] == "/categories"

    response = client.get("/categories")
    assert response.status_code == 200
    assert b"Beverages" in response.content and b"Cold drinks" in response.content

    cat_id = _category_id("Ada Stores", "Beverages")

    response = client.post(
        f"/categories/{cat_id}/edit",
        data={"name": "Beverages & Juices", "description": "All drinks"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert client.get("/categories").content.count(b"Beverages &amp; Juices") >= 1

    response = client.post(f"/categories/{cat_id}/delete", follow_redirects=False)
    assert response.status_code == 303
    assert b"Beverages &amp; Juices" not in client.get("/categories").content


def test_duplicate_category_name_rejected(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)

    assert _create(client, "Snacks").status_code == 303
    response = _create(client, "Snacks")
    assert response.status_code == 303
    assert b"already exists" in client.get("/categories").content


def test_short_category_name_rejected(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    response = _create(client, "S")
    assert response.status_code == 303
    assert b"2-100 characters" in client.get("/categories").content


def test_businesses_only_see_their_own_categories(client):
    _register(client, REGISTER_A)
    _register(client, REGISTER_B)

    _login(client, REGISTER_A)
    assert _create(client, "Household").status_code == 303
    ada_household_id = _category_id("Ada Stores", "Household")

    # Business B never sees A's category in its list...
    _login(client, REGISTER_B)
    page = client.get("/categories")
    assert b"Household" not in page.content
    assert b"No categories yet" in page.content

    # ...and cannot edit or delete it by guessing the URL.
    edit_page = client.get(f"/categories/{ada_household_id}/edit", follow_redirects=False)
    assert edit_page.status_code == 303
    assert b"Category not found" in client.get("/categories").content

    deleted = client.post(
        f"/categories/{ada_household_id}/delete", follow_redirects=False
    )
    assert deleted.status_code == 303

    # The row is untouched: only its owning business can remove it.
    _login(client, REGISTER_A)
    assert b"Household" in client.get("/categories").content


def test_category_summary_highest_stock_value_and_tie(client):
    from sqlalchemy import select

    from app.database import SessionLocal
    from app.models import Business
    from app.services import category_service

    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    assert _create(client, "Stationary").status_code == 303
    assert _create(client, "Food").status_code == 303

    stat_id = _category_id("Ada Stores", "Stationary")
    food_id = _category_id("Ada Stores", "Food")

    # Equal stock value (1000 each) -> tie shows "-"
    client.post(
        "/products",
        data={
            "name": "Pencil", "sku": "P-1", "description": "", "category_id": str(stat_id),
            "unit_price": "100.00", "quantity_in_stock": "10", "low_stock_threshold": "2",
        },
    )
    client.post(
        "/products",
        data={
            "name": "Yam", "sku": "Y-1", "description": "", "category_id": str(food_id),
            "unit_price": "500.00", "quantity_in_stock": "2", "low_stock_threshold": "2",
        },
    )

    db = SessionLocal()
    try:
        business_id = db.scalar(select(Business.id).where(Business.name == "Ada Stores"))
        assert category_service.category_summary(db, business_id)["top_name"] == "-"
    finally:
        db.close()

    # Add another product to Food so it has strictly higher stock value.
    client.post(
        "/products",
        data={
            "name": "Rice", "sku": "R-1", "description": "", "category_id": str(food_id),
            "unit_price": "1000.00", "quantity_in_stock": "1", "low_stock_threshold": "1",
        },
    )
    html = client.get("/categories").text
    assert "2 of 2 in use" in html
    assert "Food" in html
