"""Phase 2 tests: product CRUD, validation, tenant isolation, category guard."""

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


def _create_category(client, name):
    client.post("/categories", data={"name": name})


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


def _product_id(business_name, product_name):
    from sqlalchemy import select

    from app.database import SessionLocal
    from app.models import Business, Product

    db = SessionLocal()
    try:
        business = db.scalar(select(Business).where(Business.name == business_name))
        return db.scalar(
            select(Product.id).where(
                Product.business_id == business.id, Product.name == product_name
            )
        )
    finally:
        db.close()


def _create_product(client, **overrides):
    data = {
        "name": "Malt Drink 35cl",
        "sku": "MD-001",
        "description": "",
        "category_id": "",
        "unit_price": "150.00",
        "quantity_in_stock": "24",
        "low_stock_threshold": "6",
    }
    data.update(overrides)
    return client.post("/products", data=data, follow_redirects=False)


def _setup(client):
    _register(client, REGISTER_A)
    _register(client, REGISTER_B)


def test_products_page_requires_authentication(client):
    response = client.get("/products", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_create_list_update_delete_flow(client):
    _setup(client)
    _login(client, REGISTER_A)
    _create_category(client, "Beverages")
    beverages_id = _category_id("Ada Stores", "Beverages")

    response = _create_product(client, category_id=str(beverages_id))
    assert response.status_code == 303
    assert response.headers["location"] == "/products"

    page = client.get("/products")
    assert b"Malt Drink 35cl" in page.content
    assert b"MD-001" in page.content
    assert b"150.00" in page.content
    assert b"Beverages" in page.content

    product_id = _product_id("Ada Stores", "Malt Drink 35cl")
    response = client.post(
        f"/products/{product_id}/edit",
        data={
            "name": "Malt Drink 50cl",
            "sku": "MD-001",
            "description": "Bigger bottle",
            "category_id": str(beverages_id),
            "unit_price": "220.50",
            "quantity_in_stock": "3",
            "low_stock_threshold": "6",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303

    page = client.get("/products")
    assert b"Malt Drink 50cl" in page.content
    assert b"220.50" in page.content
    assert b"Low" in page.content  # 3 <= threshold 6

    response = client.post(f"/products/{product_id}/delete", follow_redirects=False)
    assert response.status_code == 303
    assert b"Malt Drink 50cl" not in client.get("/products").content


def test_duplicate_sku_rejected_within_business(client):
    _setup(client)
    _login(client, REGISTER_A)
    assert _create_product(client).status_code == 303
    response = _create_product(client, name="Other drink", sku="MD-001")
    assert response.status_code == 303
    assert b"already exists" in client.get("/products").content

    # The same SKU is fine for a different business.
    _login(client, REGISTER_B)
    assert _create_product(client, name="Bola Malt").status_code == 303
    assert b"MD-001" in client.get("/products").content


def test_invalid_price_and_quantity_rejected(client):
    _setup(client)
    _login(client, REGISTER_A)
    response = _create_product(client, unit_price="0")
    assert response.status_code == 303
    assert b"price must be above zero" in client.get("/products").content

    response = _create_product(client, quantity_in_stock="-5")
    assert response.status_code == 303
    assert b"cannot be negative" in client.get("/products").content

    response = _create_product(client, unit_price="not-a-number")
    assert response.status_code == 303


def test_search_and_category_filter(client):
    _setup(client)
    _login(client, REGISTER_A)
    _create_category(client, "Beverages")
    _create_category(client, "Snacks")
    beverages_id = _category_id("Ada Stores", "Beverages")
    snacks_id = _category_id("Ada Stores", "Snacks")

    _create_product(client, name="Cola 35cl", category_id=str(beverages_id))
    _create_product(client, name="Chin Chin", sku="", category_id=str(snacks_id))

    # Load once to clear the pending creation flash message.
    client.get("/products")

    # Name search narrows to the matching product only.
    search_page = client.get("/products?q=cola").content
    assert b"Cola 35cl" in search_page
    assert b"Chin Chin" not in search_page

    # Category filter narrows to that category's products only.
    filtered = client.get(f"/products?category={snacks_id}").content
    assert b"Chin Chin" in filtered
    assert b"Cola 35cl" not in filtered


def test_businesses_only_see_their_own_products(client):
    _setup(client)
    _login(client, REGISTER_A)
    assert _create_product(client).status_code == 303
    ada_product_id = _product_id("Ada Stores", "Malt Drink 35cl")

    _login(client, REGISTER_B)
    page = client.get("/products")  # consume any pending flash from A's session
    page = client.get("/products")
    assert b"Malt Drink 35cl" not in page.content

    edit_page = client.get(f"/products/{ada_product_id}/edit", follow_redirects=False)
    assert edit_page.status_code == 303
    assert b"Product not found" in client.get("/products").content

    deleted = client.post(f"/products/{ada_product_id}/delete", follow_redirects=False)
    assert deleted.status_code == 303

    _login(client, REGISTER_A)
    assert b"Malt Drink 35cl" in client.get("/products").content


def test_category_of_other_business_cannot_be_used(client):
    _setup(client)
    _login(client, REGISTER_A)
    _create_category(client, "Ada Beverages")

    _login(client, REGISTER_B)
    _create_category(client, "Bola Snacks")
    foreign_category_id = _category_id("Ada Stores", "Ada Beverages")

    response = _create_product(client, category_id=str(foreign_category_id))
    assert response.status_code == 303
    assert b"this business" in client.get("/products").content


def test_category_with_products_cannot_be_deleted(client):
    _setup(client)
    _login(client, REGISTER_A)
    _create_category(client, "Beverages")
    beverages_id = _category_id("Ada Stores", "Beverages")
    assert _create_product(client, category_id=str(beverages_id)).status_code == 303

    response = client.post(f"/categories/{beverages_id}/delete", follow_redirects=False)
    assert response.status_code == 303
    assert b"still has products" in client.get("/categories").content

    # A category with no products deletes as before.
    _create_category(client, "Empty")
    empty_id = _category_id("Ada Stores", "Empty")
    assert client.post(f"/categories/{empty_id}/delete", follow_redirects=False).status_code == 303


def test_dashboard_shows_product_and_low_stock_counts(client):
    _setup(client)
    _login(client, REGISTER_A)
    _create_category(client, "Beverages")

    _create_product(client, name="Full Stock Item", quantity_in_stock="50", low_stock_threshold="5")
    _create_product(
        client, name="Low Stock Item", sku="LS-001",
        quantity_in_stock="2", low_stock_threshold="5",
    )
    _create_product(
        client, name="Out Of Stock Item", sku="OO-001",
        quantity_in_stock="0", low_stock_threshold="5",
    )

    page = client.get("/dashboard").content
    assert page.count(b'<span class="stat-value">3</span>') >= 1  # product count
    assert page.count(b'<span class="stat-value">2</span>') >= 1  # low + out-of-stock items


def test_new_product_page(client):
    unauth = client.get("/products/new", follow_redirects=False)
    assert unauth.status_code == 303
    assert unauth.headers["location"] == "/login"

    _setup(client)
    _login(client, REGISTER_A)
    _create_category(client, "Beverages")

    response = client.get("/products/new")
    assert response.status_code == 200
    assert b"Add product" in response.content
    assert b"Beverages" in response.content
