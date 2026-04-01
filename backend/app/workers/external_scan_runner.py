from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.models import Base
from app.models.scan import ScanJob
from app.services.scan_engine_service import NetworkScanEngineService


logging.basicConfig(level=settings.LOG_LEVEL)
logger = logging.getLogger(__name__)


async def _claim_next_scan(db: AsyncSession) -> int | None:
    async with db.begin():
        job = (
            await db.execute(
                select(ScanJob)
                .where(ScanJob.status == "pending")
                .order_by(ScanJob.created_at.asc())
                .limit(1)
                .with_for_update(skip_locked=True)
            )
        ).scalar_one_or_none()
        if job is None:
            return None
        job.status = "queued_external"
        await db.flush()
        return int(job.id)


async def run_loop() -> None:
    engine = create_async_engine(
        settings.DATABASE_URL,
        pool_size=5,
        max_overflow=2,
    )
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        logger.info(
            "external_scan_runner: starting poll_seconds=%s backend=%s database=%s",
            settings.SCAN_RUNNER_POLL_SECONDS,
            settings.SCAN_DISCOVERY_BACKEND,
            settings.DATABASE_URL,
        )

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        while True:
            scan_id = None
            async with session_factory() as db:
                scan_id = await _claim_next_scan(db)

            if scan_id is None:
                await asyncio.sleep(max(1, int(settings.SCAN_RUNNER_POLL_SECONDS)))
                continue

            logger.info("external_scan_runner: executing scan_id=%s", scan_id)
            async with session_factory() as db:
                try:
                    result = await NetworkScanEngineService.execute_scan_job(db, scan_id)
                    logger.info("external_scan_runner: completed scan_id=%s result=%s", scan_id, result)
                except Exception:
                    logger.exception("external_scan_runner: failed scan_id=%s", scan_id)
    finally:
        await engine.dispose()


def main() -> None:
    asyncio.run(run_loop())


if __name__ == "__main__":
    main()
