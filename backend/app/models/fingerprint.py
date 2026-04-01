from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.models.base import Base


class AssetFingerprint(Base):
    __tablename__ = "xdr_asset_fingerprint"
    __table_args__ = (
        UniqueConstraint("asset_id", name="uq_asset_fingerprint_asset"),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False, index=True)

    category = Column(String(50), nullable=True, index=True)
    subcategory = Column(String(100), nullable=True, index=True)
    asset_profile = Column(String(100), nullable=True, index=True)
    role = Column(String(100), nullable=True, index=True)
    criticality = Column(String(20), nullable=True, index=True)

    classification_confidence = Column(Float, nullable=False, server_default="0")
    fingerprint_status = Column(String(32), nullable=False, server_default="pending", index=True)
    classification_reasons_json = Column(JSONB, nullable=True)

    source_coverage_json = Column(JSONB, nullable=True)
    protocol_status_json = Column(JSONB, nullable=True)

    last_classified_at = Column(DateTime(timezone=True), nullable=True, index=True)
    next_revalidate_at = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AssetAttributeFact(Base):
    __tablename__ = "xdr_asset_attribute_fact"
    __table_args__ = (
        UniqueConstraint(
            "asset_id",
            "namespace",
            "attribute_key",
            "source_system",
            "source_record_uid",
            name="uq_asset_attribute_fact_source",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False, index=True)

    namespace = Column(String(100), nullable=False, index=True)
    attribute_key = Column(String(100), nullable=False, index=True)
    attribute_value_json = Column(JSONB, nullable=True)
    normalized_value = Column(String(500), nullable=True, index=True)

    source_system = Column(String(100), nullable=False, index=True)
    source_type = Column(String(50), nullable=False, index=True)
    source_record_uid = Column(String(255), nullable=True, index=True)

    confidence_score = Column(Float, nullable=False, server_default="0")
    collected_at = Column(DateTime(timezone=True), nullable=True, index=True)
    first_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    is_current = Column(Boolean, nullable=False, server_default="true", index=True)
    conflict_group = Column(String(100), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AssetNetworkInterface(Base):
    __tablename__ = "xdr_asset_network_interface"
    __table_args__ = (
        UniqueConstraint(
            "asset_id",
            "source_system",
            "if_index",
            name="uq_asset_network_interface_asset_source_ifindex",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False, index=True)

    source_system = Column(String(100), nullable=False, index=True)
    if_index = Column(Integer, nullable=False)
    name = Column(String(255), nullable=True)
    description = Column(Text, nullable=True)
    admin_status = Column(String(50), nullable=True, index=True)
    oper_status = Column(String(50), nullable=True, index=True)
    speed_bps = Column(Integer, nullable=True)
    mac_address = Column(String(32), nullable=True, index=True)
    mtu = Column(Integer, nullable=True)
    duplex = Column(String(50), nullable=True)
    ip_addresses_json = Column(JSONB, nullable=True)
    vlan = Column(String(100), nullable=True, index=True)
    raw_ref = Column(JSONB, nullable=True)
    last_seen = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class CollectionRun(Base):
    __tablename__ = "xdr_collection_run"

    id = Column(Integer, primary_key=True, index=True)
    job_type = Column(String(64), nullable=False, index=True)
    scope = Column(String(255), nullable=True, index=True)
    status = Column(String(32), nullable=False, server_default="pending", index=True)

    asset_count = Column(Integer, nullable=False, server_default="0")
    success_count = Column(Integer, nullable=False, server_default="0")
    failure_count = Column(Integer, nullable=False, server_default="0")
    skipped_count = Column(Integer, nullable=False, server_default="0")

    metrics_json = Column(JSONB, nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AssetCollectionState(Base):
    __tablename__ = "xdr_asset_collection_state"
    __table_args__ = (
        UniqueConstraint("asset_id", "protocol", name="uq_asset_collection_state_asset_protocol"),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False, index=True)
    protocol = Column(String(32), nullable=False, index=True)

    eligibility_status = Column(String(32), nullable=False, server_default="pending", index=True)
    credential_profile_id = Column(Integer, ForeignKey("xdr_collection_credential.id", ondelete="SET NULL"), nullable=True)

    last_attempt_at = Column(DateTime(timezone=True), nullable=True, index=True)
    last_success_at = Column(DateTime(timezone=True), nullable=True, index=True)
    last_failure_at = Column(DateTime(timezone=True), nullable=True, index=True)
    failure_count = Column(Integer, nullable=False, server_default="0")
    next_retry_at = Column(DateTime(timezone=True), nullable=True, index=True)
    poll_interval_seconds = Column(Integer, nullable=False, server_default="21600")
    last_error = Column(Text, nullable=True)
    last_confidence = Column(Float, nullable=True)
    extra_state_json = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class CollectionCredential(Base):
    __tablename__ = "xdr_collection_credential"
    __table_args__ = (
        CheckConstraint(
            "protocol in ('snmp', 'wmi')",
            name="ck_collection_credential_protocol",
        ),
        CheckConstraint(
            "scope_type in ('global', 'cidr', 'tenant', 'asset_id', 'hostname_regex')",
            name="ck_collection_credential_scope_type",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    protocol = Column(String(32), nullable=False, index=True)
    label = Column(String(255), nullable=False)
    is_active = Column(Boolean, nullable=False, server_default="true", index=True)
    priority = Column(Integer, nullable=False, server_default="100", index=True)

    scope_type = Column(String(32), nullable=False, server_default="global", index=True)
    scope_value = Column(String(500), nullable=True, index=True)

    username = Column(String(255), nullable=True)
    domain = Column(String(255), nullable=True)
    secret_encrypted = Column(Text, nullable=True)
    secondary_secret_encrypted = Column(Text, nullable=True)
    settings_json = Column(JSONB, nullable=True)

    legacy_credential_id = Column(Integer, ForeignKey("xdr_credential.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
