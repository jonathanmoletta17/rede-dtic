#!/bin/sh
set -eu

BROKERS="${REDPANDA_BOOTSTRAP_SERVERS:-redpanda:9092}"

create_topic() {
  NAME="$1"
  RETENTION="$2"
  rpk topic create "$NAME" \
    --brokers "$BROKERS" \
    --partitions 3 \
    --replicas 1 \
    --config retention.ms="$RETENTION" \
    --config cleanup.policy=delete \
    || true
}

# raw: 7d, norm: 14d, dlq: 30d
create_topic "xdr.raw.flow" "604800000"
create_topic "xdr.raw.dhcp" "604800000"
create_topic "xdr.raw.dns" "604800000"

create_topic "xdr.norm.flow" "1209600000"
create_topic "xdr.norm.dhcp" "1209600000"
create_topic "xdr.norm.dns" "1209600000"

create_topic "xdr.dlq" "2592000000"

echo "Redpanda topics ensured."
