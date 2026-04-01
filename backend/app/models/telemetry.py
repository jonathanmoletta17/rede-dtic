from sqlalchemy import Column, Integer, String, DateTime, BigInteger, Float, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.models.base import Base


class TelemetryPipelineState(Base):
    __tablename__ = "xdr_telemetry_pipeline_state"

    id = Column(Integer, primary_key=True, index=True)
    pipeline_name = Column(String(100), unique=True, nullable=False, index=True)
    source_type = Column(String(50), nullable=False, index=True)
    index_pattern = Column(String(255), nullable=False)

    last_cursor_at = Column(DateTime(timezone=True), nullable=True, index=True)
    last_doc_id = Column(String(255), nullable=True)
    last_sort_value = Column(String(255), nullable=True)

    total_read = Column(BigInteger, default=0)
    total_parsed = Column(BigInteger, default=0)
    total_dropped = Column(BigInteger, default=0)
    total_error = Column(BigInteger, default=0)
    total_created = Column(BigInteger, default=0)
    total_duplicates = Column(BigInteger, default=0)

    last_batch_read = Column(Integer, default=0)
    last_batch_parsed = Column(Integer, default=0)
    last_batch_dropped = Column(Integer, default=0)
    last_batch_error = Column(Integer, default=0)
    last_batch_created = Column(Integer, default=0)
    last_batch_duplicates = Column(Integer, default=0)
    last_success_at = Column(DateTime(timezone=True), nullable=True)

    lag_seconds = Column(Float, nullable=True)
    last_error = Column(Text, nullable=True)
    last_ingest_at = Column(DateTime(timezone=True), nullable=True)

    metadata_json = Column(JSONB, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class TelemetrySourceHeartbeat(Base):
    __tablename__ = "xdr_telemetry_source_heartbeat"

    id = Column(Integer, primary_key=True, index=True)
    source_type = Column(String(50), nullable=False, index=True)
    sensor_id = Column(String(255), nullable=False, index=True)
    tenant = Column(String(50), nullable=True, index=True)
    site = Column(String(100), nullable=True)
    segment = Column(String(100), nullable=True)
    collector_id = Column(String(255), nullable=True)

    first_seen = Column(DateTime(timezone=True), server_default=func.now())
    last_seen = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    last_event_time = Column(DateTime(timezone=True), nullable=True)
    events_seen = Column(BigInteger, default=0)

    metadata_json = Column(JSONB, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
