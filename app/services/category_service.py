"""Category business logic. Every function is scoped to a business id.

Routes never query Category directly: they pass the active business here, and
every lookup below filters on business_id. That filter is the whole tenant
isolation story for this table.
"""

from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models.category import Category
from ..models.product import Product


class CategoryError(ValueError):
    """Expected category failure (duplicate name, category not found)."""


def list_categories(db: Session, business_id: int) -> list[Category]:
    return list(
        db.scalars(
            select(Category)
            .where(Category.business_id == business_id)
            .order_by(Category.name)
        )
    )


def list_categories_with_stats(
    db: Session,
    business_id: int,
    search: str | None = None,
    sort: str = "name_asc",
) -> list[dict]:
    """Return categories with product count and inventory valuation."""
    stmt = (
        select(
            Category,
            func.count(Product.id).label("product_count"),
            func.coalesce(func.sum(Product.quantity_in_stock * Product.unit_price), 0).label("stock_value"),
        )
        .outerjoin(Product, Product.category_id == Category.id)
        .where(Category.business_id == business_id)
        .group_by(Category.id)
    )
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(or_(Category.name.ilike(term), Category.description.ilike(term)))

    if sort == "name_desc":
        stmt = stmt.order_by(Category.name.desc())
    elif sort == "most_products":
        stmt = stmt.order_by(func.count(Product.id).desc(), Category.name.asc())
    else:
        stmt = stmt.order_by(Category.name.asc())

    rows = db.execute(stmt).all()
    return [
        {
            "category": row[0],
            "product_count": int(row[1] or 0),
            "stock_value": Decimal(row[2] or 0),
        }
        for row in rows
    ]


def category_summary(db: Session, business_id: int) -> dict:
    """KPI summary for the categories page."""
    all_rows = list_categories_with_stats(db, business_id, sort="most_products")
    total_categories = len(all_rows)
    active_categories = sum(1 for r in all_rows if r["product_count"] > 0)
    categorized_products = sum(r["product_count"] for r in all_rows)
    uncategorized_products = (
        db.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.business_id == business_id, Product.category_id.is_(None))
        )
        or 0
    )
    with_value = sorted(
        [r for r in all_rows if r["stock_value"] > 0],
        key=lambda r: r["stock_value"],
        reverse=True,
    )
    is_tie = len(with_value) >= 2 and with_value[0]["stock_value"] == with_value[1]["stock_value"]
    top = with_value[0] if with_value and not is_tie else None
    return {
        "total_categories": total_categories,
        "active_categories": active_categories,
        "categorized_products": categorized_products,
        "uncategorized_products": int(uncategorized_products),
        "top_name": top["category"].name if top else "-",
        "top_products": top["product_count"] if top else 0,
        "top_value": top["stock_value"] if top else Decimal("0.00"),
    }


def count_categories(db: Session, business_id: int) -> int:
    from sqlalchemy import func

    return (
        db.scalar(select(func.count()).select_from(Category).where(Category.business_id == business_id))
        or 0
    )


def _get_scoped(db: Session, business_id: int, category_id: int) -> Category | None:
    return db.scalar(
        select(Category).where(
            Category.id == category_id, Category.business_id == business_id
        )
    )


def get_category(db: Session, business_id: int, category_id: int) -> Category | None:
    """Fetch one category only when it belongs to the given business."""
    return _get_scoped(db, business_id, category_id)


def create_category(
    db: Session, business_id: int, name: str, description: str | None
) -> Category:
    if _name_taken(db, business_id, name):
        raise CategoryError(f"A category named \"{name}\" already exists.")
    category = Category(business_id=business_id, name=name, description=description)
    db.add(category)
    db.commit()
    return category


def update_category(
    db: Session, business_id: int, category_id: int, name: str, description: str | None
) -> Category:
    category = _get_scoped(db, business_id, category_id)
    if category is None:
        raise CategoryError("Category not found.")
    if _name_taken(db, business_id, name, exclude_id=category.id):
        raise CategoryError(f"A category named \"{name}\" already exists.")
    category.name = name
    category.description = description
    db.commit()
    return category


def delete_category(db: Session, business_id: int, category_id: int) -> None:
    category = _get_scoped(db, business_id, category_id)
    if category is None:
        raise CategoryError("Category not found.")
    if _products_in_use(db, category_id):
        raise CategoryError("This category still has products. Move or reassign them first.")
    db.delete(category)
    db.commit()


def _products_in_use(db: Session, category_id: int) -> bool:
    from sqlalchemy import func

    from ..models.product import Product

    return (
        db.scalar(
            select(func.count())
            .select_from(Product)
            .where(Product.category_id == category_id)
        )
        or 0
    ) > 0


def _name_taken(
    db: Session, business_id: int, name: str, exclude_id: int | None = None
) -> bool:
    stmt = select(Category.id).where(
        Category.business_id == business_id, Category.name == name
    )
    if exclude_id is not None:
        stmt = stmt.where(Category.id != exclude_id)
    return db.scalar(stmt) is not None
