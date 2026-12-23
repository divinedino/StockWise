"""Phase 3 tests: analytics queries and the reports page."""

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.database import SessionLocal
from app.models import Business, Product, Sale
from app.services import report_service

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


def _seed_and_sell(client, prefix, price, stock, sold):
    """Create one product via the UI, then sell `sold` units of it."""
    client.post(
        "/products",
        data={
            "name": f"{prefix} Item", "sku": f"{prefix}-1", "description": "",
            "category_id": "", "unit_price": price,
            "quantity_in_stock": str(stock + sold), "low_stock_threshold": "2",
        },
    )
    db = _db()
    try:
        pid = db.scalar(select(Product.id).where(Product.sku == f"{prefix}-1"))
    finally:
        db.close()
    client.post(
        "/sales/new",
        data={"product_id": [str(pid)], "quantity": [str(sold)]},
        follow_redirects=False,
    )


def _backdate_oldest_sale(days):
    db = _db()
    try:
        sale = db.scalars(select(Sale).order_by(Sale.id)).first()
        sale.created_at = datetime.now() - timedelta(days=days)
        db.commit()
    finally:
        db.close()


def test_reports_page_requires_authentication(client):
    response = client.get("/reports", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_daily_revenue_and_top_products_numbers(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    _seed_and_sell(client, "AA", "100.00", 10, 3)   # revenue 300.00
    _seed_and_sell(client, "BB", "250.00", 10, 2)   # revenue 500.00
    _backdate_oldest_sale(3)  # spread the two sales across days

    business_id = _business_id("Ada Stores")
    db = _db()

    daily = report_service.daily_revenue(db, business_id)
    assert sum(count for _, _, count in daily) == 2
    assert sum((revenue for _, revenue, _ in daily), Decimal("0")) == Decimal("800.00")
    assert len({day for day, _, _ in daily}) == 2

    top = report_service.top_products(db, business_id)
    assert [row[0] for row in top] == ["BB Item", "AA Item"]  # ordered by revenue desc
    assert top[0][1] == 2 and top[0][2] == Decimal("500.00")

    categories = report_service.revenue_by_category(db, business_id)
    assert categories == [("Uncategorised", Decimal("800.00"))]

    revenue_chart = report_service.revenue_trend_chart(db, business_id)
    assert '"x"' in revenue_chart and '"y"' in revenue_chart
    db.close()


def test_revenue_by_category_uses_postgres_safe_grouping():
    class Result:
        def all(self):
            return [(None, Decimal("12.50"))]

    class CaptureSession:
        def execute(self, statement):
            self.statement = statement
            return Result()

    db = CaptureSession()
    categories = report_service.revenue_by_category(db, business_id=1)
    sql = str(db.statement.compile(dialect=postgresql.dialect()))

    assert categories == [("Uncategorised", Decimal("12.50"))]
    assert "GROUP BY categories.name" in sql
    assert "coalesce(categories.name" not in sql.lower()


def test_charts_embed_serialized_figures(client):
    _register(client, REGISTER_A)
    _login(client, REGISTER_A)
    _seed_and_sell(client, "AA", "100.00", 10, 1)

    page = client.get("/reports")
    assert page.status_code == 200
    assert b'id="revenue-trend"' in page.content
    assert b'id="top-products"' in page.content
    assert b'id="category-revenue"' in page.content
    assert b"Plotly.newPlot" in page.content
    assert b"/static/js/plotly.min.js" in page.content
    assert b"AA Item" in page.content  # table row for the sold product


def test_reports_are_tenant_scoped(client):
    _register(client, REGISTER_A)
    _register(client, REGISTER_B)
    _login(client, REGISTER_A)
    _seed_and_sell(client, "AA", "100.00", 10, 2)

    _login(client, REGISTER_B)
    page = client.get("/reports").content
    assert b"AA Item" not in page
    assert b"nothing to rank" in page

    db = _db()
    assert report_service.top_products(db, _business_id("Ada Stores"))[0][0] == "AA Item"
    assert report_service.top_products(db, _business_id("Bola Mart")) == []
    db.close()


def _register(client, payload):
    client.post("/register", data=payload)


def _login(client, payload):
    client.post("/login", data={"email": payload["email"], "password": payload["password"]})
