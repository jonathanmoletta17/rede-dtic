"""
APScheduler periodic lightweight tasks running inside the FastAPI process.

Each tick creates and closes its own AsyncSession (never shared).
max_instances=1 + coalesce=True prevents overlap when ticks run slow.
"""

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from arq.connections import ArqRedis, RedisSettings, create_pool

from app.config import settings
from app.database import async_session_maker
from app.services.alert_service import AlertService
from app.services.correlation_service import CorrelationService
from app.services.retention_service import RetentionService
from app.services.telemetry_service import TelemetryObservabilityService

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def _get_arq_pool() -> ArqRedis:
    return await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))


async def correlation_tick() -> None:
    async with async_session_maker() as db:
        try:
            created = await CorrelationService.run_exact_match(db)
            await db.commit()
            if created:
                logger.info("correlation_tick: %s new matches", created)
        except Exception as exc:
            await db.rollback()
            logger.error("correlation_tick failed: %s", exc)


async def alert_tick() -> None:
    async with async_session_maker() as db:
        try:
            await AlertService.run_rules(db)
            await db.commit()
        except Exception as exc:
            await db.rollback()
            logger.error("alert_tick failed: %s", exc)


async def retention_tick() -> None:
    async with async_session_maker() as db:
        try:
            pruned = await RetentionService.prune(db)
            await db.commit()
            if pruned:
                logger.info("retention_tick: pruned %s old events", pruned)
        except Exception as exc:
            await db.rollback()
            logger.error("retention_tick failed: %s", exc)


async def glpi_sync_tick() -> None:
    try:
        pool = await _get_arq_pool()
        await pool.enqueue_job("run_glpi_sync")
        await pool.close()
        logger.info("glpi_sync_tick: enqueued run_glpi_sync to arq")
    except Exception as exc:
        logger.error("glpi_sync_tick failed to enqueue job: %s", exc)


async def ldap_sync_tick() -> None:
    if not settings.AD_LDAP_ENABLED:
        return
    try:
        pool = await _get_arq_pool()
        await pool.enqueue_job("run_ldap_sync")
        await pool.close()
        logger.info("ldap_sync_tick: enqueued run_ldap_sync to arq")
    except Exception as exc:
        logger.error("ldap_sync_tick failed to enqueue job: %s", exc)


async def telemetry_ingest_tick() -> None:
    if not settings.TELEMETRY_INGEST_ENABLED:
        return
    try:
        pool = await _get_arq_pool()
        await pool.enqueue_job("run_telemetry_ingest")
        await pool.close()
        logger.debug("telemetry_ingest_tick: enqueued run_telemetry_ingest to arq")
    except Exception as exc:
        logger.error("telemetry_ingest_tick failed to enqueue job: %s", exc)


async def observation_ingest_tick() -> None:
    if not settings.OBSERVATION_INGEST_ENABLED:
        return
    try:
        pool = await _get_arq_pool()
        await pool.enqueue_job("run_observation_ingest")
        await pool.close()
        logger.debug("observation_ingest_tick: enqueued run_observation_ingest to arq")
    except Exception as exc:
        logger.error("observation_ingest_tick failed to enqueue job: %s", exc)


async def telemetry_coverage_report_tick() -> None:
    async with async_session_maker() as db:
        try:
            report = await TelemetryObservabilityService.get_coverage_report(
                db,
                hours=24,
                environment="prod",
            )
            coverage_pct = float(report.get("coverage_pct") or 0.0)
            total_assets = int(report.get("total_assets") or 0)
            with_signal = int(report.get("assets_with_signal_24h") or 0)
            gaps = report.get("gaps") or []
            gap_segments = []
            for gap in gaps:
                if int(gap.get("assets_without_signal") or 0) <= 0:
                    continue
                reason_pairs = []
                for reason_item in (gap.get("top_reasons") or []):
                    reason = str(reason_item.get("reason") or "unknown")
                    count = int(reason_item.get("count") or 0)
                    if count > 0:
                        reason_pairs.append(f"{reason}={count}")
                reason_suffix = f" ({','.join(reason_pairs)})" if reason_pairs else ""
                gap_segments.append(
                    f"{gap.get('segment')}:{gap.get('assets_without_signal')} sem_sinal{reason_suffix}"
                )
            logger.info(
                "telemetry_coverage_report_tick: coverage_24h=%.1f%% (%s/%s) gaps=%s",
                coverage_pct,
                with_signal,
                total_assets,
                ", ".join(gap_segments) if gap_segments else "none",
            )
        except Exception as exc:
            logger.error("telemetry_coverage_report_tick failed: %s", exc)


async def observation_context_backfill_tick() -> None:
    try:
        pool = await _get_arq_pool()
        await pool.enqueue_job("run_observation_context_backfill", "all", 5000)
        await pool.close()
        logger.info("observation_context_backfill_tick: enqueued run_observation_context_backfill to arq")
    except Exception as exc:
        logger.error("observation_context_backfill_tick failed to enqueue job: %s", exc)


async def fingerprint_backfill_tick() -> None:
    if not settings.FINGERPRINT_ENABLED:
        return
    try:
        pool = await _get_arq_pool()
        await pool.enqueue_job("run_fingerprint_backfill_existing_assets")
        await pool.close()
        logger.info("fingerprint_backfill_tick: enqueued backfill")
    except Exception as exc:
        logger.error("fingerprint_backfill_tick failed to enqueue job: %s", exc)


