from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


class Membership(Base):
    """Links a user to a business with a role. The anchor for tenant isolation."""

    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "business_id", name="uq_membership_user_business"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), default="owner", nullable=False)

    user = relationship("User", back_populates="memberships")
    business = relationship("Business", back_populates="memberships")
