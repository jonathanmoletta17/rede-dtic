from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.sql import func
from app.models.base import Base

class Correlation(Base):
    __tablename__ = "xdr_correlation"

    id = Column(Integer, primary_key=True, index=True)
    identity_id = Column(Integer, ForeignKey("xdr_identity.id", ondelete="CASCADE"), nullable=False)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False)
    confidence_score = Column(Integer, nullable=False)
    correlation_rule = Column(String(100))
    assignment_type = Column(String(50), default='auto')
    is_active = Column(Boolean, default=True)
    notes = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint('identity_id', 'asset_id', name='uq_correlation_identity_asset'),
    )

class ObservedSession(Base):
    __tablename__ = "xdr_observed_session"

    id = Column(Integer, primary_key=True, index=True)
    identity_id = Column(Integer, ForeignKey("xdr_identity.id", ondelete="CASCADE"), nullable=False)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False)
    discovery_method = Column(String(100))
    first_seen = Column(DateTime(timezone=True), server_default=func.now())
    last_seen = Column(DateTime(timezone=True), server_default=func.now())
    session_metadata = Column(Text)  # Used for capturing details like logon type, etc
