import logging
from datetime import datetime, timedelta
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

EVENT_RETENTION_DAYS = 90
AUDIT_RETENTION_DAYS = 30


class RetentionService:

    @staticmethod
    async def prune(db: AsyncSession) -> dict:
        now = datetime.utcnow()
        pruned = {}

        event_cutoff = now - timedelta(days=EVENT_RETENTION_DAYS)
        pruned["xdr_event"] = await RetentionService._delete_before(
            db, table="xdr_event", ts_column="timestamp", cutoff=event_cutoff
        )

        await db.commit()
        if any(v > 0 for v in pruned.values()):
            logger.info(f"Retention prune: {pruned}")
        return pruned

    @staticmethod
    async def _delete_before(db: AsyncSession, *, table: str, ts_column: str, cutoff: datetime) -> int:
        result = await db.execute(
            text(f"DELETE FROM {table} WHERE {ts_column} < :cutoff"),
            {"cutoff": cutoff},
        )
        return int(getattr(result, "rowcount", 0) or 0)
