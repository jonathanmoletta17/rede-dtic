#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPENSEARCH_URL="${OPENSEARCH_URL:-http://localhost:9200}"
OPENSEARCH_USERNAME="${OPENSEARCH_USERNAME:-}"
OPENSEARCH_PASSWORD="${OPENSEARCH_PASSWORD:-}"

AUTH_ARGS=()
if [[ -n "${OPENSEARCH_USERNAME}" && -n "${OPENSEARCH_PASSWORD}" ]]; then
  AUTH_ARGS=(-u "${OPENSEARCH_USERNAME}:${OPENSEARCH_PASSWORD}")
fi

echo "[bootstrap] applying ISM policy..."
curl -sS "${AUTH_ARGS[@]}" \
  -H "Content-Type: application/json" \
  -X PUT "${OPENSEARCH_URL}/_plugins/_ism/policies/xdr-telemetry-policy" \
  --data-binary "@${SCRIPT_DIR}/policy-hot-warm-delete.json" >/dev/null

echo "[bootstrap] applying index templates..."
curl -sS "${AUTH_ARGS[@]}" \
  -H "Content-Type: application/json" \
  -X PUT "${OPENSEARCH_URL}/_index_template/xdr-flow-template" \
  --data-binary "@${SCRIPT_DIR}/template-flow.json" >/dev/null

curl -sS "${AUTH_ARGS[@]}" \
  -H "Content-Type: application/json" \
  -X PUT "${OPENSEARCH_URL}/_index_template/xdr-nsm-template" \
  --data-binary "@${SCRIPT_DIR}/template-nsm.json" >/dev/null

curl -sS "${AUTH_ARGS[@]}" \
  -H "Content-Type: application/json" \
  -X PUT "${OPENSEARCH_URL}/_index_template/xdr-endpoint-template" \
  --data-binary "@${SCRIPT_DIR}/template-endpoint.json" >/dev/null

curl -sS "${AUTH_ARGS[@]}" \
  -H "Content-Type: application/json" \
  -X PUT "${OPENSEARCH_URL}/_index_template/xdr-dhcp-template" \
  --data-binary "@${SCRIPT_DIR}/template-dhcp.json" >/dev/null

curl -sS "${AUTH_ARGS[@]}" \
  -H "Content-Type: application/json" \
  -X PUT "${OPENSEARCH_URL}/_index_template/xdr-dns-template" \
  --data-binary "@${SCRIPT_DIR}/template-dns.json" >/dev/null

echo "[bootstrap] done."
