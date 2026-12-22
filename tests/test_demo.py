from decimal import Decimal

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import BusinessInvitation, Membership, Product, Sale, StockMovement, User


def test_demo_store_is_isolated_and_resets_on_each_start(client):
    client.get("/")
    registered = client.post(
        "/register",
        data={
            "full_name": "Ada Okafor",
            "email": "ada@example.com",
            "business_name": "Ada Stores",
            "password": "correct-horse-1",
            "password_confirm": "correct-horse-1",
        },
        follow_redirects=False,
    )
    assert registered.status_code == 303, registered.text

    db = SessionLocal()
    try:
        real_user = db.scalar(select(User).where(User.email == "ada@example.com"))
        real_membership = db.scalar(
            select(Membership).where(Membership.user_id == real_user.id)
        )
        real_business_id = real_membership.business_id
        db.add(
            Product(
                business_id=real_business_id,
                name="Real stock",
                sku="REAL-1",
                unit_price=Decimal("10.00"),
                quantity_in_stock=4,
                low_stock_threshold=1,
            )
        )
        db.commit()
    finally:
        db.close()

    response = client.post("/demo", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/dashboard"
    dashboard = client.get("/dashboard")
    assert b"StockWise Demo Store" in dashboard.content
    assert b"Demo workspace." in dashboard.content
    forecast_page = client.get("/forecast")
    assert forecast_page.status_code == 200
    assert b"Notebook" in forecast_page.content
    assert b"Medium confidence" in forecast_page.content

    db = SessionLocal()
    try:
        demo_user = db.scalar(select(User).where(User.email == "demo@stockwise.invalid"))
        demo_membership = db.scalar(
            select(Membership).where(Membership.user_id == demo_user.id)
        )
        demo_business_id = demo_membership.business_id
        assert demo_business_id != real_business_id
        assert db.scalar(
            select(func.count()).select_from(Sale).where(Sale.business_id == demo_business_id)
        ) == 25
        products = list(
            db.scalars(select(Product).where(Product.business_id == demo_business_id))
        )
        assert {product.name for product in products} == {"Notebook", "Olive Oil", "Coffee Beans"}
        for product in products:
            movement_total = db.scalar(
                select(func.sum(StockMovement.quantity_delta)).where(
                    StockMovement.business_id == demo_business_id,
                    StockMovement.product_id == product.id,
                )
            )
            assert movement_total == product.quantity_in_stock
        assert db.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.business_id == real_business_id, Product.name == "Real stock")
        ) == 1

        db.add(
            Product(
                business_id=demo_business_id,
                name="Temporary demo item",
                unit_price=Decimal("1.00"),
                quantity_in_stock=1,
                low_stock_threshold=0,
            )
        )
        db.commit()
    finally:
        db.close()

    invite = client.post(
        "/members/add",
        data={"email": "ada@example.com", "role": "staff"},
        follow_redirects=False,
    )
    assert invite.status_code == 303
    db = SessionLocal()
    try:
        assert db.scalar(
            select(func.count())
            .select_from(BusinessInvitation)
            .where(BusinessInvitation.business_id == demo_business_id)
        ) == 0
    finally:
        db.close()

    client.post("/logout")
    client.get("/")
    assert client.post("/demo", follow_redirects=False).status_code == 303
    client.get("/dashboard")

    db = SessionLocal()
    try:
        demo_user = db.scalar(select(User).where(User.email == "demo@stockwise.invalid"))
        demo_membership = db.scalar(
            select(Membership).where(Membership.user_id == demo_user.id)
        )
        assert db.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.business_id == demo_membership.business_id)
        ) == 3
        assert db.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.business_id == real_business_id, Product.name == "Real stock")
        ) == 1
    finally:
        db.close()

    client.post("/logout")
    client.get("/login")
    login = client.post(
        "/login",
        data={"email": "ada@example.com", "password": "correct-horse-1"},
        follow_redirects=False,
    )
    assert login.status_code == 303
    assert login.headers["location"] == "/dashboard"
