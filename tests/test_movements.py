"""Phase 3 tests: stock movement ledger, restock action, low-stock surfacing."""

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Business, Product, Sale, StockMovement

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


def _seed(client, business_name, name, sku, price, qty, threshold="5"):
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


def _movements(business_name=None):
    db = SessionLocal()
    try:
        stmt = select(StockMovement).order_by(StockMovement.id)
        rows = list(db.scalars(stmt))
        if business_name is None:
            return rows
        business = db.scalar(select(Business).where(Business.name == business_name))
        return [m for m in rows if m.business_id == business.id]
    finally:
        db.close()


def _stock_of(product_id):
    db = SessionLocal()
    try:
        return db.get(Product, product_id).quantity_in_stock
    finally:
        db.close()


def test_movements_page_requires_authentication(client):
    response = client.get("/movements", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_movements_written_for_create_adjust_sale_restock(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    cola = _seed(client, "Ada Stores", "Cola 35cl", "CL-1", "100.00", 10)

    initial = _movements("Ada Stores")
    assert [(m.reason, m.quantity_delta) for m in initial] == [("initial", 10)]

    # Quantity edit writes an adjustment movement with the signed delta.
    client.post(
        f"/products/{cola}/edit",
        data={
            "name": "Cola 35cl", "sku": "CL-1", "description": "", "category_id": "",
            "unit_price": "100.00", "quantity_in_stock": "8", "low_stock_threshold": "5",
        },
    )
    adjustments = [(m.reason, m.quantity_delta) for m in _movements("Ada Stores") if m.reason == "adjustment"]
    assert adjustments == [("adjustment", -2)]

    # A sale writes one negative movement per product line, referencing the sale.
    client.post(
        "/sales/new",
        data={"product_id": [str(cola)], "quantity": ["3"]},
        follow_redirects=False,
    )
    sale_id = SessionLocal().scalar(select(Sale.id))
    sale_moves = [m for m in _movements("Ada Stores") if m.reason == "sale"]
    assert [(m.quantity_delta, m.reference_id) for m in sale_moves] == [(-3, sale_id)]

    # Restock raises stock and logs a positive movement.
    response = client.post(
        f"/products/{cola}/restock", data={"quantity": "4"}, follow_redirects=False
    )
    assert response.status_code == 303
    assert _stock_of(cola) == 9  # 8 - 3 + 4
    assert ("restock", 4) in [(m.reason, m.quantity_delta) for m in _movements("Ada Stores")]

    # The ledger page renders rows for all of the above.
    page = client.get("/movements").content
    for expected in (b"Initial", b"Adjustment", b"Sale", b"Restock"):
        assert expected in page


def test_restock_rejects_non_positive_amounts(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    cola = _seed(client, "Ada Stores", "Cola 35cl", "CL-1", "100.00", 10)

    for bad in ("0", "-3", "abc"):
        client.post(f"/products/{cola}/restock", data={"quantity": bad})
    assert _stock_of(cola) == 10
    assert all(m.reason != "restock" for m in _movements("Ada Stores"))


def test_movements_are_tenant_scoped(client):
    _register(client, REGISTER_A)
    _register(client, REGISTER_B)
    _login(client, REGISTER_A)
    _seed(client, "Ada Stores", "Cola 35cl", "CL-1", "100.00", 10)

    _login(client, REGISTER_B)
    page = client.get("/movements").content
    assert b"Cola 35cl" not in page
    assert b"No stock movements" in page

    ada_movements = _movements("Ada Stores")
    assert len(ada_movements) == 1 and ada_movements[0].reason == "initial"

    # B cannot restock A's product by guessing the URL.
    response = client.post(
        f"/products/{ada_movements[0].product_id}/restock",
        data={"quantity": "5"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert _stock_of(ada_movements[0].product_id) == 10


def test_deleting_product_removes_its_movements(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    cola = _seed(client, "Ada Stores", "Cola 35cl", "CL-1", "100.00", 10)
    client.post(f"/products/{cola}/restock", data={"quantity": "2"})

    assert len(_movements("Ada Stores")) == 2
    client.post(f"/products/{cola}/delete", follow_redirects=False)
    assert _movements("Ada Stores") == []


def test_dashboard_low_stock_panel_and_activity(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    cola = _seed(client, "Ada Stores", "Cola 35cl", "CL-1", "100.00", 3, threshold="5")
    _seed(client, "Ada Stores", "Malt 50cl", "ML-1", "250.00", 40, threshold="5")

    html = client.get("/dashboard").text
    assert "Cola 35cl" in html          # low-stock item surfaced in its panel
    assert "Malt 50cl" in html         # healthy product present in activity panel
    assert "Restock" in html            # quick restock action rendered
    assert "Initial" in html            # recent activity lists ledger reasons
