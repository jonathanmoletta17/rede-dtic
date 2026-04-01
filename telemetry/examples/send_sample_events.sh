#!/usr/bin/env bash
set -euo pipefail

DATAPREPPER_BASE="${DATAPREPPER_BASE:-http://localhost}"

NOW="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"

curl -sS -X POST "${DATAPREPPER_BASE}:2021/flow" -H "Content-Type: application/json" -d "[
{
  \"@timestamp\": \"${NOW}\",
  \"tenant\": \"dtic\",
  \"site\": \"poa\",
  \"segment\": \"core\",
  \"asset_key\": \"cc-pc-ws1655946\",
  \"identity_key\": \"jonathan-moletta\",
  \"sensor\": {\"id\": \"core-flow-01\"},
  \"source\": {\"ip\": \"10.72.16.214\", \"port\": 52413, \"bytes\": 1200},
  \"destination\": {\"ip\": \"104.26.10.78\", \"port\": 443, \"bytes\": 4300},
  \"network\": {\"transport\": \"tcp\"},
  \"event\": {\"action\": \"allowed\"}
}
]" >/dev/null

curl -sS -X POST "${DATAPREPPER_BASE}:2024/endpoint" -H "Content-Type: application/json" -d "[
{
  \"@timestamp\": \"${NOW}\",
  \"tenant\": \"dtic\",
  \"site\": \"poa\",
  \"segment\": \"core\",
  \"host\": {\"name\": \"cc-pc-ws1655946\"},
  \"user\": {\"name\": \"jonathan-moletta\"},
  \"agent\": {\"id\": \"endpoint-agent-01\"},
  \"event\": {\"code\": \"4624\", \"action\": \"logon_success\"}
}
]" >/dev/null

echo "Sample telemetry events sent."
