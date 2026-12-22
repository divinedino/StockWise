"""Phase 4 tests: ML forecasting functions and the tenant-scoped service."""

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.database import SessionLocal
from app.ml import forecast as ml
from app.models import Business, Product, Sale
from app.services import forecast_service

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


def _seed_product(client, name, sku, price, stock, threshold="2"):
    client.post(
        "/products",
        data={
            "name": name, "sku": sku, "description": "", "category_id": "",
            "unit_price": price, "quantity_in_stock": stock,
            "low_stock_threshold": threshold,
        },
    )
    db = _db()
    try:
        return db.scalar(select(Product.id).where(Product.sku == sku))
    finally:
        db.close()


def _record_sale(client, product_id, quantity, days_ago=0):
    response = client.post(
        "/sales/new",
        data={"product_id": [str(product_id)], "quantity": [str(quantity)]},
        follow_redirects=False,
    )
    assert response.status_code == 303
    if days_ago:
        db = _db()
        try:
            sale = db.scalars(select(Sale).order_by(Sale.id.desc())).first()
            sale.created_at = datetime.now() - timedelta(days=days_ago)
            db.commit()
        finally:
            db.close()


# ---------- pure ML functions ----------

def test_project_demand_handles_empty_and_zero_history():
    assert ml.project_demand([], 7) == (0, "no-history")
    assert ml.project_demand([0, 0, 0], 7) == (0, "no-history")


def test_outlier_capping_and_exponential_smoothing():
    # Median of non-zero [2, 2, 2, 2, 50] is 2.0 -> cap at 6.0
    capped = ml.cap_outliers([2, 0, 2, 2, 2, 50])
    assert capped == [2.0, 0.0, 2.0, 2.0, 2.0, 6.0]

    fc = ml.forecast_series([2, 0, 2, 2, 2, 50], 7)
    assert fc["method"] == "exponential-smoothing"
    assert fc["method_label"] == "Smoothed average"
    assert fc["low"] <= fc["projected"] <= fc["high"]


def test_reorder_quantity_and_confidence_levels():
    assert ml.daily_rate([]) == 0.0
    assert ml.reorder_quantity(10, 0.0) == 0
    # avg 2/day * (3 + 7) + 2 safety - 5 stock = 17
    assert ml.reorder_quantity(5, 2.0, lead_time_days=3, safety_stock=2, horizon_days=7) == 17
    assert ml.reorder_quantity(50, 2.0, lead_time_days=3, safety_stock=2, horizon_days=7) == 0

    assert ml.confidence_level(10, 10) == "Low"
    assert ml.confidence_level(20, 4) == "Low"
    assert ml.confidence_level(20, 5) == "Medium"
    assert ml.confidence_level(61, 10) == "High"


# ---------- service and page ----------

def test_forecast_page_requires_authentication(client):
    response = client.get("/forecast", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_recommendations_rank_shortfall_and_respect_tenants(client):
    _register(client, REGISTER_A)
    _register(client, REGISTER_B)
    _login(client, REGISTER_A)

    low = _seed_product(client, "Fast Mover", "FM-1", "100.00", 10)
    healthy = _seed_product(client, "Slow Mover", "SM-1", "100.00", 500)

    _record_sale(client, low, 4, days_ago=1)
    _record_sale(client, healthy, 1, days_ago=1)

    business_id = _business_id("Ada Stores")
    db = _db()
    rows = forecast_service.recommendations(db, business_id)
    db.close()

    by_name = {row["product"].name: row for row in rows}
    assert set(by_name) == {"Fast Mover", "Slow Mover"}

    fast = by_name["Fast Mover"]
    slow = by_name["Slow Mover"]
    assert fast["stock"] == 6 and fast["reorder"] >= 1
    assert slow["reorder"] == 0
    assert fast["method"] == "exponential-smoothing"
    assert fast["confidence"] == "Low"
    assert rows.index(fast) < rows.index(slow)
    assert fast["cover_days"] is not None

    # Business B sees only its own (empty) product set.
    db = _db()
    other_rows = forecast_service.recommendations(db, _business_id("Bola Mart"))
    db.close()
    assert other_rows == []


def test_forecast_page_renders_insight_rows_and_settings(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    pid = _seed_product(client, "Fast Mover", "FM-1", "100.00", 10)
    _record_sale(client, pid, 4, days_ago=1)

    page = client.get("/forecast")
    assert page.status_code == 200
    assert b"Fast Mover" in page.content
    assert b"All stocked up" in page.content or b"Current Recommendation" in page.content
    assert b"Suggested reorder" in page.content
    assert b"Smoothed average" in page.content

    settings = client.post(
        "/forecast/settings",
        data={"lead_time": "5", "safety_stock": "4", "horizon": "14"},
        follow_redirects=False,
    )
    assert settings.status_code == 303
    assert settings.headers["location"] == "/forecast?horizon=14"

    export = client.get("/forecast/export?horizon=7")
    assert export.status_code == 200
    assert b"Fast Mover" in export.content
