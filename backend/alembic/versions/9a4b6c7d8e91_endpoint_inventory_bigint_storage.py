"""Widen endpoint inventory storage fields to bigint.

Revision ID: 9a4b6c7d8e91
Revises: f1a8d9c3b722
Create Date: 2026-03-17 22:30:00.000000
"""

from alembic import op


revision = "9a4b6c7d8e91"
down_revision = "f1a8d9c3b722"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE xdr_asset_inventory_endpoint
        ALTER COLUMN storage_total TYPE BIGINT USING storage_total::bigint
        """
    )
    op.execute(
        """
        ALTER TABLE xdr_asset_inventory_endpoint
        ALTER COLUMN storage_free TYPE BIGINT USING storage_free::bigint
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE xdr_asset_inventory_endpoint
        ALTER COLUMN storage_total TYPE INTEGER USING storage_total::integer
        """
    )
    op.execute(
        """
        ALTER TABLE xdr_asset_inventory_endpoint
        ALTER COLUMN storage_free TYPE INTEGER USING storage_free::integer
        """
    )
