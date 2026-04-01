from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.models.base import Base


class Event(Base):
    __tablename__ = "xdr_event"

    id = Column(Integer, primary_key=True, index=True)
    event_type = Column(String(100), index=True, nullable=False)
    subject_id = Column(String(255), index=True)
    object_id = Column(String(255), index=True)
    source = Column(String(100))
    severity = Column(String(50), default="info")
    details = Column(Text)
    raw_data = Column(JSONB)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="SET NULL"), nullable=True, index=True)
    identity_id = Column(Integer, ForeignKey("xdr_identity.id", ondelete="SET NULL"), nullable=True, index=True)
    timestamp = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class Alert(Base):
    __tablename__ = "xdr_alert"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(500), nullable=False)
    severity = Column(String(50), default="medium")
    description = Column(Text)
    rule_name = Column(String(100))
    environment = Column(String(20), default="prod")
    is_resolved = Column(Boolean, default=False)
    identity_id = Column(Integer, ForeignKey("xdr_identity.id", ondelete="SET NULL"), nullable=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    identity = relationship("Identity", lazy="selectin")
    asset = relationship("Asset", lazy="selectin")
