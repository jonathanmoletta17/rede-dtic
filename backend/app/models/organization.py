from sqlalchemy import Column, Integer, String, Boolean, DateTime, UniqueConstraint
from sqlalchemy.sql import func
from app.models.base import Base

class Entity(Base):
    __tablename__ = "xdr_entity"
    __table_args__ = (
        UniqueConstraint('glpi_id', 'tenant', name='uq_entity_glpi_tenant'),
    )

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), index=True)
    glpi_id = Column(Integer, index=True, nullable=True)
    tenant = Column(String(50), index=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class Location(Base):
    __tablename__ = "xdr_location"
    __table_args__ = (
        UniqueConstraint('glpi_id', 'tenant', name='uq_location_glpi_tenant'),
    )

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), index=True)
    completename = Column(String(500))
    glpi_id = Column(Integer, index=True, nullable=True)
    tenant = Column(String(50), index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class Department(Base):
    __tablename__ = "xdr_department"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
