"""
Scan Jobs API — create, list, and track network scans.
Jobs are enqueued via arq (Redis queue) and executed by the arq worker process.
"""
from datetime import datetime, timezone, timedelta
from ipaddress import ip_network, ip_address

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from arq.connections import ArqRedis, create_pool, RedisSettings

from app.database import get_db
from app.config import settings
from app.models.scan import ScanJob
from app.schemas.scan import ScanJobCreate, ScanJobOut
from app.services.scan_engine_service import (
    get_target_host_count_limit,
    is_target_host_count_allowed,
)

router = APIRouter()


async def _get_arq_pool() -> ArqRedis:
    return await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))


def _parse_allowlist() -> list[str]:
    raw = (settings.SCAN_ALLOWED_TARGETS or "").strip()
    if not raw:
        return []
    values = [item.strip() for chunk in raw.split(";") for item in chunk.split(",")]
    return [item for item in values if item]


def _target_in_allowlist(target: str, allowlist: list[str]) -> bool:
    if not allowlist:
        return True
    target_text = (target or "").strip()
    if target_text in allowlist:
        return True
    try:
        if "/" in target_text:
            target_network = ip_network(target_text, strict=False)
            return any(target_network.subnet_of(ip_network(rule, strict=False)) for rule in allowlist if "/" in rule)
        target_ip = ip_address(target_text)
        return any(target_ip in ip_network(rule, strict=False) for rule in allowlist if "/" in rule)
    except Exception:
        return False


def _in_maintenance_window(now_utc: datetime) -> bool:
    window = (settings.SCAN_MAINTENANCE_WINDOW_UTC or "").strip()
    if not window:
        return True
    try:
        start_raw, end_raw = [part.strip() for part in window.split("-", 1)]
        start_h, start_m = [int(v) for v in start_raw.split(":", 1)]
        end_h, end_m = [int(v) for v in end_raw.split(":", 1)]
    except Exception:
        return False

    now_minutes = now_utc.hour * 60 + now_utc.minute
    start_minutes = start_h * 60 + start_m
    end_minutes = end_h * 60 + end_m
    if start_minutes <= end_minutes:
        return start_minutes <= now_minutes <= end_minutes
    return now_minutes >= start_minutes or now_minutes <= end_minutes


async def _check_scan_rate_limit(db: AsyncSession) -> bool:
    max_per_hour = int(settings.SCAN_RATE_LIMIT_PER_HOUR or 0)
    if max_per_hour <= 0:
        return True
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    created_last_hour = (
        await db.execute(select(func.count(ScanJob.id)).where(ScanJob.created_at >= since))
    ).scalar() or 0
    return int(created_last_hour) < max_per_hour


@router.post("", response_model=ScanJobOut, status_code=201)
async def create_scan(body: ScanJobCreate, db: AsyncSession = Depends(get_db)):
    """Create a scan job and enqueue it for the arq worker."""
    if not settings.SCAN_ENGINE_ENABLED:
        raise HTTPException(
            status_code=503,
            detail="Scan engine is disabled. Enable SCAN_ENGINE_ENABLED after scan worker implementation is complete.",
        )
    allowlist = _parse_allowlist()
    if not _target_in_allowlist(body.target, allowlist):
        raise HTTPException(
            status_code=403,
            detail="Target not allowed by SCAN_ALLOWED_TARGETS policy.",
        )
    if not _in_maintenance_window(datetime.now(timezone.utc)):
        raise HTTPException(
            status_code=423,
            detail="Scan creation blocked outside SCAN_MAINTENANCE_WINDOW_UTC.",
        )
    if not await _check_scan_rate_limit(db):
        raise HTTPException(
            status_code=429,
            detail="Scan rate limit reached for the last hour (SCAN_RATE_LIMIT_PER_HOUR).",
        )
    if not is_target_host_count_allowed(body.target, body.target_type):
        raise HTTPException(
            status_code=422,
            detail=(
                "Target exceeds SCAN_MAX_TARGET_HOSTS policy. "
                f"Limit={get_target_host_count_limit()} hosts."
            ),
        )

    scan_job = ScanJob(
        target=body.target,
        target_type=body.target_type,
        target_value=body.target,
        profile=body.profile,
        threads=body.threads,
        config={**body.config, "credential_ids": body.credential_ids},
        status="pending",
    )
    db.add(scan_job)
    await db.commit()
    await db.refresh(scan_job)

    if settings.SCAN_EXECUTOR_MODE.strip().lower() == "container":
        try:
            pool = await _get_arq_pool()
            arq_job = await pool.enqueue_job("run_scan_job", scan_job.id)
            scan_job.arq_job_id = arq_job.job_id
            await db.commit()
            await pool.close()
        except Exception as e:
            # Job is created in DB even if arq fails and can be retried.
            scan_job.error_message = f"Failed to enqueue: {e}"
            await db.commit()

    return scan_job


@router.get("", response_model=list[ScanJobOut])
async def list_scans(
    status: str | None = None,
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
):
    """List scan jobs, optionally filtered by status."""
    query = select(ScanJob).order_by(ScanJob.created_at.desc()).limit(limit)
    if status:
        query = query.where(ScanJob.status == status)
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/{scan_id}", response_model=ScanJobOut)
async def get_scan(scan_id: int, db: AsyncSession = Depends(get_db)):
    """Get scan job detail including progress counters."""
    job = (await db.execute(select(ScanJob).where(ScanJob.id == scan_id))).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Scan job not found")
    return job



