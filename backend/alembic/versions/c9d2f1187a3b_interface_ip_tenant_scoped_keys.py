"""tenant-scoped keys for asset interfaces and interface ips

Revision ID: c9d2f1187a3b
Revises: b7f9e12c4d10
Create Date: 2026-03-15 00:40:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c9d2f1187a3b"
down_revision: Union[str, None] = "b7f9e12c4d10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("xdr_asset_interface", sa.Column("tenant", sa.String(length=50), nullable=True))
    op.add_column("xdr_asset_interface_ip", sa.Column("tenant", sa.String(length=50), nullable=True))

    op.execute(
        """
        UPDATE xdr_asset_interface ai
        SET tenant = a.tenant
        FROM xdr_asset a
        WHERE a.id = ai.asset_id AND ai.tenant IS NULL
        """
    )
    op.execute(
        """
        UPDATE xdr_asset_interface_ip aip
        SET tenant = ai.tenant
        FROM xdr_asset_interface ai
        WHERE ai.id = aip.interface_id AND aip.tenant IS NULL
        """
    )
    # Defensive fallback to avoid NOT NULL migration failures on orphan rows.
    op.execute("UPDATE xdr_asset_interface SET tenant = 'unknown' WHERE tenant IS NULL")
    op.execute("UPDATE xdr_asset_interface_ip SET tenant = 'unknown' WHERE tenant IS NULL")

    op.alter_column("xdr_asset_interface", "tenant", existing_type=sa.String(length=50), nullable=False)
    op.alter_column("xdr_asset_interface_ip", "tenant", existing_type=sa.String(length=50), nullable=False)

    op.drop_index("ix_xdr_asset_interface_glpi_id", table_name="xdr_asset_interface")
    op.drop_index("ix_xdr_asset_interface_ip_glpi_id", table_name="xdr_asset_interface_ip")

    op.create_index("ix_xdr_asset_interface_glpi_id", "xdr_asset_interface", ["glpi_id"], unique=False)
    op.create_index("ix_xdr_asset_interface_ip_glpi_id", "xdr_asset_interface_ip", ["glpi_id"], unique=False)
    op.create_index("ix_xdr_asset_interface_tenant", "xdr_asset_interface", ["tenant"], unique=False)
    op.create_index("ix_xdr_asset_interface_ip_tenant", "xdr_asset_interface_ip", ["tenant"], unique=False)

    op.create_unique_constraint(
        "uq_asset_interface_tenant_glpi",
        "xdr_asset_interface",
        ["tenant", "glpi_id"],
    )
    op.create_unique_constraint(
        "uq_asset_interface_ip_tenant_glpi",
        "xdr_asset_interface_ip",
        ["tenant", "glpi_id"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_asset_interface_ip_tenant_glpi", "xdr_asset_interface_ip", type_="unique")
    op.drop_constraint("uq_asset_interface_tenant_glpi", "xdr_asset_interface", type_="unique")

    op.drop_index("ix_xdr_asset_interface_ip_tenant", table_name="xdr_asset_interface_ip")
    op.drop_index("ix_xdr_asset_interface_tenant", table_name="xdr_asset_interface")
    op.drop_index("ix_xdr_asset_interface_ip_glpi_id", table_name="xdr_asset_interface_ip")
    op.drop_index("ix_xdr_asset_interface_glpi_id", table_name="xdr_asset_interface")

    op.create_index("ix_xdr_asset_interface_glpi_id", "xdr_asset_interface", ["glpi_id"], unique=True)
    op.create_index("ix_xdr_asset_interface_ip_glpi_id", "xdr_asset_interface_ip", ["glpi_id"], unique=True)

    op.drop_column("xdr_asset_interface_ip", "tenant")
    op.drop_column("xdr_asset_interface", "tenant")
