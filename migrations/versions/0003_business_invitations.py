"""add business invitations

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-22 14:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "business_invitations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("business_id", sa.Integer(), nullable=False),
        sa.Column("inviter_user_id", sa.Integer(), nullable=False),
        sa.Column("invitee_user_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'declined')",
            name="ck_business_invitation_status",
        ),
        sa.ForeignKeyConstraint(["business_id"], ["businesses.id"]),
        sa.ForeignKeyConstraint(["invitee_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["inviter_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "business_id",
            "invitee_user_id",
            name="uq_business_invitation_business_invitee",
        ),
    )
    op.create_index(
        "ix_business_invitations_business_id",
        "business_invitations",
        ["business_id"],
    )
    op.create_index(
        "ix_business_invitations_invitee_user_id",
        "business_invitations",
        ["invitee_user_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_business_invitations_invitee_user_id",
        table_name="business_invitations",
    )
    op.drop_index(
        "ix_business_invitations_business_id",
        table_name="business_invitations",
    )
    op.drop_table("business_invitations")
