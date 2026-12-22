"""Dashboard analytics, KPI trends, catalog health, and activity tests."""

from datetime import datetime, timedelta

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Business, Product, Sale
from app.services import product_service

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


def _seed_product(client, name, sku, price, qty, threshold="5"):
    client.post(
        "/products",
        data={
            "name": name,
            "sku": sku,
            "description": "",
            "category_id": "",
            "unit_price": price,
            "quantity_in_stock": str(qty),
            "low_stock_threshold": str(threshold),
        },
    )
    db = SessionLocal()
    try:
        return db.scalar(select(Product.id).where(Product.sku == sku))
    finally:
        db.close()


def test_dashboard_empty_period_shows_empty_state(client):
    _register_and_login(client)
    pid = _seed_product(client, "Malt", "MLT-1", "200.00", 20, "5")
    client.post("/sales/new", data={"product_id": [str(pid)], "quantity": ["2"]})

    # Backdate the only sale to 40 days ago so 30D has no sales while 90D does.
    db = SessionLocal()
    try:
        sale = db.scalars(select(Sale)).first()
        sale.created_at = datetime.now() - timedelta(days=40)
        db.commit()
    finally:
        db.close()

    resp_30 = client.get("/dashboard?days=30")
    assert resp_30.status_code == 200
    assert b"No sales recorded in this period" in resp_30.content

    resp_90 = client.get("/dashboard?days=90")
    assert resp_90.status_code == 200
    assert b"dash-revenue-trend" in resp_90.content
    assert b"No sales recorded in this period" not in resp_90.content


def test_dashboard_kpi_trends_and_activity_links(client):
    _register_and_login(client)
    p1 = _seed_product(client, "Rice 5kg", "RC-5", "1000.00", 10, "5")
    p2 = _seed_product(client, "Oil 1L", "OL-1", "500.00", 2, "5")

    # Yesterday's sale: 1000.00
    client.post("/sales/new", data={"product_id": [str(p1)], "quantity": ["1"]})
    db = SessionLocal()
    try:
        yesterday_sale = db.scalars(select(Sale).order_by(Sale.id)).first()
        yesterday_sale.created_at = datetime.now() - timedelta(days=1)
        db.commit()
    finally:
        db.close()

    # Today's sale: 2000.00 (+100% vs yesterday)
    client.post("/sales/new", data={"product_id": [str(p1)], "quantity": ["2"]})
    db = SessionLocal()
    try:
        today_sale = db.scalars(select(Sale).order_by(Sale.id.desc())).first()
        today_sale_id = today_sale.id
        business_id = db.scalar(select(Business.id).where(Business.name == "Ada Stores"))
        assert product_service.count_out_of_stock(db, business_id) == 0
        assert product_service.restock_deficit(db, business_id) == 3  # Oil 1L: 5 - 2
        assert [p.id for p in product_service.restock_candidates(db, business_id)] == [p2, p1]
    finally:
        db.close()

    html = client.get("/dashboard").text
    assert "+100% vs yesterday" in html
    assert f'/sales/{today_sale_id}' in html
    assert f'/products/{p2}/edit' in html
    assert "3 units" in html
