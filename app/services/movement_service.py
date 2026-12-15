"""Stock movement ledger.

`record_movement` never commits: it joins the caller's transaction so a stock
change and its audit trail commit together or not at all.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.movement import StockMovement

VALID_REASONS = {"initial", "sale", "restock", "adjustment"}


def record_movement(
    db: Session,
    *,
    business_id: int,
    product_id: int,
    quantity_delta: int,
    reason: str,
    reference_id: int | None = None,
) -> StockMovement:
    if reason not in VALID_REASONS:
        raise ValueError(f"Unknown movement reason: {reason}")
    movement = StockMovement(
        business_id=business_id,
        product_id=product_id,
        quantity_delta=quantity_delta,
        reason=reason,
        reference_id=reference_id,
    )
    db.add(movement)
    return movement


def list_recent(db: Session, business_id: int, limit: int = 100) -> list[StockMovement]:
    return list(
        db.scalars(
            select(StockMovement)
            .where(StockMovement.business_id == business_id)
            .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
            .limit(limit)
        )
    )
