"""Category business logic. Every function is scoped to a business id.

Routes never query Category directly: they pass the active business here, and
every lookup below filters on business_id. That filter is the whole tenant
isolation story for this table.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.category import Category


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
    # When products arrive, this guard will block deleting a category in use
    # instead of orphaning or silently reassigning products.
    db.delete(category)
    db.commit()


def _name_taken(
    db: Session, business_id: int, name: str, exclude_id: int | None = None
) -> bool:
    stmt = select(Category.id).where(
        Category.business_id == business_id, Category.name == name
    )
    if exclude_id is not None:
        stmt = stmt.where(Category.id != exclude_id)
    return db.scalar(stmt) is not None
