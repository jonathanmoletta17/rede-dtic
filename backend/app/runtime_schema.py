from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

logger = logging.getLogger(__name__)


async def ensure_runtime_schema(engine: AsyncEngine) -> None:
    """Apply lightweight, backwards-compatible runtime schema upgrades."""
    statements = [
        """
        ALTER TABLE xdr_telemetry_pipeline_state
        ADD COLUMN IF NOT EXISTS total_created BIGINT DEFAULT 0
        """,
        """
        ALTER TABLE xdr_telemetry_pipeline_state
        ADD COLUMN IF NOT EXISTS total_duplicates BIGINT DEFAULT 0
        """,
        """
        ALTER TABLE xdr_telemetry_pipeline_state
        ADD COLUMN IF NOT EXISTS last_batch_created INTEGER DEFAULT 0
        """,
        """
        ALTER TABLE xdr_telemetry_pipeline_state
        ADD COLUMN IF NOT EXISTS last_batch_duplicates INTEGER DEFAULT 0
        """,
        """
        ALTER TABLE xdr_telemetry_pipeline_state
        ADD COLUMN IF NOT EXISTS last_success_at TIMESTAMPTZ NULL
        """,
        """
        ALTER TABLE xdr_alert
        ADD COLUMN IF NOT EXISTS environment VARCHAR(20) DEFAULT 'prod'
        """,
    ]
    async with engine.begin() as conn:
        # Avoid startup hangs when DDL waits on long-lived locks from concurrent workers.
        await conn.execute(text("SET LOCAL lock_timeout = '3s'"))
        await conn.execute(text("SET LOCAL statement_timeout = '20s'"))
        for stmt in statements:
            try:
                async with conn.begin_nested():
                    await conn.execute(text(stmt))
            except SQLAlchemyError as exc:
                logger.warning("runtime_schema skipped statement due to lock/error: %s", exc)
