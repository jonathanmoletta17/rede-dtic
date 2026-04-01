#!/usr/bin/env bash
set -euo pipefail

DATAPREPPER_BASE="${DATAPREPPER_BASE:-http://localhost}"
ENVIRONMENT="${ENVIRONMENT:-lab}"
TENANT="${TENANT:-dtic}"
SITE="${SITE:-validation}"
SEGMENT="${SEGMENT:-validation}"
SOURCE_PREFIX="${SOURCE_PREFIX:-codex-e2e}"

ASSET_HOST="${ASSET_HOST:-ws-sc-pp-391603}"
ASSET_IP="${ASSET_IP:-10.72.28.91}"
ASSET_MAC="${ASSET_MAC:-00:11:22:33:44:55}"
CLIENT_IP="${CLIENT_IP:-10.72.28.91}"
DNS_NAME="${DNS_NAME:-${ASSET_HOST}.intra.rs.gov.br}"

NOW="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"

curl -sS -X POST "${DATAPREPPER_BASE}:2021/flow" -H "Content-Type: application/json" -d "[
{
  \"@timestamp\": \"${NOW}\",
  \"environment\": \"${ENVIRONMENT}\",
  \"tenant\": \"${TENANT}\",
  \"site\": \"${SITE}\",
  \"segment\": \"${SEGMENT}\",
  \"source_system\": \"${SOURCE_PREFIX}-flow\",
  \"sensor_id\": \"${SOURCE_PREFIX}-flow-01\",
  \"collector_id\": \"${SOURCE_PREFIX}\",
  \"asset_key\": \"${ASSET_HOST}\",
  \"source\": {\"ip\": \"${ASSET_IP}\", \"port\": 52344, \"bytes\": 2048},
  \"destination\": {\"ip\": \"104.26.10.78\", \"port\": 443, \"bytes\": 8192},
  \"network\": {\"transport\": \"tcp\"},
  \"event\": {\"action\": \"allow\"},
  \"host\": {\"name\": \"${ASSET_HOST}\", \"mac\": \"${ASSET_MAC}\"}
}
]" >/dev/null

curl -sS -X POST "${DATAPREPPER_BASE}:2025/dhcp" -H "Content-Type: application/json" -d "[
{
  \"@timestamp\": \"${NOW}\",
  \"environment\": \"${ENVIRONMENT}\",
  \"tenant\": \"${TENANT}\",
  \"site\": \"${SITE}\",
  \"segment\": \"${SEGMENT}\",
  \"source_system\": \"${SOURCE_PREFIX}-dhcp\",
  \"sensor_id\": \"${SOURCE_PREFIX}-dhcp-01\",
  \"collector_id\": \"${SOURCE_PREFIX}\",
  \"host\": {\"name\": \"${ASSET_HOST}\", \"mac\": \"${ASSET_MAC}\"},
  \"client\": {\"ip\": \"${ASSET_IP}\", \"mac\": \"${ASSET_MAC}\"},
  \"dhcp\": {
    \"client\": {\"ip\": \"${ASSET_IP}\", \"mac\": \"${ASSET_MAC}\"},
    \"server\": {\"ip\": \"10.72.0.1\"},
    \"lease_state\": \"active\"
  }
}
]" >/dev/null

curl -sS -X POST "${DATAPREPPER_BASE}:2026/dns" -H "Content-Type: application/json" -d "[
{
  \"@timestamp\": \"${NOW}\",
  \"environment\": \"${ENVIRONMENT}\",
  \"tenant\": \"${TENANT}\",
  \"site\": \"${SITE}\",
  \"segment\": \"${SEGMENT}\",
  \"source_system\": \"${SOURCE_PREFIX}-dns\",
  \"sensor_id\": \"${SOURCE_PREFIX}-dns-01\",
  \"collector_id\": \"${SOURCE_PREFIX}\",
  \"source\": {\"ip\": \"${CLIENT_IP}\"},
  \"host\": {\"name\": \"${ASSET_HOST}\"},
  \"dns\": {
    \"question\": {\"name\": \"${DNS_NAME}\", \"type\": \"A\"},
    \"response_code\": \"NOERROR\",
    \"answers\": [
      {\"data\": \"${ASSET_IP}\", \"type\": \"A\", \"ttl\": 300}
    ]
  }
}
]" >/dev/null

echo "Sample observation events sent: flow, dhcp, dns"
