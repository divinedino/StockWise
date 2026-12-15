from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


class StockMovement(Base):
    """One change to one product's stock, tenant-scoped.

    Quantity deltas are signed: sales record negative deltas, restocks and
    corrections positive ones. Every code path that changes quantity_in_stock
    must also write a movement row inside the same transaction.
    """

    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(
        ForeignKey("businesses.id"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    # 'initial' | 'sale' | 'restock' | 'adjustment'
    reason: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity_delta: Mapped[int] = mapped_column(nullable=False)
    # Points at the causing row when there is one (e.g. the sale's id).
    reference_id: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    business = relationship("Business")
    product = relationship("Product", back_populates="movements")
