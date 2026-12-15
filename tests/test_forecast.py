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


def test_project_demand_average_path_matches_mean_rate():
    # 14+ days of history would switch to the regression path, so stay short.
    series = [2, 0, 2, 0, 2]  # mean 1.2/day
    projected, method = ml.project_demand(series, 5)
    assert method == "average"
    assert projected == 6  # 1.2 * 5


def test_project_demand_trend_path_tracks_growth():
    growing = list(range(0, 30))  # steady +1/day growth
    projected, method = ml.project_demand(growing, 7)
    assert method == "trend"
    assert projected >= 7 * 25  # last-week levels continue, not the flat mean


def test_suggested_reorder_and_daily_rate():
    assert ml.daily_rate([]) == 0.0
    assert ml.daily_rate([3, 0, 0, 0]) == 0.75
    assert ml.suggested_reorder(10, 4) == 0
    assert ml.suggested_reorder(4, 10) == 6
    assert ml.suggested_reorder(0, 1) == 1  # never a fractional suggestion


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
    healthy = _seed_product(client, "Slow Mover", "SM-1", "100.00", 50)

    _record_sale(client, low, 4, days_ago=1)     # one dense sale day
    _record_sale(client, healthy, 1, days_ago=1)

    business_id = _business_id("Ada Stores")
    db = _db()
    rows = forecast_service.recommendations(db, business_id)
    db.close()

    by_name = {row["product"].name: row for row in rows}
    assert set(by_name) == {"Fast Mover", "Slow Mover"}

    fast = by_name["Fast Mover"]
    slow = by_name["Slow Mover"]
    assert fast["stock"] == 6 and fast["reorder"] >= 1  # post-sale stock vs projected demand
    assert slow["reorder"] == 0                          # ample stock, tiny demand
    # Sparse history means the average basis, never the regression.
    assert fast["method"] == "average" and slow["method"] == "average"

    # Rows are ordered worst-cover-first, and cover is a float day count.
    assert rows.index(fast) < rows.index(slow)
    assert fast["cover_days"] is not None

    # Business B sees only its own (empty) product set.
    db = _db()
    other_rows = forecast_service.recommendations(db, _business_id("Bola Mart"))
    db.close()
    assert other_rows == []


def test_forecast_page_renders_insight_rows(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    pid = _seed_product(client, "Fast Mover", "FM-1", "100.00", 10)
    _record_sale(client, pid, 4, days_ago=1)

    page = client.get("/forecast")
    assert page.status_code == 200
    assert b"Fast Mover" in page.content
    assert b"Order soon" in page.content          # highlighted shortfall section
    assert b"Suggested reorder" in page.content
    assert b"average" in page.content            # basis column
    assert b"no-history" in page.content or b"average" in page.content
