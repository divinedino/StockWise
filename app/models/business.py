from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


class Business(Base):
    """A tenant. Every inventory row in later phases carries this table's id."""

    __tablename__ = "businesses"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # NGN now; per-business currency keeps international expansion possible.
    currency: Mapped[str] = mapped_column(String(3), default="NGN", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    memberships = relationship("Membership", back_populates="business", cascade="all, delete-orphan")
