from sqlalchemy import Column, Integer, String, Boolean, DateTime, Float, BigInteger, JSON, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.models.base import Base

class Asset(Base):
    __tablename__ = "xdr_asset"
    __table_args__ = (
        UniqueConstraint("tenant", "glpi_id", name="uq_asset_tenant_glpi"),
    )

    id = Column(Integer, primary_key=True, index=True)
    ip = Column(String(45), index=True)
    hostname = Column(String(255), index=True)
    name = Column(String(255), index=True)  # Normalized name
    bios_serial = Column(String(100), index=True)
    serial = Column(String(255), index=True)
    asset_tag = Column(String(100))
    mac_address = Column(String(17), index=True)
    
    device_type = Column(String(50), default='unknown')
    manufacturer = Column(String(255))
    model = Column(String(255))
    cpu = Column(String(255))
    ram_gb = Column(Float)
    disk_info = Column(Text)  # JSON text for basic info
    storage_total = Column(BigInteger)
    storage_free = Column(BigInteger)
    
    os_name = Column(String(255))
    os_version = Column(String(100))
    has_antivirus = Column(Boolean, default=False)
    antivirus_name = Column(String(255))
    antivirus_is_active = Column(Boolean, default=False)
    
    entity_id = Column(Integer, ForeignKey("xdr_entity.id"))
    location_id = Column(Integer, ForeignKey("xdr_location.id"))
    glpi_id = Column(Integer, index=True, nullable=True)
    tenant = Column(String(50), index=True)
    source = Column(String(50))
    last_glpi_sync = Column(DateTime(timezone=True))
    glpi_user = Column(String(255))
    contact = Column(String(255))
    status_id = Column(Integer)
    
    subnet = Column(String(20), index=True)
    is_online = Column(Boolean, default=False)
    ad_last_logon = Column(BigInteger)
    network_type = Column(String(50))
    uptime_seconds = Column(BigInteger)
    
    discovery_method = Column(String(100))
    risk_score = Column(Integer, default=0)
    first_seen = Column(DateTime(timezone=True), server_default=func.now())

    last_seen = Column(DateTime(timezone=True), server_default=func.now())
    inventory_date = Column(DateTime(timezone=True))
    full_metadata = Column(JSONB)

    # Relationships
    interfaces = relationship("AssetInterface", back_populates="asset", cascade="all, delete-orphan")
    monitors = relationship("Monitor", back_populates="asset", cascade="all, delete-orphan")
    softwares = relationship("Software", back_populates="asset", cascade="all, delete-orphan")

class AssetInterface(Base):
    __tablename__ = "xdr_asset_interface"
    __table_args__ = (
        UniqueConstraint("tenant", "glpi_id", name="uq_asset_interface_tenant_glpi"),
    )

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False)
    tenant = Column(String(50), index=True, nullable=False)
    name = Column(String(255))
    mac_address = Column(String(17), index=True)
    glpi_id = Column(Integer, index=True, nullable=True)
    
    asset = relationship("Asset", back_populates="interfaces")
    ips = relationship("AssetInterfaceIP", back_populates="interface", cascade="all, delete-orphan")

class AssetInterfaceIP(Base):
    __tablename__ = "xdr_asset_interface_ip"
    __table_args__ = (
        UniqueConstraint("tenant", "glpi_id", name="uq_asset_interface_ip_tenant_glpi"),
    )

    id = Column(Integer, primary_key=True, index=True)
    interface_id = Column(Integer, ForeignKey("xdr_asset_interface.id", ondelete="CASCADE"), nullable=False)
    tenant = Column(String(50), index=True, nullable=False)
    ip = Column(String(45), index=True)
    version = Column(Integer)
    glpi_id = Column(Integer, index=True, nullable=True)

    interface = relationship("AssetInterface", back_populates="ips")

class Monitor(Base):
    __tablename__ = "xdr_monitor"

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"))
    serial = Column(String(255), index=True)
    manufacturer = Column(String(255))
    product_code = Column(String(100))
    edid_raw = Column(String(500))
    first_seen = Column(DateTime(timezone=True), server_default=func.now())
    last_seen = Column(DateTime(timezone=True), server_default=func.now())

    asset = relationship("Asset", back_populates="monitors")
