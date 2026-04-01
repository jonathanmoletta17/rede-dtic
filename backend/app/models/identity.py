from sqlalchemy import Column, Integer, String, Boolean, DateTime, BigInteger, Text, ForeignKey, UniqueConstraint
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.models.base import Base

class Identity(Base):
    __tablename__ = "xdr_identity"
    __table_args__ = (
        UniqueConstraint("tenant", "username", name="uq_identity_tenant_username"),
    )

    id = Column(Integer, primary_key=True, index=True)
    glpi_id = Column(Integer, index=True, nullable=True)
    tenant = Column(String(50), index=True)
    username = Column(String(255), index=True, nullable=False)
    display_name = Column(String(255))
    email = Column(String(255))
    dn = Column(String(500), unique=True, index=True)
    
    admin_count = Column(Integer, default=0)
    last_logon_timestamp = Column(BigInteger)
    pwd_last_set = Column(BigInteger)
    is_active = Column(Boolean, default=True)
    lockout_time = Column(BigInteger, default=0)
    bad_pwd_count = Column(Integer, default=0)
    logon_count = Column(Integer, default=0)
    bad_password_time = Column(BigInteger, default=0)
    account_expires = Column(BigInteger, default=0)
    password_expiry = Column(BigInteger, default=0)
    is_service_account = Column(Boolean, default=False)
    logon_workstation = Column(Text)
    risk_score = Column(Integer, default=0)
    
    role = Column(String(255))
    department_id = Column(Integer, ForeignKey("xdr_department.id"))
    location_id = Column(Integer, ForeignKey("xdr_location.id"))
    requires_monitor = Column(Boolean, default=True)
    last_seen = Column(DateTime(timezone=True), server_default=func.now())

class Group(Base):
    __tablename__ = "xdr_group"

    id = Column(Integer, primary_key=True, index=True)
    dn = Column(String(500), unique=True, index=True, nullable=False)
    name = Column(String(255), index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
