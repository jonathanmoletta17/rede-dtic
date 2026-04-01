from __future__ import annotations

import argparse
import json
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def get_json(base_url: str, path: str, params: dict[str, str]) -> dict:
    query = urlencode(params)
    url = f"{base_url.rstrip('/')}{path}"
    if query:
        url = f"{url}?{query}"
    request = Request(url, headers={"Accept": "application/json"})
    with urlopen(request, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate phase-1 production telemetry sources.")
    parser.add_argument("--api-base", default="http://127.0.0.1:8099/api/v1")
    parser.add_argument("--environment", default="prod", choices=["prod", "lab", "all"])
    parser.add_argument("--view", default="operational", choices=["operational", "audit"])
    parser.add_argument("--max-minutes-since-doc", type=float, default=5.0)
    args = parser.parse_args()

    try:
        status = get_json(args.api_base, "/telemetry/status", {"environment": args.environment, "view": args.view})
        coverage = get_json(args.api_base, "/telemetry/coverage", {"environment": args.environment})
        sources = get_json(args.api_base, "/telemetry/sources", {"environment": args.environment, "view": args.view})
    except (HTTPError, URLError, TimeoutError) as exc:
        print(f"validation_error={exc}", file=sys.stderr)
        return 1

    source_items = list(sources.get("items", []))
    healthy = [item for item in source_items if item.get("quality_status") == "healthy"]
    stale = [item for item in source_items if item.get("quality_status") == "stale"]
    offline = [item for item in source_items if item.get("quality_status") == "offline"]
    clock_skew = [item for item in source_items if item.get("quality_status") == "clock_skew"]

    required_sources = ("flow", "dhcp", "dns")
    source_gate: dict[str, dict[str, object]] = {}
    gate_errors: list[str] = []
    for source_type in required_sources:
        source = next((item for item in source_items if item.get("source_type") == source_type), None)
        if source is None:
            source_gate[source_type] = {"present": False, "healthy": False, "fresh_docs": False}
            gate_errors.append(f"{source_type}:missing")
            continue

        minutes_since_doc = source.get("minutes_since_last_new_doc")
        if isinstance(minutes_since_doc, (int, float)):
            fresh_docs = float(minutes_since_doc) <= float(args.max_minutes_since_doc)
        else:
            fresh_docs = False
        healthy_q = source.get("quality_status") == "healthy"
        source_gate[source_type] = {
            "present": True,
            "sensor_id": source.get("sensor_id"),
            "quality_status": source.get("quality_status"),
            "healthy": healthy_q,
            "minutes_since_last_new_doc": minutes_since_doc,
            "fresh_docs": fresh_docs,
        }
        if not healthy_q:
            gate_errors.append(f"{source_type}:quality={source.get('quality_status')}")
        if not fresh_docs:
            gate_errors.append(f"{source_type}:minutes_since_last_new_doc={minutes_since_doc}")

    result = {
        "environment": args.environment,
        "view": args.view,
        "opensearch_reachable": status.get("opensearch_reachable"),
        "dataprepper_reachable": status.get("dataprepper_reachable"),
        "total_sources": len(source_items),
        "healthy_sources": len(healthy),
        "stale_sources": len(stale),
        "offline_sources": len(offline),
        "clock_skew_sources": len(clock_skew),
        "coverage_pct": coverage.get("coverage_pct"),
        "assets_with_signal_24h": coverage.get("assets_with_signal_24h"),
        "total_assets": coverage.get("total_assets"),
        "status_api_snapshot": {
            "total_sources": status.get("total_sources"),
            "healthy_sources": status.get("healthy_sources"),
            "stale_sources": status.get("stale_sources"),
            "offline_sources": status.get("offline_sources"),
        },
        "healthy_source_ids": [f"{item.get('source_type')}:{item.get('sensor_id')}" for item in healthy],
        "stale_source_ids": [f"{item.get('source_type')}:{item.get('sensor_id')}" for item in stale],
        "offline_source_ids": [f"{item.get('source_type')}:{item.get('sensor_id')}" for item in offline],
        "clock_skew_source_ids": [f"{item.get('source_type')}:{item.get('sensor_id')}" for item in clock_skew],
        "wave0_gate": {
            "max_minutes_since_doc": args.max_minutes_since_doc,
            "required_sources": source_gate,
            "pass": len(gate_errors) == 0 and len(clock_skew) == 0,
            "errors": gate_errors,
        },
    }
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
