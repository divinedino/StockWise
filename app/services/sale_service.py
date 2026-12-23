"""Sale recording. Stock deduction happens in the sale's own transaction.

Rules enforced here, not in routes:
- every line references a product of this business;
- quantities are positive;
- stock is sufficient for the whole sale;
- the sale row, its items, and all stock deductions commit together or not at all.
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models.product import Product
from ..models.sale import Sale, SaleItem
from ..services import movement_service


class SaleError(ValueError):
    """Expected sale failure (empty sale, unknown product, insufficient stock)."""


def record_sale(
    db: Session, business_id: int, lines: list[tuple[int, int]]
) -> Sale:
    """Record a sale and deduct stock atomically.

    `lines` is a list of (product_id, quantity) pairs as submitted by the form.
    """
    if not lines:
        raise SaleError("Add at least one product with a quantity.")

    # Collapse duplicate product rows before validating stock.
    merged: dict[int, int] = {}
    for product_id, quantity in lines:
        if quantity <= 0:
            raise SaleError("Quantities must be at least 1.")
        merged[product_id] = merged.get(product_id, 0) + quantity

    products = {
        p.id: p
        for p in db.scalars(
            select(Product).where(Product.business_id == business_id, Product.id.in_(merged))
        )
    }
    for product_id in merged:
        if product_id not in products:
            raise SaleError("One of the selected products is not available.")

    for product in products.values():
        needed = merged[product.id]
        if product.quantity_in_stock < needed:
            raise SaleError(
                f"Not enough stock for \"{product.name}\": "
                f"{product.quantity_in_stock} available, {needed} requested."
            )

    total = Decimal("0.00")
    sale = Sale(business_id=business_id, total_amount=Decimal("0.00"))
    db.add(sale)
    db.flush()  # sale.id must exist before items reference it

    for product_id, quantity in merged.items():
        product = products[product_id]
        line_total = (product.unit_price * quantity).quantize(Decimal("0.01"))
        db.add(
            SaleItem(
                sale_id=sale.id,
                product_id=product_id,
                quantity=quantity,
                unit_price=product.unit_price,
                line_total=line_total,
            )
        )
        product.quantity_in_stock -= quantity
        movement_service.record_movement(
            db,
            business_id=business_id,
            product_id=product_id,
            quantity_delta=-quantity,
            reason="sale",
            reference_id=sale.id,
        )
        total += line_total

    sale.total_amount = total
    db.commit()
    return sale


def list_sales(db: Session, business_id: int, limit: int = 50) -> list[Sale]:
    stmt = (
        select(Sale)
        .where(Sale.business_id == business_id)
        .order_by(Sale.created_at.desc(), Sale.id.desc())
        .limit(limit)
    )
    sales = list(db.scalars(stmt))
    return sales


def get_sale(db: Session, business_id: int, sale_id: int) -> Sale | None:
    return db.scalar(
        select(Sale).where(Sale.id == sale_id, Sale.business_id == business_id)
    )


def sales_on_date_count(db: Session, business_id: int, target_date) -> int:
    start = datetime.combine(target_date, time.min)
    end = start + timedelta(days=1)
    return (
        db.scalar(
            select(func.count())
            .select_from(Sale)
            .where(
                Sale.business_id == business_id,
                Sale.created_at >= start,
                Sale.created_at < end,
            )
        )
        or 0
    )


def revenue_on_date(db: Session, business_id: int, target_date) -> Decimal:
    start = datetime.combine(target_date, time.min)
    end = start + timedelta(days=1)
    return (
        db.scalar(
            select(func.coalesce(func.sum(Sale.total_amount), 0))
            .where(
                Sale.business_id == business_id,
                Sale.created_at >= start,
                Sale.created_at < end,
            )
        )
        or Decimal("0.00")
    )


def sales_today_count(db: Session, business_id: int) -> int:
    return sales_on_date_count(db, business_id, date.today())


def revenue_today(db: Session, business_id: int) -> Decimal:
    return revenue_on_date(db, business_id, date.today())
