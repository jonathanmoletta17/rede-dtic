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

from app.services.ad_ldap_service import ActiveDirectoryLDAPService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe LDAP/LDAPS access to Active Directory")
    parser.add_argument("--output", help="Optional output JSON file")
    parser.add_argument("--sample-limit", type=int, default=None, help="Maximum sample users/groups to fetch")
    args = parser.parse_args()

    try:
        summary = ActiveDirectoryLDAPService.probe_access(sample_limit=args.sample_limit)
        summary["generated_at"] = datetime.now(timezone.utc).isoformat()
        payload = json.dumps(summary, indent=2, ensure_ascii=False)
        print(payload)
        if args.output:
            output_path = pathlib.Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(payload + "\n", encoding="utf-8")
        return 0
    except Exception as exc:
        error = {
            "status": "error",
            "message": str(exc),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        payload = json.dumps(error, indent=2, ensure_ascii=False)
        print(payload)
        if args.output:
            output_path = pathlib.Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(payload + "\n", encoding="utf-8")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
