"""fingerprint collection foundation

Revision ID: f1a8d9c3b722
Revises: a024d896db13, e6c4d9a7b221
Create Date: 2026-03-17 22:10:00.000000
"""

from typing import Sequence, Union
import json

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "f1a8d9c3b722"
down_revision: Union[str, tuple[str, str], None] = ("a024d896db13", "e6c4d9a7b221")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_table(inspector: sa.Inspector, table_name: str) -> bool:
    return table_name in set(inspector.get_table_names())


def _has_index(inspector: sa.Inspector, table_name: str, index_name: str) -> bool:
    return any(index.get("name") == index_name for index in inspector.get_indexes(table_name))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _has_table(inspector, "xdr_collection_credential"):
        op.create_table(
            "xdr_collection_credential",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("protocol", sa.String(length=32), nullable=False),
            sa.Column("label", sa.String(length=255), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
            sa.Column("priority", sa.Integer(), server_default="100", nullable=False),
            sa.Column("scope_type", sa.String(length=32), server_default="global", nullable=False),
            sa.Column("scope_value", sa.String(length=500), nullable=True),
            sa.Column("username", sa.String(length=255), nullable=True),
            sa.Column("domain", sa.String(length=255), nullable=True),
            sa.Column("secret_encrypted", sa.Text(), nullable=True),
            sa.Column("secondary_secret_encrypted", sa.Text(), nullable=True),
            sa.Column("settings_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column("legacy_credential_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.CheckConstraint("protocol in ('snmp', 'wmi')", name="ck_collection_credential_protocol"),
            sa.CheckConstraint(
                "scope_type in ('global', 'cidr', 'tenant', 'asset_id', 'hostname_regex')",
                name="ck_collection_credential_scope_type",
            ),
            sa.ForeignKeyConstraint(["legacy_credential_id"], ["xdr_credential.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_xdr_collection_credential_id"), "xdr_collection_credential", ["id"], unique=False)
        op.create_index(
            op.f("ix_xdr_collection_credential_protocol"),
            "xdr_collection_credential",
            ["protocol"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_collection_credential_is_active"),
            "xdr_collection_credential",
            ["is_active"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_collection_credential_priority"),
            "xdr_collection_credential",
            ["priority"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_collection_credential_scope_type"),
            "xdr_collection_credential",
            ["scope_type"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_collection_credential_scope_value"),
            "xdr_collection_credential",
            ["scope_value"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_collection_credential_legacy_credential_id"),
            "xdr_collection_credential",
            ["legacy_credential_id"],
            unique=False,
        )

    if not _has_table(inspector, "xdr_asset_fingerprint"):
        op.create_table(
            "xdr_asset_fingerprint",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("asset_id", sa.Integer(), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=True),
            sa.Column("subcategory", sa.String(length=100), nullable=True),
            sa.Column("asset_profile", sa.String(length=100), nullable=True),
            sa.Column("role", sa.String(length=100), nullable=True),
            sa.Column("criticality", sa.String(length=20), nullable=True),
            sa.Column("classification_confidence", sa.Float(), server_default="0", nullable=False),
            sa.Column("fingerprint_status", sa.String(length=32), server_default="pending", nullable=False),
            sa.Column("classification_reasons_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column("source_coverage_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column("protocol_status_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column("last_classified_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("next_revalidate_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.ForeignKeyConstraint(["asset_id"], ["xdr_asset.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("asset_id", name="uq_asset_fingerprint_asset"),
        )
        op.create_index(op.f("ix_xdr_asset_fingerprint_id"), "xdr_asset_fingerprint", ["id"], unique=False)
        op.create_index(op.f("ix_xdr_asset_fingerprint_asset_id"), "xdr_asset_fingerprint", ["asset_id"], unique=False)
        op.create_index(op.f("ix_xdr_asset_fingerprint_category"), "xdr_asset_fingerprint", ["category"], unique=False)
        op.create_index(
            op.f("ix_xdr_asset_fingerprint_subcategory"),
            "xdr_asset_fingerprint",
            ["subcategory"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_fingerprint_asset_profile"),
            "xdr_asset_fingerprint",
            ["asset_profile"],
            unique=False,
        )
        op.create_index(op.f("ix_xdr_asset_fingerprint_role"), "xdr_asset_fingerprint", ["role"], unique=False)
        op.create_index(
            op.f("ix_xdr_asset_fingerprint_criticality"),
            "xdr_asset_fingerprint",
            ["criticality"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_fingerprint_fingerprint_status"),
            "xdr_asset_fingerprint",
            ["fingerprint_status"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_fingerprint_last_classified_at"),
            "xdr_asset_fingerprint",
            ["last_classified_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_fingerprint_next_revalidate_at"),
            "xdr_asset_fingerprint",
            ["next_revalidate_at"],
            unique=False,
        )

    if not _has_table(inspector, "xdr_asset_attribute_fact"):
        op.create_table(
            "xdr_asset_attribute_fact",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("asset_id", sa.Integer(), nullable=False),
            sa.Column("namespace", sa.String(length=100), nullable=False),
            sa.Column("attribute_key", sa.String(length=100), nullable=False),
            sa.Column("attribute_value_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column("normalized_value", sa.String(length=500), nullable=True),
            sa.Column("source_system", sa.String(length=100), nullable=False),
            sa.Column("source_type", sa.String(length=50), nullable=False),
            sa.Column("source_record_uid", sa.String(length=255), nullable=True),
            sa.Column("confidence_score", sa.Float(), server_default="0", nullable=False),
            sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("first_seen", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("last_seen", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("is_current", sa.Boolean(), server_default="true", nullable=False),
            sa.Column("conflict_group", sa.String(length=100), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.ForeignKeyConstraint(["asset_id"], ["xdr_asset.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "asset_id",
                "namespace",
                "attribute_key",
                "source_system",
                "source_record_uid",
                name="uq_asset_attribute_fact_source",
            ),
        )
        op.create_index(op.f("ix_xdr_asset_attribute_fact_id"), "xdr_asset_attribute_fact", ["id"], unique=False)
        op.create_index(
            op.f("ix_xdr_asset_attribute_fact_asset_id"),
            "xdr_asset_attribute_fact",
            ["asset_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_attribute_fact_namespace"),
            "xdr_asset_attribute_fact",
            ["namespace"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_attribute_fact_attribute_key"),
            "xdr_asset_attribute_fact",
            ["attribute_key"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_attribute_fact_normalized_value"),
            "xdr_asset_attribute_fact",
            ["normalized_value"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_attribute_fact_source_system"),
            "xdr_asset_attribute_fact",
            ["source_system"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_attribute_fact_source_type"),
            "xdr_asset_attribute_fact",
            ["source_type"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_attribute_fact_source_record_uid"),
            "xdr_asset_attribute_fact",
            ["source_record_uid"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_attribute_fact_collected_at"),
            "xdr_asset_attribute_fact",
            ["collected_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_attribute_fact_is_current"),
            "xdr_asset_attribute_fact",
            ["is_current"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_attribute_fact_conflict_group"),
            "xdr_asset_attribute_fact",
            ["conflict_group"],
            unique=False,
        )

    if not _has_table(inspector, "xdr_asset_network_interface"):
        op.create_table(
            "xdr_asset_network_interface",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("asset_id", sa.Integer(), nullable=False),
            sa.Column("source_system", sa.String(length=100), nullable=False),
            sa.Column("if_index", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=True),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("admin_status", sa.String(length=50), nullable=True),
            sa.Column("oper_status", sa.String(length=50), nullable=True),
            sa.Column("speed_bps", sa.Integer(), nullable=True),
            sa.Column("mac_address", sa.String(length=32), nullable=True),
            sa.Column("mtu", sa.Integer(), nullable=True),
            sa.Column("duplex", sa.String(length=50), nullable=True),
            sa.Column("ip_addresses_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column("vlan", sa.String(length=100), nullable=True),
            sa.Column("raw_ref", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column("last_seen", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.ForeignKeyConstraint(["asset_id"], ["xdr_asset.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "asset_id",
                "source_system",
                "if_index",
                name="uq_asset_network_interface_asset_source_ifindex",
            ),
        )
        op.create_index(op.f("ix_xdr_asset_network_interface_id"), "xdr_asset_network_interface", ["id"], unique=False)
        op.create_index(
            op.f("ix_xdr_asset_network_interface_asset_id"),
            "xdr_asset_network_interface",
            ["asset_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_network_interface_source_system"),
            "xdr_asset_network_interface",
            ["source_system"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_network_interface_admin_status"),
            "xdr_asset_network_interface",
            ["admin_status"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_network_interface_oper_status"),
            "xdr_asset_network_interface",
            ["oper_status"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_network_interface_mac_address"),
            "xdr_asset_network_interface",
            ["mac_address"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_network_interface_vlan"),
            "xdr_asset_network_interface",
            ["vlan"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_network_interface_last_seen"),
            "xdr_asset_network_interface",
            ["last_seen"],
            unique=False,
        )

    if not _has_table(inspector, "xdr_collection_run"):
        op.create_table(
            "xdr_collection_run",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("job_type", sa.String(length=64), nullable=False),
            sa.Column("scope", sa.String(length=255), nullable=True),
            sa.Column("status", sa.String(length=32), server_default="pending", nullable=False),
            sa.Column("asset_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("success_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("failure_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("skipped_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("metrics_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_xdr_collection_run_id"), "xdr_collection_run", ["id"], unique=False)
        op.create_index(op.f("ix_xdr_collection_run_job_type"), "xdr_collection_run", ["job_type"], unique=False)
        op.create_index(op.f("ix_xdr_collection_run_scope"), "xdr_collection_run", ["scope"], unique=False)
        op.create_index(op.f("ix_xdr_collection_run_status"), "xdr_collection_run", ["status"], unique=False)
        op.create_index(
            op.f("ix_xdr_collection_run_started_at"),
            "xdr_collection_run",
            ["started_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_collection_run_finished_at"),
            "xdr_collection_run",
            ["finished_at"],
            unique=False,
        )

    if not _has_table(inspector, "xdr_asset_collection_state"):
        op.create_table(
            "xdr_asset_collection_state",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("asset_id", sa.Integer(), nullable=False),
            sa.Column("protocol", sa.String(length=32), nullable=False),
            sa.Column("eligibility_status", sa.String(length=32), server_default="pending", nullable=False),
            sa.Column("credential_profile_id", sa.Integer(), nullable=True),
            sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_failure_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("failure_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("poll_interval_seconds", sa.Integer(), server_default="21600", nullable=False),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("last_confidence", sa.Float(), nullable=True),
            sa.Column("extra_state_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.ForeignKeyConstraint(["asset_id"], ["xdr_asset.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["credential_profile_id"], ["xdr_collection_credential.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("asset_id", "protocol", name="uq_asset_collection_state_asset_protocol"),
        )
        op.create_index(op.f("ix_xdr_asset_collection_state_id"), "xdr_asset_collection_state", ["id"], unique=False)
        op.create_index(
            op.f("ix_xdr_asset_collection_state_asset_id"),
            "xdr_asset_collection_state",
            ["asset_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_collection_state_protocol"),
            "xdr_asset_collection_state",
            ["protocol"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_collection_state_eligibility_status"),
            "xdr_asset_collection_state",
            ["eligibility_status"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_collection_state_last_attempt_at"),
            "xdr_asset_collection_state",
            ["last_attempt_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_collection_state_last_success_at"),
            "xdr_asset_collection_state",
            ["last_success_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_collection_state_last_failure_at"),
            "xdr_asset_collection_state",
            ["last_failure_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_xdr_asset_collection_state_next_retry_at"),
            "xdr_asset_collection_state",
            ["next_retry_at"],
            unique=False,
        )

    legacy_rows = bind.execute(
        sa.text(
            """
            SELECT id, label, username, domain, cred_type, subnet_mapping, password_encrypted
            FROM xdr_credential
            WHERE cred_type IN ('windows', 'snmp_v2', 'snmp_v3')
            """
        )
    ).mappings().all()
    for row in legacy_rows:
        protocol = "wmi" if row["cred_type"] == "windows" else "snmp"
        settings_json = {"legacy_cred_type": row["cred_type"]}
        if row["subnet_mapping"]:
            settings_json["legacy_subnet_mapping"] = row["subnet_mapping"]
        if row["cred_type"] == "snmp_v2":
            settings_json["snmp_version"] = "2c"
        elif row["cred_type"] == "snmp_v3":
            settings_json["snmp_version"] = "3"
        bind.execute(
            sa.text(
                """
                INSERT INTO xdr_collection_credential (
                    protocol, label, is_active, priority, scope_type, scope_value,
                    username, domain, secret_encrypted, settings_json, legacy_credential_id
                )
                SELECT
                    :protocol, :label, true, 100, 'global', NULL,
                    :username, :domain, :secret_encrypted, CAST(:settings_json AS jsonb), :legacy_id
                WHERE NOT EXISTS (
                    SELECT 1 FROM xdr_collection_credential WHERE legacy_credential_id = :legacy_id
                )
                """
            ),
            {
                "protocol": protocol,
                "label": row["label"] or f"legacy-{row['id']}",
                "username": row["username"],
                "domain": row["domain"],
                "secret_encrypted": row["password_encrypted"],
                "settings_json": json.dumps(settings_json or {}),
                "legacy_id": row["id"],
            },
        )


def downgrade() -> None:
    op.drop_table("xdr_asset_collection_state")
    op.drop_table("xdr_collection_run")
    op.drop_table("xdr_asset_network_interface")
    op.drop_table("xdr_asset_attribute_fact")
    op.drop_table("xdr_asset_fingerprint")
    op.drop_table("xdr_collection_credential")
