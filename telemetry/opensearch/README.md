# OpenSearch Bootstrap (Templates + Retention)

This folder contains baseline bootstrap assets for telemetry indices:

- `policy-hot-warm-delete.json`: default retention policy.
- `template-flow.json`: index template for flow telemetry.
- `template-nsm.json`: index template for Zeek/Suricata telemetry.
- `template-endpoint.json`: index template for endpoint telemetry.
- `template-dhcp.json`: index template for DHCP discovery telemetry.
- `template-dns.json`: index template for DNS discovery telemetry.
- `bootstrap_templates.sh`: applies policy and templates to OpenSearch.

## Usage

```bash
cd telemetry/opensearch
OPENSEARCH_URL=http://localhost:9200 ./bootstrap_templates.sh
```

Optional auth:

```bash
OPENSEARCH_URL=https://opensearch.local:9200 \
OPENSEARCH_USERNAME=admin \
OPENSEARCH_PASSWORD=admin \
./bootstrap_templates.sh
```
