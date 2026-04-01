"""observed-first assets and links

Revision ID: e6c4d9a7b221
Revises: d4f7a2b9c011
Create Date: 2026-03-15 17:40:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "e6c4d9a7b221"
down_revision: Union[str, None] = "d4f7a2b9c011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "xdr_observed_asset" not in existing_tables:
        op.create_table(
            "xdr_observed_asset",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("environment", sa.String(length=20), server_default="prod", nullable=False),
            sa.Column("tenant", sa.String(length=50), nullable=True),
            sa.Column("fingerprint_key", sa.String(length=512), nullable=False),
            sa.Column("fingerprint_type", sa.String(length=50), nullable=False),
            sa.Column("primary_ip", sa.String(length=45), nullable=True),
            sa.Column("secondary_ip", sa.String(length=45), nullable=True),
            sa.Column("mac_address", sa.String(length=32), nullable=True),
            sa.Column("hostname", sa.String(length=255), nullable=True),
            sa.Column("fqdn", sa.String(length=255), nullable=True),
            sa.Column("site", sa.String(length=100), nullable=True),
            sa.Column("segment", sa.String(length=100), nullable=True),
            sa.Column("classification_basis", sa.String(length=50), nullable=True),
            sa.Column("first_seen", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("last_seen", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("signals_seen", sa.Integer(), server_default="0", nullable=False),
            sa.Column("source_types", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("environment", "fingerprint_key", name="uq_observed_asset_env_fingerprint"),
        )
        op.create_index(op.f("ix_xdr_observed_asset_id"), "xdr_observed_asset", ["id"], unique=False)
        op.create_index(op.f("ix_xdr_observed_asset_environment"), "xdr_observed_asset", ["environment"], unique=False)
        op.create_index(op.f("ix_xdr_observed_asset_tenant"), "xdr_observed_asset", ["tenant"], unique=False)
        op.create_index(
            op.f("ix_xdr_observed_asset_fingerprint_key"),
            "xdr_observed_asset",
            ["fingerprint_key"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_observed_asset_fingerprint_type"),
            "xdr_observed_asset",
            ["fingerprint_type"],
            unique=False,
        )
        op.create_index(op.f("ix_xdr_observed_asset_primary_ip"), "xdr_observed_asset", ["primary_ip"], unique=False)
        op.create_index(op.f("ix_xdr_observed_asset_secondary_ip"), "xdr_observed_asset", ["secondary_ip"], unique=False)
        op.create_index(op.f("ix_xdr_observed_asset_mac_address"), "xdr_observed_asset", ["mac_address"], unique=False)
        op.create_index(op.f("ix_xdr_observed_asset_hostname"), "xdr_observed_asset", ["hostname"], unique=False)
        op.create_index(op.f("ix_xdr_observed_asset_fqdn"), "xdr_observed_asset", ["fqdn"], unique=False)
        op.create_index(op.f("ix_xdr_observed_asset_site"), "xdr_observed_asset", ["site"], unique=False)
        op.create_index(op.f("ix_xdr_observed_asset_segment"), "xdr_observed_asset", ["segment"], unique=False)
        op.create_index(
            op.f("ix_xdr_observed_asset_classification_basis"),
            "xdr_observed_asset",
            ["classification_basis"],
            unique=False,
        )
        op.create_index(op.f("ix_xdr_observed_asset_first_seen"), "xdr_observed_asset", ["first_seen"], unique=False)
        op.create_index(op.f("ix_xdr_observed_asset_last_seen"), "xdr_observed_asset", ["last_seen"], unique=False)

    if "xdr_observed_asset_link" not in existing_tables:
        op.create_table(
            "xdr_observed_asset_link",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("observed_asset_id", sa.Integer(), nullable=False),
            sa.Column("asset_id", sa.Integer(), nullable=False),
            sa.Column("match_type", sa.String(length=50), server_default="heuristic", nullable=False),
            sa.Column("confidence_score", sa.Integer(), server_default="0", nullable=False),
            sa.Column("is_primary", sa.Boolean(), server_default="true", nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
            sa.Column("first_seen", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("last_seen", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.ForeignKeyConstraint(["asset_id"], ["xdr_asset.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["observed_asset_id"], ["xdr_observed_asset.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("observed_asset_id", "asset_id", name="uq_observed_asset_link_pair"),
        )
        op.create_index(op.f("ix_xdr_observed_asset_link_id"), "xdr_observed_asset_link", ["id"], unique=False)
        op.create_index(
            op.f("ix_xdr_observed_asset_link_observed_asset_id"),
            "xdr_observed_asset_link",
            ["observed_asset_id"],
            unique=False,
        )
        op.create_index(op.f("ix_xdr_observed_asset_link_asset_id"), "xdr_observed_asset_link", ["asset_id"], unique=False)
        op.create_index(
            op.f("ix_xdr_observed_asset_link_match_type"),
            "xdr_observed_asset_link",
            ["match_type"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "xdr_observed_asset_link" in existing_tables:
        op.drop_index(op.f("ix_xdr_observed_asset_link_match_type"), table_name="xdr_observed_asset_link")
        op.drop_index(op.f("ix_xdr_observed_asset_link_asset_id"), table_name="xdr_observed_asset_link")
        op.drop_index(op.f("ix_xdr_observed_asset_link_observed_asset_id"), table_name="xdr_observed_asset_link")
        op.drop_index(op.f("ix_xdr_observed_asset_link_id"), table_name="xdr_observed_asset_link")
        op.drop_table("xdr_observed_asset_link")

    if "xdr_observed_asset" in existing_tables:
        op.drop_index(op.f("ix_xdr_observed_asset_last_seen"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_first_seen"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_classification_basis"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_segment"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_site"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_fqdn"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_hostname"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_mac_address"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_secondary_ip"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_primary_ip"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_fingerprint_type"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_fingerprint_key"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_tenant"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_environment"), table_name="xdr_observed_asset")
        op.drop_index(op.f("ix_xdr_observed_asset_id"), table_name="xdr_observed_asset")
        op.drop_table("xdr_observed_asset")