async def fingerprint_dispatch_tick() -> None:
    if not settings.FINGERPRINT_ENABLED:
        return
    try:
        pool = await _get_arq_pool()
        await pool.enqueue_job("run_fingerprint_dispatch")
        await pool.close()
        logger.debug("fingerprint_dispatch_tick: enqueued dispatch")
    except Exception as exc:
        logger.error("fingerprint_dispatch_tick failed to enqueue job: %s", exc)


async def fingerprint_merge_tick() -> None:
    if not settings.FINGERPRINT_ENABLED:
        return
    try:
        pool = await _get_arq_pool()
        await pool.enqueue_job("run_fingerprint_merge")
        await pool.close()
        logger.debug("fingerprint_merge_tick: enqueued merge")
    except Exception as exc:
        logger.error("fingerprint_merge_tick failed to enqueue job: %s", exc)


async def fingerprint_revalidate_tick() -> None:
    if not settings.FINGERPRINT_ENABLED:
        return
    try:
        pool = await _get_arq_pool()
        await pool.enqueue_job("run_fingerprint_revalidate")
        await pool.close()
        logger.debug("fingerprint_revalidate_tick: enqueued revalidate")
    except Exception as exc:
        logger.error("fingerprint_revalidate_tick failed to enqueue job: %s", exc)


def init_scheduler() -> None:
    """Start the scheduler; call from FastAPI lifespan startup."""
    scheduler.add_job(
        correlation_tick,
        trigger=IntervalTrigger(seconds=60),
        id="correlation_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )
    scheduler.add_job(
        alert_tick,
        trigger=IntervalTrigger(seconds=60),
        id="alert_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )
    scheduler.add_job(
        retention_tick,
        trigger=IntervalTrigger(seconds=3600),
        id="retention_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=60,
    )
    scheduler.add_job(
        glpi_sync_tick,
        trigger=IntervalTrigger(seconds=14400),  # 4 hours
        id="glpi_sync_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    scheduler.add_job(
        ldap_sync_tick,
        trigger=IntervalTrigger(seconds=max(300, int(settings.AD_LDAP_INTERVAL_SECONDS))),
        id="ldap_sync_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    scheduler.add_job(
        telemetry_ingest_tick,
        trigger=IntervalTrigger(seconds=max(15, int(settings.TELEMETRY_INGEST_INTERVAL_SECONDS))),
        id="telemetry_ingest_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )
    scheduler.add_job(
        observation_ingest_tick,
        trigger=IntervalTrigger(seconds=max(15, int(settings.OBSERVATION_INGEST_INTERVAL_SECONDS))),
        id="observation_ingest_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )
    scheduler.add_job(
        telemetry_coverage_report_tick,
        trigger=IntervalTrigger(seconds=86400),
        id="telemetry_coverage_report_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    scheduler.add_job(
        observation_context_backfill_tick,
        trigger=IntervalTrigger(seconds=86400),
        id="observation_context_backfill_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    scheduler.add_job(
        fingerprint_backfill_tick,
        trigger=IntervalTrigger(seconds=43200),
        id="fingerprint_backfill_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=600,
    )
    scheduler.add_job(
        fingerprint_dispatch_tick,
        trigger=IntervalTrigger(seconds=max(60, int(settings.FINGERPRINT_DISPATCH_INTERVAL_SECONDS))),
        id="fingerprint_dispatch_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=120,
    )
    scheduler.add_job(
        fingerprint_merge_tick,
        trigger=IntervalTrigger(seconds=max(120, int(settings.FINGERPRINT_MERGE_INTERVAL_SECONDS))),
        id="fingerprint_merge_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=120,
    )
    scheduler.add_job(
        fingerprint_revalidate_tick,
        trigger=IntervalTrigger(seconds=max(300, int(settings.FINGERPRINT_REVALIDATE_INTERVAL_SECONDS))),
        id="fingerprint_revalidate_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=120,
    )
    scheduler.start()
    logger.info(
        "APScheduler started: correlation(60s), alerts(60s), retention(1h), "
        "glpi_sync(4h), ldap_sync(%ss), telemetry_ingest(%ss), observation_ingest(%ss), telemetry_coverage(24h), "
        "context_backfill(24h), fingerprint_backfill(12h), fingerprint_dispatch(%ss), fingerprint_merge(%ss), fingerprint_revalidate(%ss)",
        settings.AD_LDAP_INTERVAL_SECONDS,
        settings.TELEMETRY_INGEST_INTERVAL_SECONDS,
        settings.OBSERVATION_INGEST_INTERVAL_SECONDS,
        settings.FINGERPRINT_DISPATCH_INTERVAL_SECONDS,
        settings.FINGERPRINT_MERGE_INTERVAL_SECONDS,
        settings.FINGERPRINT_REVALIDATE_INTERVAL_SECONDS,
    )


def shutdown_scheduler() -> None:
    """Gracefully stop the scheduler; call from FastAPI lifespan shutdown."""
    scheduler.shutdown(wait=False)
    logger.info("APScheduler stopped")
