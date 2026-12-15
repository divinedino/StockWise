"""CSV import/export tests: round-trip, row errors, tenant scoping."""

import io

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Business, Product, StockMovement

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

HEADER = "name,sku,description,category,unit_price,quantity_in_stock,low_stock_threshold\n"


def _db():
    return SessionLocal()


def _business_id(business_name):
    db = _db()
    try:
        return db.scalar(select(Business.id).where(Business.name == business_name))
    finally:
        db.close()


def _register(client, payload):
    client.post("/register", data=payload)


def _login(client, payload):
    client.post("/login", data={"email": payload["email"], "password": payload["password"]})


def _logout(client):
    client.post("/logout")


def _upload(client, body: str):
    return client.post(
        "/products/import",
        files={"file": ("products.csv", io.BytesIO(body.encode("utf-8")), "text/csv")},
        follow_redirects=False,
    )


def _upload_followed(client, body: str):
    """Import and return the products page the redirect lands on (carries flash)."""
    return client.post(
        "/products/import",
        files={"file": ("products.csv", io.BytesIO(body.encode("utf-8")), "text/csv")},
    )


def test_csv_routes_require_authentication(client):
    for path in ("/products/export", "/products/import", "/products/import/template"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/login"
    response = client.post("/products/import", follow_redirects=False)
    assert response.status_code == 303


def test_import_creates_products_with_categories_and_movements(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    client.post("/categories", data={"name": "Beverages"})

    csv_body = (
        HEADER
        + "Malt 35cl,MD-001,Bottle drink,Beverages,150.00,24,6\n"
        + "Chin Chin,CC-001,Snack,,300.00,10,3\n"
    )
    response = _upload(client, csv_body)
    assert response.status_code == 303

    summary_page = client.get("/products").content
    assert b"Malt 35cl" in summary_page and b"Chin Chin" in summary_page

    db = _db()
    business_id = _business_id("Ada Stores")
    products = {
        p.name: p
        for p in db.scalars(select(Product).where(Product.business_id == business_id))
    }
    db.close()
    assert products["Malt 35cl"].sku == "MD-001"
    assert float(products["Malt 35cl"].unit_price) == 150.00
    assert products["Malt 35cl"].quantity_in_stock == 24
    assert products["Chin Chin"].category_id is None

    db = _db()
    movements = [
        m.reason
        for m in db.scalars(
            select(StockMovement).where(StockMovement.business_id == business_id)
        )
    ]
    db.close()
    assert movements.count("initial") == 2


def test_import_reports_row_errors_and_missing_columns(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)

    body = (
        HEADER
        + "Good Item,GI-1,, ,120.00,5,2\n"                 # valid, blank category
        + "Bad Price,BP-1,,,-5,5,2\n"                      # invalid price
        + "Bad Qty,BQ-1,,,100.00,-2,2\n"                   # invalid quantity
        + ",NOSKU,,,,,\n"                                  # blank name
        + "Good Item,GI-1,,,130.00,1,1\n"                  # duplicate sku in file
    )
    followed = _upload_followed(client, body)
    text = followed.text
    assert "1 product(s) created" in text
    assert "Row 3" in text and "Row 4" in text and "Row 5" in text and "Row 6" in text

    bad_header = "name,description\nOnly Name,Missing price columns\n"
    rejected = client.post(
        "/products/import",
        files={"file": ("p.csv", io.BytesIO(bad_header.encode("utf-8")), "text/csv")},
    )
    assert "Missing required column" in rejected.text

    empty = client.post(
        "/products/import",
        files={"file": ("p.csv", io.BytesIO(b""), "text/csv")},
    )
    assert "empty" in empty.text


def test_export_round_trips_current_products(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    client.post("/categories", data={"name": "Beverages"})
    client.post(
        "/products",
        data={
            "name": "Malt 35cl", "sku": "MD-001", "description": "Bottle drink",
            "category_id": "", "unit_price": "150.00",
            "quantity_in_stock": "24", "low_stock_threshold": "6",
        },
    )

    response = client.get("/products/export")
    assert response.status_code == 200
    assert response.headers["content-disposition"].endswith('products.csv"')
    body = response.text.strip().splitlines()
    assert body[0].startswith("name,sku,description,category")
    assert any(row.startswith("Malt 35cl,MD-001,Bottle drink,,") for row in body[1:])


def test_import_and_export_are_tenant_scoped(client):
    _register(client, REGISTER_A)
    _register(client, REGISTER_B)
    _login(client, REGISTER_A)
    _upload(client, HEADER + "Ada Only,AO-1,,,100.00,5,2\n")

    _logout(client)
    _login(client, REGISTER_B)
    other_export = client.get("/products/export").text
    assert "Ada Only" not in other_export

    # The same SKU is legal in a different business; B's import succeeds and
    # Ada's rows stay untouched.
    followed = _upload_followed(client, HEADER + "Bola Item,AO-1,,,100.00,1,1\n")
    assert "1 product(s) created" in followed.text

    db = _db()
    ada_business_id = _business_id("Ada Stores")
    ada_products = db.scalars(
        select(Product).where(Product.business_id == ada_business_id)
    ).all()
    db.close()
    assert [p.name for p in ada_products] == ["Ada Only"]
