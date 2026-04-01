from sqlalchemy import (
    BigInteger,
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
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.models.base import Base


class AssetObservation(Base):
    __tablename__ = "xdr_asset_observation"
    __table_args__ = (
        UniqueConstraint("source_system", "source_record_uid", name="uq_asset_observation_source_record"),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="SET NULL"), nullable=True, index=True)

    source_type = Column(String(50), nullable=False, index=True)
    source_system = Column(String(100), nullable=False, index=True)
    source_record_uid = Column(String(255), nullable=True, index=True)

    environment = Column(String(20), nullable=False, server_default="prod", index=True)
    tenant = Column(String(50), nullable=True, index=True)
    site = Column(String(100), nullable=True, index=True)
    segment = Column(String(100), nullable=True, index=True)
    classification_basis = Column(String(50), nullable=True, index=True)
    context_rule_id = Column(
        Integer,
        ForeignKey("xdr_observation_context_map.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    observed_at = Column(DateTime(timezone=True), nullable=False, index=True)
    collector_id = Column(String(255), nullable=True, index=True)
    sensor_id = Column(String(255), nullable=True, index=True)

    src_ip = Column(String(45), nullable=True, index=True)
    dst_ip = Column(String(45), nullable=True, index=True)
    src_port = Column(Integer, nullable=True)
    dst_port = Column(Integer, nullable=True)
    protocol = Column(String(50), nullable=True, index=True)
    transport = Column(String(50), nullable=True)
    action = Column(String(100), nullable=True)

    mac_address = Column(String(32), nullable=True, index=True)
    hostname = Column(String(255), nullable=True, index=True)
    fqdn = Column(String(255), nullable=True, index=True)
    vlan = Column(String(100), nullable=True, index=True)
    ssid = Column(String(255), nullable=True)
    switch_name = Column(String(255), nullable=True)
    switch_port = Column(String(255), nullable=True)

    asset_hint = Column(String(255), nullable=True, index=True)
    identity_hint = Column(String(255), nullable=True, index=True)

    match_status = Column(String(50), nullable=False, server_default="pending", index=True)
    match_confidence = Column(Integer, nullable=False, server_default="0")
    match_reason = Column(Text, nullable=True)

    raw_ref = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ObservedAsset(Base):
    __tablename__ = "xdr_observed_asset"
    __table_args__ = (
        UniqueConstraint("environment", "fingerprint_key", name="uq_observed_asset_env_fingerprint"),
    )

    id = Column(Integer, primary_key=True, index=True)
    environment = Column(String(20), nullable=False, server_default="prod", index=True)
    tenant = Column(String(50), nullable=True, index=True)

    fingerprint_key = Column(String(512), nullable=False, index=True)
    fingerprint_type = Column(String(50), nullable=False, index=True)

    primary_ip = Column(String(45), nullable=True, index=True)
    secondary_ip = Column(String(45), nullable=True, index=True)
    mac_address = Column(String(32), nullable=True, index=True)
    hostname = Column(String(255), nullable=True, index=True)
    fqdn = Column(String(255), nullable=True, index=True)
    site = Column(String(100), nullable=True, index=True)
    segment = Column(String(100), nullable=True, index=True)
    classification_basis = Column(String(50), nullable=True, index=True)

    first_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    last_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    signals_seen = Column(Integer, nullable=False, server_default="0")
    source_types = Column(JSONB, nullable=True)
    metadata_json = Column(JSONB, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ObservedAssetLink(Base):
    __tablename__ = "xdr_observed_asset_link"
    __table_args__ = (
        UniqueConstraint("observed_asset_id", "asset_id", name="uq_observed_asset_link_pair"),
    )

    id = Column(Integer, primary_key=True, index=True)
    observed_asset_id = Column(
        Integer,
        ForeignKey("xdr_observed_asset.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False, index=True)

    match_type = Column(String(50), nullable=False, server_default="heuristic", index=True)
    confidence_score = Column(Integer, nullable=False, server_default="0")
    is_primary = Column(Boolean, nullable=False, server_default="true")
    is_active = Column(Boolean, nullable=False, server_default="true")

    first_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    metadata_json = Column(JSONB, nullable=True)


class AssetIdentifier(Base):
    __tablename__ = "xdr_asset_identifier"
    __table_args__ = (
        UniqueConstraint(
            "asset_id",
            "identifier_type",
            "identifier_value_normalized",
            "source_system",
            name="uq_asset_identifier_asset_type_value_source",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False, index=True)

    identifier_type = Column(String(50), nullable=False, index=True)
    identifier_value_normalized = Column(String(500), nullable=False, index=True)

    source_type = Column(String(50), nullable=False, index=True)
    source_system = Column(String(100), nullable=False, index=True)

    confidence_score = Column(Integer, nullable=False, server_default="50")
    is_primary = Column(Boolean, nullable=False, server_default="false")
    is_active = Column(Boolean, nullable=False, server_default="true")

    first_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    metadata_json = Column(JSONB, nullable=True)


class IdentityObservation(Base):
    __tablename__ = "xdr_identity_observation"
    __table_args__ = (
        UniqueConstraint("source_system", "source_record_uid", name="uq_identity_observation_source_record"),
    )

    id = Column(Integer, primary_key=True, index=True)
    identity_id = Column(Integer, ForeignKey("xdr_identity.id", ondelete="SET NULL"), nullable=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="SET NULL"), nullable=True, index=True)

    source_type = Column(String(50), nullable=False, index=True)
    source_system = Column(String(100), nullable=False, index=True)
    source_record_uid = Column(String(255), nullable=True, index=True)

    environment = Column(String(20), nullable=False, server_default="prod", index=True)
    tenant = Column(String(50), nullable=True, index=True)
    site = Column(String(100), nullable=True, index=True)
    segment = Column(String(100), nullable=True, index=True)

    observed_at = Column(DateTime(timezone=True), nullable=False, index=True)
    collector_id = Column(String(255), nullable=True, index=True)
    sensor_id = Column(String(255), nullable=True, index=True)

    observed_username = Column(String(255), nullable=True, index=True)
    observed_domain = Column(String(255), nullable=True, index=True)
    observed_display_name = Column(String(255), nullable=True)
    observed_email = Column(String(255), nullable=True)
    session_type = Column(String(100), nullable=True)
    action = Column(String(100), nullable=True)

    match_status = Column(String(50), nullable=False, server_default="pending", index=True)
    match_confidence = Column(Integer, nullable=False, server_default="0")
    match_reason = Column(Text, nullable=True)

    raw_ref = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AssetIdentityLink(Base):
    __tablename__ = "xdr_asset_identity_link"
    __table_args__ = (
        UniqueConstraint(
            "asset_id",
            "identity_id",
            "link_type",
            "source_system",
            name="uq_asset_identity_link_asset_identity_type_source",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False, index=True)
    identity_id = Column(Integer, ForeignKey("xdr_identity.id", ondelete="CASCADE"), nullable=False, index=True)

    link_type = Column(String(50), nullable=False, index=True)
    source_type = Column(String(50), nullable=False, index=True)
    source_system = Column(String(100), nullable=False, index=True)

    confidence_score = Column(Integer, nullable=False, server_default="50")
    evidence_count = Column(Integer, nullable=False, server_default="1")
    is_active = Column(Boolean, nullable=False, server_default="true")

    first_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    metadata_json = Column(JSONB, nullable=True)


class NetworkAttachment(Base):
    __tablename__ = "xdr_network_attachment"
    __table_args__ = (
        UniqueConstraint(
            "asset_id",
            "source_system",
            "switch_name",
            "switch_port",
            "vlan",
            "ssid",
            name="uq_network_attachment_asset_source_path",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False, index=True)
    switch_asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="SET NULL"), nullable=True, index=True)

    source_type = Column(String(50), nullable=False, index=True)
    source_system = Column(String(100), nullable=False, index=True)

    switch_name = Column(String(255), nullable=True, index=True)
    switch_port = Column(String(255), nullable=True, index=True)
    vlan = Column(String(100), nullable=True, index=True)
    ssid = Column(String(255), nullable=True, index=True)
    ap_name = Column(String(255), nullable=True)
    controller_name = Column(String(255), nullable=True)

    ip = Column(String(45), nullable=True, index=True)
    mac_address = Column(String(32), nullable=True, index=True)
    confidence_score = Column(Integer, nullable=False, server_default="50")

    first_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_seen = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    metadata_json = Column(JSONB, nullable=True)


class AssetInventoryGLPI(Base):
    __tablename__ = "xdr_asset_inventory_glpi"
    __table_args__ = (
        UniqueConstraint("tenant", "glpi_id", name="uq_asset_inventory_glpi_tenant_glpi"),
        UniqueConstraint("asset_id", "tenant", name="uq_asset_inventory_glpi_asset_tenant"),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False, index=True)

    tenant = Column(String(50), nullable=False, index=True)
    glpi_id = Column(Integer, nullable=False, index=True)
    entity_id = Column(Integer, ForeignKey("xdr_entity.id", ondelete="SET NULL"), nullable=True)
    location_id = Column(Integer, ForeignKey("xdr_location.id", ondelete="SET NULL"), nullable=True)

    assigned_user = Column(String(255), nullable=True, index=True)
    contact = Column(String(255), nullable=True, index=True)
    status_id = Column(Integer, nullable=True)

    os_name = Column(String(255), nullable=True)
    manufacturer = Column(String(255), nullable=True)
    model = Column(String(255), nullable=True)

    software_count = Column(Integer, nullable=False, server_default="0")
    monitor_count = Column(Integer, nullable=False, server_default="0")
    ticket_count = Column(Integer, nullable=False, server_default="0")

    last_glpi_sync = Column(DateTime(timezone=True), nullable=True, index=True)
    raw_ref = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AssetInventoryEndpoint(Base):
    __tablename__ = "xdr_asset_inventory_endpoint"
    __table_args__ = (
        UniqueConstraint("source_system", "agent_id", name="uq_asset_inventory_endpoint_agent"),
        UniqueConstraint("asset_id", "source_system", name="uq_asset_inventory_endpoint_asset_source"),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False, index=True)

    source_system = Column(String(100), nullable=False, index=True)
    environment = Column(String(20), nullable=False, server_default="prod", index=True)
    tenant = Column(String(50), nullable=True, index=True)
    site = Column(String(100), nullable=True)
    segment = Column(String(100), nullable=True)

    agent_id = Column(String(255), nullable=False, index=True)
    hostname = Column(String(255), nullable=True, index=True)
    fqdn = Column(String(255), nullable=True)
    os_name = Column(String(255), nullable=True)
    os_version = Column(String(100), nullable=True)
    manufacturer = Column(String(255), nullable=True)
    model = Column(String(255), nullable=True)
    serial = Column(String(255), nullable=True, index=True)
    bios_serial = Column(String(255), nullable=True, index=True)
    cpu = Column(String(255), nullable=True)
    ram_gb = Column(Float, nullable=True)
    storage_total = Column(BigInteger, nullable=True)
    storage_free = Column(BigInteger, nullable=True)
    antivirus_name = Column(String(255), nullable=True)
    antivirus_status = Column(String(50), nullable=True)
    software_count = Column(Integer, nullable=False, server_default="0")

    last_inventory_at = Column(DateTime(timezone=True), nullable=True, index=True)
    last_heartbeat_at = Column(DateTime(timezone=True), nullable=True, index=True)
    raw_ref = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class AssetInventoryNetwork(Base):
    __tablename__ = "xdr_asset_inventory_network"
    __table_args__ = (
        UniqueConstraint("asset_id", "source_system", name="uq_asset_inventory_network_asset_source"),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False, index=True)

    source_system = Column(String(100), nullable=False, index=True)
    environment = Column(String(20), nullable=False, server_default="prod", index=True)
    tenant = Column(String(50), nullable=True, index=True)
    site = Column(String(100), nullable=True)
    segment = Column(String(100), nullable=True)

    sysname = Column(String(255), nullable=True, index=True)
    sysdescr = Column(Text, nullable=True)
    sysobjectid = Column(String(255), nullable=True, index=True)
    syslocation = Column(String(255), nullable=True)
    serial = Column(String(255), nullable=True, index=True)
    manufacturer = Column(String(255), nullable=True)
    model = Column(String(255), nullable=True)

    interface_count = Column(Integer, nullable=False, server_default="0")
    mac_table_entries = Column(Integer, nullable=False, server_default="0")
    last_snmp_poll_at = Column(DateTime(timezone=True), nullable=True, index=True)
    raw_ref = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ObservationContextMap(Base):
    __tablename__ = "xdr_observation_context_map"
    __table_args__ = (
        CheckConstraint(
            "match_type in ('sensor_id', 'source_system', 'cidr')",
            name="ck_observation_context_map_match_type",
        ),
        UniqueConstraint(
            "environment",
            "tenant",
            "match_type",
            "match_value",
            "priority",
            name="uq_observation_context_map_rule",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    environment = Column(String(20), nullable=False, server_default="prod", index=True)
    tenant = Column(String(50), nullable=True, index=True)
    match_type = Column(String(32), nullable=False, index=True)
    match_value = Column(String(255), nullable=False, index=True)
    site = Column(String(100), nullable=True)
    segment = Column(String(100), nullable=True, index=True)
    priority = Column(Integer, nullable=False, server_default="100", index=True)
    is_active = Column(Boolean, nullable=False, server_default="true", index=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
