from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.models.base import Base


class Software(Base):
    __tablename__ = "xdr_software"

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("xdr_asset.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(500), nullable=False)
    version = Column(String(255))
    publisher = Column(String(255))
    glpi_software_id = Column(Integer, index=True)
    category = Column(String(255))
    first_seen = Column(DateTime(timezone=True), server_default=func.now())
    last_seen = Column(DateTime(timezone=True), server_default=func.now())

    asset = relationship("Asset", back_populates="softwares")
