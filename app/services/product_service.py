"""Product business logic. Every function is scoped to a business id."""

from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models.category import Category
from ..models.product import Product


class ProductError(ValueError):
    """Expected product failure (duplicate sku, bad category, not found)."""


def list_products(
    db: Session,
    business_id: int,
    search: str | None = None,
    category_id: int | None = None,
) -> list[Product]:
    stmt = select(Product).where(Product.business_id == business_id)
    if search:
        stmt = stmt.where(Product.name.ilike(f"%{search.strip()}%"))
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    return list(db.scalars(stmt.order_by(Product.name)))


def get_product(db: Session, business_id: int, product_id: int) -> Product | None:
    return db.scalar(
        select(Product).where(Product.id == product_id, Product.business_id == business_id)
    )


def count_products(db: Session, business_id: int) -> int:
    return (
        db.scalar(
            select(func.count()).select_from(Product).where(Product.business_id == business_id)
        )
        or 0
    )


def count_low_stock(db: Session, business_id: int) -> int:
    """Products at or below their own threshold, including out-of-stock."""
    return (
        db.scalar(
            select(func.count())
            .select_from(Product)
            .where(
                Product.business_id == business_id,
                Product.quantity_in_stock <= Product.low_stock_threshold,
            )
        )
        or 0
    )


def create_product(
    db: Session,
    business_id: int,
    *,
    name: str,
    sku: str | None,
    description: str | None,
    category_id: int | None,
    unit_price: Decimal,
    quantity_in_stock: int,
    low_stock_threshold: int,
) -> Product:
    _ensure_sku_free(db, business_id, sku)
    _ensure_category_belongs(db, business_id, category_id)
    product = Product(
        business_id=business_id,
        name=name,
        sku=sku,
        description=description,
        category_id=category_id,
        unit_price=unit_price,
        quantity_in_stock=quantity_in_stock,
        low_stock_threshold=low_stock_threshold,
    )
    db.add(product)
    db.commit()
    return product


def update_product(
    db: Session,
    business_id: int,
    product_id: int,
    *,
    name: str,
    sku: str | None,
    description: str | None,
    category_id: int | None,
    unit_price: Decimal,
    quantity_in_stock: int,
    low_stock_threshold: int,
) -> Product:
    product = get_product(db, business_id, product_id)
    if product is None:
        raise ProductError("Product not found.")
    _ensure_sku_free(db, business_id, sku, exclude_id=product.id)
    _ensure_category_belongs(db, business_id, category_id)
    product.name = name
    product.sku = sku
    product.description = description
    product.category_id = category_id
    product.unit_price = unit_price
    product.quantity_in_stock = quantity_in_stock
    product.low_stock_threshold = low_stock_threshold
    db.commit()
    return product


def delete_product(db: Session, business_id: int, product_id: int) -> None:
    product = get_product(db, business_id, product_id)
    if product is None:
        raise ProductError("Product not found.")
    # When sale records arrive, deleting a product with sales history will be
    # refused (or soft-deleted) so reports never lose their line items.
    db.delete(product)
    db.commit()


def _ensure_sku_free(
    db: Session, business_id: int, sku: str | None, exclude_id: int | None = None
) -> None:
    if sku is None:
        return  # sku is optional; duplicates only matter when provided
    stmt = select(Product.id).where(Product.business_id == business_id, Product.sku == sku)
    if exclude_id is not None:
        stmt = stmt.where(Product.id != exclude_id)
    if db.scalar(stmt) is not None:
        raise ProductError(f"A product with SKU \"{sku}\" already exists.")


def _ensure_category_belongs(db: Session, business_id: int, category_id: int | None) -> None:
    if category_id is None:
        return
    owner = db.scalar(
        select(Category.business_id).where(Category.id == category_id)
    )
    if owner != business_id:
        # Covers both "no such category" and "category belongs to someone else".
        raise ProductError("Choose one of this business's categories.")
