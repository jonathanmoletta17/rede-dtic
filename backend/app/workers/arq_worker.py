"""
arq Worker — heavy async jobs (scan, GLPI sync, LDAP sync) running as a separate process.

GAP 2 FIX:  startup(ctx) creates its own DB engine+pool.
            shutdown(ctx) disposes the pool.
            Each job uses  async with ctx["db_factory"]() as db.
"""
from contextlib import asynccontextmanager
import hashlib
import logging

from arq import create_pool
from arq.connections import RedisSettings
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker

from app.config import settings

logging.basicConfig(level=settings.LOG_LEVEL)
logger = logging.getLogger(__name__)


# ── Lifecycle hooks (arq calls these automatically) ─────────────────────────

async def startup(ctx: dict):
    """Called once when the arq worker process starts."""
    engine = create_async_engine(
        settings.DATABASE_URL,
        pool_size=5,
        max_overflow=2,
    )
    ctx["engine"] = engine
    ctx["db_factory"] = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )
    logger.info("arq worker: DB pool initialized")


async def shutdown(ctx: dict):
    """Called once when the arq worker process stops."""
    await ctx["engine"].dispose()
    logger.info("arq worker: DB pool disposed")


def _job_lock_key(name: str) -> int:
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()
    return int(digest[:15], 16)


@asynccontextmanager
async def _single_flight_lock(ctx: dict, name: str):
    lock_key = _job_lock_key(name)
    conn = await ctx["engine"].connect()
    acquired = False
    try:
        acquired = bool(
            (
                await conn.execute(
                    text("SELECT pg_try_advisory_lock(:key)"),
                    {"key": lock_key},
                )
            ).scalar()
        )
        if not acquired:
            logger.info("%s: skipped because another run is already in progress", name)
            yield False
            return

        yield True
    finally:
        if acquired:
            await conn.execute(
                text("SELECT pg_advisory_unlock(:key)"),
                {"key": lock_key},
            )
        await conn.close()


# ── Job definitions (placeholders — real logic in Fase 4-D) ─────────────────

async def run_scan_job(ctx: dict, scan_id: int):
    """Execute a controlled host-discovery scan and persist results in xdr_db."""
    from app.services.scan_engine_service import NetworkScanEngineService

    async with _single_flight_lock(ctx, "run_scan_job") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}

        async with ctx["db_factory"]() as db:
            result = await NetworkScanEngineService.execute_scan_job(db, scan_id)
        logger.info("scan_job %s: completed result=%s", scan_id, result)
        return result


async def run_glpi_sync(ctx: dict):
    """Run GLPI sync for all configured tenants."""
    async with _single_flight_lock(ctx, "run_glpi_sync") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}

        logger.info("Starting run_glpi_sync job...")

        results = {}
        for tenant in ("dtic", "sis"):
            results[tenant] = await run_glpi_sync_tenant(ctx, tenant)

        logger.info("Completed run_glpi_sync job.")
        return results


async def run_glpi_sync_tenant(ctx: dict, tenant: str):
    """Sync a single GLPI tenant and emit per-stage metrics."""
    from app.services.glpi_service import GLPIService

    tenant = (tenant or "").strip().lower()
    if tenant not in {"dtic", "sis"}:
        raise ValueError(f"Unsupported tenant for sync: {tenant}")

    logger.info("Starting run_glpi_sync_tenant tenant=%s", tenant)
    async with ctx["db_factory"]() as db:
        stage_stats = await GLPIService.sync_tenant(db, tenant)
    logger.info("Completed run_glpi_sync_tenant tenant=%s stage_stats=%s", tenant, stage_stats)
    return {"tenant": tenant, "stage_stats": stage_stats}


async def run_ldap_sync(ctx: dict):
    """Sync identities/groups from Active Directory via LDAP/LDAPS."""
    from app.services.ad_ldap_service import ActiveDirectoryLDAPService

    if not settings.AD_LDAP_ENABLED:
        logger.info("ldap_sync: skipped because AD_LDAP_ENABLED=false")
        return {"status": "skipped", "reason": "AD_LDAP_ENABLED=false"}

    async with _single_flight_lock(ctx, "run_ldap_sync") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}

        logger.info(
            "ldap_sync: starting tenant=%s host=%s port=%s ssl=%s",
            settings.AD_LDAP_TENANT,
            settings.AD_LDAP_HOST,
            settings.AD_LDAP_PORT,
            settings.AD_LDAP_USE_SSL,
        )
        async with ctx["db_factory"]() as db:
            result = await ActiveDirectoryLDAPService.sync_directory(db, dry_run=False)
        logger.info("ldap_sync: completed result=%s", result)
        return result


async def run_telemetry_ingest(ctx: dict):
    """Ingest normalized telemetry from OpenSearch and populate xdr_event/xdr_observed_session."""
    from app.services.telemetry_service import TelemetryIngestService

    async with _single_flight_lock(ctx, "run_telemetry_ingest") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}

        logger.info("Starting run_telemetry_ingest job...")
        async with ctx["db_factory"]() as db:
            result = await TelemetryIngestService.run_once(db)
        logger.info("Completed run_telemetry_ingest job result=%s", result)
        return result


