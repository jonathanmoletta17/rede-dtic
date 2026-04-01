from sqlalchemy import Column, Integer, String, Boolean, DateTime, Float, Text, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func
from app.models.base import Base


class ScanJob(Base):
    __tablename__ = "xdr_scan_job"

    id = Column(Integer, primary_key=True, index=True)
    target = Column(String(255), nullable=False)
    target_type = Column(String(50), default="subnet")       # subnet | ip_list | range
    target_value = Column(String(500))                        # raw value (CIDR, comma-separated IPs)
    profile = Column(String(50), default="standard")          # quick | standard | deep
    status = Column(String(50), default="pending", index=True)
    threads = Column(Integer, default=10)
    config = Column(JSONB)                                    # extra scan params (timeout, discovery_ports, etc)

    # Progress counters
    total_hosts = Column(Integer, default=0)
    scanned_hosts = Column(Integer, default=0)
    alive_hosts = Column(Integer, default=0)
    hosts_success = Column(Integer, default=0)
    hosts_denied = Column(Integer, default=0)
    monitors_found = Column(Integer, default=0)
    progress = Column(Float, default=0.0)

    # arq integration
    arq_job_id = Column(String(255), nullable=True)           # arq job ID for status tracking

    error_message = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))


class ScanResult(Base):
    __tablename__ = "xdr_scan_result"

    id = Column(Integer, primary_key=True, index=True)
    scan_id = Column(Integer, ForeignKey("xdr_scan_job.id", ondelete="CASCADE"), nullable=False, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="SET NULL"), nullable=True, index=True)
    ip = Column(String(45), index=True)
    hostname = Column(String(255))
    status = Column(String(50))                               # alive | success | denied | timeout
    method = Column(String(50))                               # tcp_async | wmi_impacket | snmp | fingerprint
    protocol_used = Column(String(50))
    raw_data = Column(JSONB)
    error_message = Column(Text)
    details = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Credential(Base):
    __tablename__ = "xdr_credential"

    id = Column(Integer, primary_key=True, index=True)
    label = Column(String(255))
    username = Column(String(255), nullable=False)
    password_encrypted = Column(Text, nullable=False)         # Fernet ciphertext — NEVER exposed via API
    domain = Column(String(255))
    cred_type = Column(String(50), default="windows")         # windows | snmp_v2 | snmp_v3 | ssh
    subnet_mapping = Column(Text)                             # JSON array of CIDRs
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Subnet(Base):
    __tablename__ = "xdr_subnet"

    id = Column(Integer, primary_key=True, index=True)
    cidr = Column(String(20), unique=True, nullable=False)
    label = Column(String(255))
    auto_scan = Column(Boolean, default=False)
    last_scan_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
