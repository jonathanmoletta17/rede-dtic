"""observation context map and classification basis

Revision ID: d4f7a2b9c011
Revises: a81c58a1f9db
Create Date: 2026-03-15 15:40:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "d4f7a2b9c011"
down_revision: Union[str, None] = "a81c58a1f9db"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "xdr_observation_context_map",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("environment", sa.String(length=20), server_default="prod", nullable=False),
        sa.Column("tenant", sa.String(length=50), nullable=True),
        sa.Column("match_type", sa.String(length=32), nullable=False),
        sa.Column("match_value", sa.String(length=255), nullable=False),
        sa.Column("site", sa.String(length=100), nullable=True),
        sa.Column("segment", sa.String(length=100), nullable=True),
        sa.Column("priority", sa.Integer(), server_default="100", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "match_type in ('sensor_id', 'source_system', 'cidr')",
            name="ck_observation_context_map_match_type",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "environment",
            "tenant",
            "match_type",
            "match_value",
            "priority",
            name="uq_observation_context_map_rule",
        ),
    )
    op.create_index(
        op.f("ix_xdr_observation_context_map_environment"),
        "xdr_observation_context_map",
        ["environment"],
        unique=False,
    )
    op.create_index(op.f("ix_xdr_observation_context_map_id"), "xdr_observation_context_map", ["id"], unique=False)
    op.create_index(
        op.f("ix_xdr_observation_context_map_is_active"),
        "xdr_observation_context_map",
        ["is_active"],
        unique=False,
    )
    op.create_index(
        op.f("ix_xdr_observation_context_map_match_type"),
        "xdr_observation_context_map",
        ["match_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_xdr_observation_context_map_match_value"),
        "xdr_observation_context_map",
        ["match_value"],
        unique=False,
    )
    op.create_index(
        op.f("ix_xdr_observation_context_map_priority"),
        "xdr_observation_context_map",
        ["priority"],
        unique=False,
    )
    op.create_index(
        op.f("ix_xdr_observation_context_map_segment"),
        "xdr_observation_context_map",
        ["segment"],
        unique=False,
    )
    op.create_index(
        op.f("ix_xdr_observation_context_map_tenant"),
        "xdr_observation_context_map",
        ["tenant"],
        unique=False,
    )

    op.add_column(
        "xdr_asset_observation",
        sa.Column("classification_basis", sa.String(length=50), nullable=True),
    )
    op.add_column(
        "xdr_asset_observation",
        sa.Column("context_rule_id", sa.Integer(), nullable=True),
    )
    op.create_index(
        op.f("ix_xdr_asset_observation_classification_basis"),
        "xdr_asset_observation",
        ["classification_basis"],
        unique=False,
    )
    op.create_index(
        op.f("ix_xdr_asset_observation_context_rule_id"),
        "xdr_asset_observation",
        ["context_rule_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_xdr_asset_observation_context_rule_id",
        "xdr_asset_observation",
        "xdr_observation_context_map",
        ["context_rule_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_xdr_asset_observation_context_rule_id", "xdr_asset_observation", type_="foreignkey")
    op.drop_index(op.f("ix_xdr_asset_observation_context_rule_id"), table_name="xdr_asset_observation")
    op.drop_index(op.f("ix_xdr_asset_observation_classification_basis"), table_name="xdr_asset_observation")
    op.drop_column("xdr_asset_observation", "context_rule_id")
    op.drop_column("xdr_asset_observation", "classification_basis")

    op.drop_index(op.f("ix_xdr_observation_context_map_tenant"), table_name="xdr_observation_context_map")
    op.drop_index(op.f("ix_xdr_observation_context_map_segment"), table_name="xdr_observation_context_map")
    op.drop_index(op.f("ix_xdr_observation_context_map_priority"), table_name="xdr_observation_context_map")
    op.drop_index(op.f("ix_xdr_observation_context_map_match_value"), table_name="xdr_observation_context_map")
    op.drop_index(op.f("ix_xdr_observation_context_map_match_type"), table_name="xdr_observation_context_map")
    op.drop_index(op.f("ix_xdr_observation_context_map_is_active"), table_name="xdr_observation_context_map")
    op.drop_index(op.f("ix_xdr_observation_context_map_id"), table_name="xdr_observation_context_map")
    op.drop_index(op.f("ix_xdr_observation_context_map_environment"), table_name="xdr_observation_context_map")
    op.drop_table("xdr_observation_context_map")
