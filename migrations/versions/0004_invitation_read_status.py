"""track whether inviters viewed acceptance notifications

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-22 16:22:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "business_invitations",
        sa.Column("inviter_read_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("business_invitations", "inviter_read_at")
