"""preserve multiple invitation attempts

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-22 16:32:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("business_invitations") as batch_op:
        batch_op.drop_constraint(
            "uq_business_invitation_business_invitee",
            type_="unique",
        )
    op.create_index(
        "uq_business_invitation_pending",
        "business_invitations",
        ["business_id", "invitee_user_id"],
        unique=True,
        sqlite_where=sa.text("status = 'pending'"),
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_business_invitation_pending",
        table_name="business_invitations",
    )
    with op.batch_alter_table("business_invitations") as batch_op:
        batch_op.create_unique_constraint(
            "uq_business_invitation_business_invitee",
            ["business_id", "invitee_user_id"],
        )
