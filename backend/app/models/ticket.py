from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.sql import func
from app.models.base import Base


class Ticket(Base):
    __tablename__ = "xdr_ticket"
    __table_args__ = (
        UniqueConstraint("tenant", "glpi_id", name="uq_ticket_tenant_glpi"),
    )

    id = Column(Integer, primary_key=True, index=True)
    glpi_id = Column(Integer, index=True, nullable=True)
    tenant = Column(String(50), index=True)
    title = Column(String(500))
    status = Column(Integer)
    priority = Column(Integer)
    category = Column(String(255))
    date_creation = Column(DateTime(timezone=True))
    date_solved = Column(DateTime(timezone=True))
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=True)
    requester_identity_id = Column(Integer, ForeignKey("xdr_identity.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