async def run_observation_ingest(ctx: dict):
    """Ingest phase-1 discovery observations from OpenSearch into canonical observation tables."""
    from app.services.observation_collection_service import ObservationCollectionService

    async with _single_flight_lock(ctx, "run_observation_ingest") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}

        logger.info("Starting run_observation_ingest job...")
        async with ctx["db_factory"]() as db:
            result = await ObservationCollectionService.run_once(db)
        logger.info("Completed run_observation_ingest job result=%s", result)
        return result


async def run_observation_context_backfill(ctx: dict, environment: str = "all", limit: int = 5000):
    """Reclassify historical observation context with latest context-map rules."""
    from app.services.observation_context_service import ObservationContextService

    async with _single_flight_lock(ctx, "run_observation_context_backfill") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}

        logger.info(
            "Starting run_observation_context_backfill job environment=%s limit=%s...",
            environment,
            limit,
        )
        async with ctx["db_factory"]() as db:
            result = await ObservationContextService.backfill_asset_observation_context(
                db,
                environment=environment,
                limit=limit,
            )
        logger.info("Completed run_observation_context_backfill result=%s", result)
        return result


async def run_snmp_enrichment(ctx: dict, asset_id: int):
    from app.services.snmp_enrichment_service import SNMPEnrichmentService

    async with _single_flight_lock(ctx, f"run_snmp_enrichment:{asset_id}") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}
        async with ctx["db_factory"]() as db:
            result = await SNMPEnrichmentService.collect_asset(db, asset_id)
        logger.info("snmp_enrichment asset=%s result=%s", asset_id, result)
        return result


async def run_wmi_enrichment(ctx: dict, asset_id: int):
    from app.services.wmi_enrichment_service import WMIEnrichmentService

    async with _single_flight_lock(ctx, f"run_wmi_enrichment:{asset_id}") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}
        async with ctx["db_factory"]() as db:
            result = await WMIEnrichmentService.collect_asset(db, asset_id)
        logger.info("wmi_enrichment asset=%s result=%s", asset_id, result)
        return result


async def run_glpi_agent_ingest(ctx: dict, tenant: str, asset_ids: list[int] | None = None):
    from app.services.glpi_agent_inventory_service import GLPIAgentInventoryService

    async with _single_flight_lock(ctx, f"run_glpi_agent_ingest:{tenant}") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}
        async with ctx["db_factory"]() as db:
            result = await GLPIAgentInventoryService.ingest_tenant(db, tenant, asset_ids=asset_ids)
        logger.info("glpi_agent_ingest tenant=%s result=%s", tenant, result)
        return result


async def run_fingerprint_dispatch(ctx: dict):
    from app.services.fingerprint_service import FingerprintService

    async with _single_flight_lock(ctx, "run_fingerprint_dispatch") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}
        async with ctx["db_factory"]() as db:
            result = await FingerprintService.dispatch_due_assets(
                db,
                limit_per_protocol=settings.FINGERPRINT_PROTOCOL_BATCH_SIZE,
            )
        logger.info("fingerprint_dispatch result=%s", result)
        return result


async def run_fingerprint_merge(ctx: dict):
    from app.services.fingerprint_service import FingerprintService

    async with _single_flight_lock(ctx, "run_fingerprint_merge") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}
        async with ctx["db_factory"]() as db:
            result = await FingerprintService.revalidate_due_assets(
                db,
                limit=settings.FINGERPRINT_PROTOCOL_BATCH_SIZE * 4,
            )
        logger.info("fingerprint_merge result=%s", result)
        return result


async def run_fingerprint_revalidate(ctx: dict):
    from app.services.fingerprint_service import FingerprintService

    async with _single_flight_lock(ctx, "run_fingerprint_revalidate") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}
        async with ctx["db_factory"]() as db:
            result = await FingerprintService.revalidate_due_assets(
                db,
                limit=settings.FINGERPRINT_PROTOCOL_BATCH_SIZE * 4,
            )
        logger.info("fingerprint_revalidate result=%s", result)
        return result


async def run_fingerprint_backfill_existing_assets(ctx: dict):
    from app.services.fingerprint_service import FingerprintService

    async with _single_flight_lock(ctx, "run_fingerprint_backfill_existing_assets") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_held"}
        async with ctx["db_factory"]() as db:
            result = await FingerprintService.backfill_existing_assets(db)
        logger.info("fingerprint_backfill_existing_assets result=%s", result)
        return result


# ── arq WorkerSettings ─────────────────────────────────────────────────────

class WorkerSettings:
    """arq looks for this class to configure the worker process."""
    functions = [
        run_scan_job,
        run_glpi_sync,
        run_glpi_sync_tenant,
        run_ldap_sync,
        run_telemetry_ingest,
        run_observation_ingest,
        run_observation_context_backfill,
        run_snmp_enrichment,
        run_wmi_enrichment,
        run_glpi_agent_ingest,
        run_fingerprint_dispatch,
        run_fingerprint_merge,
        run_fingerprint_revalidate,
        run_fingerprint_backfill_existing_assets,
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    max_jobs = 3
    job_timeout = 600  # 10min max per job


