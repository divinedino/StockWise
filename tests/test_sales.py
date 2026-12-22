"""Phase 2 tests: sale recording, atomic stock deduction, tenant isolation."""

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Business, Product, Sale, SaleItem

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


def _seed_product(client, business_name, name, sku, price, qty, threshold="2"):
    client.post(
        "/products",
        data={
            "name": name,
            "sku": sku,
            "description": "",
            "category_id": "",
            "unit_price": price,
            "quantity_in_stock": qty,
            "low_stock_threshold": threshold,
        },
    )
    return _product_id(business_name, name)


def _product_id(business_name, product_name):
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


def _stock_of(product_id):
    db = SessionLocal()
    try:
        return db.get(Product, product_id).quantity_in_stock
    finally:
        db.close()


def _post_sale(client, pairs):
    return client.post(
        "/sales/new",
        data={"product_id": [str(p) for p, _ in pairs], "quantity": [str(q) for _, q in pairs]},
        follow_redirects=False,
    )


def test_sales_pages_require_authentication(client):
    for path in ("/sales", "/sales/new"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/login"


def test_record_sale_deducts_stock_and_shows_detail(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    cola = _seed_product(client, "Ada Stores", "Cola 35cl", "CL-1", "100.00", 10)
    malt = _seed_product(client, "Ada Stores", "Malt 50cl", "ML-1", "250.00", 5)

    response = _post_sale(client, [(cola, 3), (malt, 2)])
    assert response.status_code == 303
    sale_path = response.headers["location"]
    assert sale_path.startswith("/sales/")

    assert _stock_of(cola) == 7
    assert _stock_of(malt) == 3

    page = client.get(sale_path)
    assert page.status_code == 200
    assert b"Cola 35cl" in page.content and b"Malt 50cl" in page.content
    assert b"800.00" in page.content  # 3*100 + 2*250

    listing = client.get("/sales").content
    assert b"#1" in listing or b"sale" in listing.lower()


def test_duplicate_product_lines_are_merged(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    cola = _seed_product(client, "Ada Stores", "Cola 35cl", "CL-1", "100.00", 10)

    response = _post_sale(client, [(cola, 2), (cola, 3)])
    assert response.status_code == 303

    db = SessionLocal()
    try:
        assert len(db.scalars(select(SaleItem)).all()) == 1
        item = db.scalar(select(SaleItem))
        assert item.quantity == 5
        assert float(item.line_total) == 500.0
    finally:
        db.close()
    assert _stock_of(cola) == 5


def test_insufficient_stock_rejects_whole_sale(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    cola = _seed_product(client, "Ada Stores", "Cola 35cl", "CL-1", "100.00", 4)
    malt = _seed_product(client, "Ada Stores", "Malt 50cl", "ML-1", "250.00", 5)

    response = _post_sale(client, [(cola, 3), (malt, 9)])
    assert response.status_code == 303

    page = client.get("/sales/new")
    assert b"Not enough stock" in page.content

    # Nothing was deducted and no sale rows exist.
    assert _stock_of(cola) == 4
    assert _stock_of(malt) == 5
    db = SessionLocal()
    try:
        assert db.scalars(select(Sale)).all() == []
        assert db.scalars(select(SaleItem)).all() == []
    finally:
        db.close()


def test_empty_or_invalid_sales_are_rejected(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    cola = _seed_product(client, "Ada Stores", "Cola 35cl", "CL-1", "100.00", 10)

    # No line selected (all template rows submit 0/0).
    response = _post_sale(client, [(0, 0)])
    assert response.status_code == 303
    assert b"at least one product" in client.get("/sales/new").content

    # Zero quantity for a real product.
    response = _post_sale(client, [(cola, 0)])
    assert response.status_code == 303
    assert b"at least one product" in client.get("/sales/new").content

    # Unknown product id.
    response = _post_sale(client, [(9999, 1)])
    assert response.status_code == 303
    assert b"not available" in client.get("/sales/new").content

    db = SessionLocal()
    try:
        assert db.scalars(select(Sale)).all() == []
    finally:
        db.close()


def test_businesses_only_see_their_own_sales(client):
    _register(client, REGISTER_A)
    _register(client, REGISTER_B)
    _login(client, REGISTER_A)
    cola = _seed_product(client, "Ada Stores", "Cola 35cl", "CL-1", "100.00", 10)
    response = _post_sale(client, [(cola, 2)])
    ada_sale_url = response.headers["location"]

    _login(client, REGISTER_B)
    page = client.get("/sales")
    assert b"Cola 35cl" not in page.content  # no shared table of sale lines

    # B cannot open A's sale detail by guessing the URL.
    sale_id = ada_sale_url.rsplit("/", 1)[-1]
    detail = client.get(f"/sales/{sale_id}", follow_redirects=False)
    assert detail.status_code == 303
    assert b"Sale not found" in client.get("/sales").content

    # B cannot create a sale that spends A's stock.
    response = _post_sale(client, [(cola, 1)])
    assert response.status_code == 303
    assert b"not available" in client.get("/sales/new").content
    assert _stock_of(cola) == 8  # A's deduction only


def test_dashboard_sales_and_revenue_today(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    cola = _seed_product(client, "Ada Stores", "Cola 35cl", "CL-1", "100.00", 10)
    _post_sale(client, [(cola, 2)])

    html = client.get("/dashboard").text
    q = chr(34)
    marker = "stat-value" + q + ">"
    values = [part.split("<")[0] for part in html.split(marker)[1:]]
    assert "1" in values      # sales today
    assert "200.00" in values  # revenue today


def test_dashboard_empty_state_and_zero_stat_sparklines(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)

    html = client.get("/dashboard").text

    assert "No sales yet. Record your first sale to see revenue trends." in html
    assert 'href="/sales/new" class="btn btn-primary btn-sm">Record Sale</a>' in html
    assert "kpi-spark" not in html
    assert "Starting to build your catalog" in html
