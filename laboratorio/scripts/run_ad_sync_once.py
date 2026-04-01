#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from datetime import datetime, timezone


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.config import settings  # noqa: E402
from app.services.ad_ldap_service import ActiveDirectoryLDAPService  # noqa: E402


async def run_sync(*, dry_run: bool) -> dict:
    engine = create_async_engine(settings.DATABASE_URL)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as db:
            result = await ActiveDirectoryLDAPService.sync_directory(db, dry_run=dry_run)
            return {
                "executed_at": datetime.now(timezone.utc).isoformat(),
                **result,
            }
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a one-shot Active Directory sync into xdr_db")
    parser.add_argument("--dry-run", action="store_true", help="Validate and count without committing to xdr_db")
    parser.add_argument("--output", help="Optional JSON output file")
    args = parser.parse_args()

    try:
        import asyncio

        payload = asyncio.run(run_sync(dry_run=args.dry_run))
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
