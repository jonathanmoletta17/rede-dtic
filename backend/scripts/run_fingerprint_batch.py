#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import sys
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable


BACKEND_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import Select, select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.config import settings  # noqa: E402
from app.models.asset import Asset  # noqa: E402
from app.services.fingerprint_service import FingerprintService  # noqa: E402
from app.services.glpi_agent_inventory_service import GLPIAgentInventoryService  # noqa: E402
from app.services.snmp_enrichment_service import SNMPEnrichmentService  # noqa: E402
from app.services.wmi_enrichment_service import WMIEnrichmentService  # noqa: E402


Collector = Callable[[AsyncSession, int], Awaitable[dict[str, Any]]]


async def _list_target_assets(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    source: str | None,
    asset_ids: list[int] | None,
    tenant: str | None,
    limit: int | None,
) -> list[int]:
    async with session_factory() as db:
        stmt: Select[tuple[Asset]] = select(Asset).order_by(Asset.id.asc())
        if asset_ids:
            stmt = stmt.where(Asset.id.in_(asset_ids))
        if source:
            stmt = stmt.where(Asset.source == source)
        if tenant:
            stmt = stmt.where(Asset.tenant == tenant)
        if limit:
            stmt = stmt.limit(limit)
        assets = (await db.execute(stmt)).scalars().all()
        for asset in assets:
            await FingerprintService.ensure_collection_state_for_asset(db, asset, commit=False)
        if assets:
            await db.commit()
        return [int(asset.id) for asset in assets]


async def _run_protocol_batch(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    protocol: str,
    asset_ids: list[int],
    concurrency: int,
    tenant: str | None,
) -> list[dict[str, Any]]:
    semaphore = asyncio.Semaphore(max(1, concurrency))

    async def run_one(asset_id: int) -> dict[str, Any]:
        async with semaphore:
            async with session_factory() as db:
                if protocol == "snmp":
                    result = await SNMPEnrichmentService.collect_asset(db, asset_id)
                    await FingerprintService.refresh_asset_fingerprint(db, asset_id)
                    return result
                if protocol == "wmi":
                    result = await WMIEnrichmentService.collect_asset(db, asset_id)
                    await FingerprintService.refresh_asset_fingerprint(db, asset_id)
                    return result
                raise ValueError(f"unsupported_asset_protocol:{protocol}")

    if protocol == "glpi_agent":
        if not tenant:
            raise ValueError("tenant_required_for_glpi_agent")
        async with session_factory() as db:
            result = await GLPIAgentInventoryService.ingest_tenant(db, tenant)
        return [result]

    return list(await asyncio.gather(*(run_one(asset_id) for asset_id in asset_ids)))


async def run_batch(
    *,
    protocol: str,
    source: str | None,
    asset_ids: list[int] | None,
    tenant: str | None,
    limit: int | None,
    concurrency: int,
) -> dict[str, Any]:
    engine = create_async_engine(settings.DATABASE_URL)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        target_asset_ids = await _list_target_assets(
            session_factory,
            source=source,
            asset_ids=asset_ids,
            tenant=tenant,
            limit=limit,
        )
        results = await _run_protocol_batch(
            session_factory,
            protocol=protocol,
            asset_ids=target_asset_ids,
            concurrency=concurrency,
            tenant=tenant,
        )
        status_counts = Counter(str(result.get("status", "unknown")) for result in results)
        return {
            "executed_at": datetime.now(timezone.utc).isoformat(),
            "protocol": protocol,
            "source": source,
            "tenant": tenant,
            "target_asset_ids": target_asset_ids,
            "target_asset_count": len(target_asset_ids),
            "status_counts": dict(status_counts),
            "results": results,
        }
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a controlled fingerprint collection batch against xdr_db assets.")
    parser.add_argument("--protocol", required=True, choices=("snmp", "wmi", "glpi_agent"))
    parser.add_argument("--source", help="Optional asset source filter, e.g. network_scan")
    parser.add_argument("--tenant", help="Optional tenant filter; required for glpi_agent")
    parser.add_argument("--asset-id", action="append", type=int, dest="asset_ids", help="Explicit asset id; repeatable")
    parser.add_argument("--limit", type=int, help="Optional hard limit after filtering")
    parser.add_argument("--concurrency", type=int, default=4, help="Parallel collectors to run")
    parser.add_argument("--output", help="Optional JSON output file")
    args = parser.parse_args()

    try:
        payload = asyncio.run(
            run_batch(
                protocol=args.protocol,
                source=args.source,
                asset_ids=args.asset_ids,
                tenant=args.tenant,
                limit=args.limit,
                concurrency=args.concurrency,
            )
        )
        rendered = json.dumps(payload, indent=2, ensure_ascii=False)
        print(rendered)
        if args.output:
            output_path = pathlib.Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(rendered + "\n", encoding="utf-8")
        return 0
    except Exception as exc:
        payload = {
            "executed_at": datetime.now(timezone.utc).isoformat(),
            "status": "error",
            "message": str(exc),
        }
        rendered = json.dumps(payload, indent=2, ensure_ascii=False)
        print(rendered)
        if args.output:
            output_path = pathlib.Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(rendered + "\n", encoding="utf-8")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
