"""Migration tests: upgrade builds the full schema, downgrade reverses it.

Runs Alembic in-process against a throwaway SQLite file so the assertions
cover exactly what `python -m app.migrate upgrade` will do for a new install.
"""

import os
import tempfile
from pathlib import Path

import sqlalchemy

PROJECT_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_TABLES = {
    "users",
    "businesses",
    "memberships",
    "business_invitations",
    "categories",
    "products",
    "sales",
    "sale_items",
    "stock_movements",
}


def _fresh_database(monkeypatch) -> str:
    tmp = tempfile.mkdtemp(prefix="stockwise-migration-")
    url = f"sqlite:///{tmp.replace(os.sep, '/')}/migrate.db"
    monkeypatch.setenv("STOCKWISE_DATABASE_URL", url)
    return url


def test_upgrade_creates_full_schema(monkeypatch):
    from app.migrate import main

    url = _fresh_database(monkeypatch)
    assert main(["upgrade"]) == 0

    inspector = sqlalchemy.inspect(sqlalchemy.create_engine(url))
    tables = set(inspector.get_table_names())

    assert EXPECTED_TABLES <= tables
    assert "alembic_version" in tables  # bookkeeping table present too
    # Nothing beyond metadata plus alembic's own table was created.
    assert tables == EXPECTED_TABLES | {"alembic_version"}

    products_columns = {col["name"] for col in inspector.get_columns("products")}
    for column in (
        "business_id", "category_id", "sku", "unit_price",
        "quantity_in_stock", "low_stock_threshold",
    ):
        assert column in products_columns

    invitation_columns = {
        col["name"] for col in inspector.get_columns("business_invitations")
    }
    assert "inviter_read_at" in invitation_columns
    invitation_indexes = inspector.get_indexes("business_invitations")
    assert any(
        index["name"] == "uq_business_invitation_pending" and index["unique"]
        for index in invitation_indexes
    )


def test_downgrade_to_base_reverses_schema(monkeypatch):
    from alembic import command

    from app.migrate import _config

    url = _fresh_database(monkeypatch)
    command.upgrade(_config(), "head")

    inspector = sqlalchemy.inspect(sqlalchemy.create_engine(url))
    assert EXPECTED_TABLES <= set(inspector.get_table_names())

    command.downgrade(_config(), "base")
    inspector = sqlalchemy.inspect(sqlalchemy.create_engine(url))
    assert set(inspector.get_table_names()) == {"alembic_version"}
