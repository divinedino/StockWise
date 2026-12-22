"""Create and reset the isolated sample workspace used by the public demo."""

import secrets
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..models.business import Business
from ..models.business_invitation import BusinessInvitation
from ..models.category import Category
from ..models.membership import Membership
from ..models.movement import StockMovement
from ..models.product import Product
from ..models.sale import Sale, SaleItem
from ..models.user import User
from ..security import hash_password

DEMO_EMAIL = "demo@stockwise.invalid"
DEMO_BUSINESS_NAME = "StockWise Demo Store"

_PRODUCT_SPECS = (
    {
        "key": "notebook",
        "name": "Notebook",
        "sku": "NB-001",
        "category": "Stationery",
        "price": Decimal("200.00"),
        "stock": 12,
        "threshold": 15,
        "interval": 2,
    },
    {
        "key": "olive_oil",
        "name": "Olive Oil",
        "sku": "OIL-001",
        "category": "Pantry",
        "price": Decimal("1200.00"),
        "stock": 7,
        "threshold": 10,
        "interval": 3,
    },
    {
        "key": "coffee_beans",
        "name": "Coffee Beans",
        "sku": "COF-005",
        "category": "Beverages",
        "price": Decimal("6500.00"),
        "stock": 18,
        "threshold": 6,
        "interval": 4,
    },
)


def reset_demo_store(db: Session) -> tuple[User, Business]:
    """Restore the dedicated demo tenant to its sample state and return it."""
    try:
        user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if user is None:
            user = User(
                email=DEMO_EMAIL,
                full_name="Demo Visitor",
                hashed_password=hash_password(secrets.token_urlsafe(32)),
            )
            db.add(user)
            db.flush()
        else:
            user.full_name = "Demo Visitor"
            user.is_active = True

        membership = db.scalar(
            select(Membership)
            .where(Membership.user_id == user.id)
            .order_by(Membership.id)
            .limit(1)
        )
        if membership is None:
            business = Business(name=DEMO_BUSINESS_NAME, currency="NGN")
            db.add(business)
            db.flush()
            membership = Membership(user_id=user.id, business_id=business.id, role="owner")
            db.add(membership)
            db.flush()
        else:
            business = db.get(Business, membership.business_id)
            if business is None:
                raise RuntimeError("Demo membership points to a missing business.")
            business.name = DEMO_BUSINESS_NAME
            business.currency = "NGN"
            membership.role = "owner"

        db.execute(delete(BusinessInvitation).where(BusinessInvitation.business_id == business.id))
        sale_ids = select(Sale.id).where(Sale.business_id == business.id)
        db.execute(delete(SaleItem).where(SaleItem.sale_id.in_(sale_ids)))
        db.execute(delete(StockMovement).where(StockMovement.business_id == business.id))
        db.execute(delete(Sale).where(Sale.business_id == business.id))
        db.execute(delete(Product).where(Product.business_id == business.id))
        db.execute(delete(Category).where(Category.business_id == business.id))

        categories = {
            name: Category(business_id=business.id, name=name)
            for name in ("Stationery", "Pantry", "Beverages")
        }
        db.add_all(categories.values())
        db.flush()

        products = {}
        total_sold = {spec["key"]: 0 for spec in _PRODUCT_SPECS}
        sale_plan = []
        now = datetime.now()
        for days_ago in range(22):
            for spec in _PRODUCT_SPECS:
                if days_ago % spec["interval"] == 0:
                    quantity = 1 + (days_ago % 3 == 0)
                    total_sold[spec["key"]] += quantity
                    sale_plan.append((days_ago, spec, quantity))

        for spec in _PRODUCT_SPECS:
            product = Product(
                business_id=business.id,
                category_id=categories[spec["category"]].id,
                sku=spec["sku"],
                name=spec["name"],
                unit_price=spec["price"],
                quantity_in_stock=spec["stock"],
                low_stock_threshold=spec["threshold"],
            )
            db.add(product)
            products[spec["key"]] = product
        db.flush()

        for spec_key, product in products.items():
            db.add(
                StockMovement(
                    business_id=business.id,
                    product_id=product.id,
                    reason="initial",
                    quantity_delta=product.quantity_in_stock + total_sold[spec_key],
                )
            )

        for days_ago, spec, quantity in sale_plan:
            product = products[spec["key"]]
            sold_at = now - timedelta(days=days_ago)
            line_total = product.unit_price * quantity
            sale = Sale(
                business_id=business.id,
                total_amount=line_total,
                created_at=sold_at,
            )
            db.add(sale)
            db.flush()
            db.add(
                SaleItem(
                    sale_id=sale.id,
                    product_id=product.id,
                    quantity=quantity,
                    unit_price=product.unit_price,
                    line_total=line_total,
                )
            )
            db.add(
                StockMovement(
                    business_id=business.id,
                    product_id=product.id,
                    reason="sale",
                    quantity_delta=-quantity,
                    reference_id=sale.id,
                    created_at=sold_at,
                )
            )

        db.commit()
        return user, business
    except SQLAlchemyError:
        db.rollback()
        raise
