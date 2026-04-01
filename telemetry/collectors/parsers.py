from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from typing import Any
from zoneinfo import ZoneInfo


SYSLOG_DHCP_RE = re.compile(
    r"^(?P<stamp>[A-Z][a-z]{2}\s+\d+\s+\d{2}:\d{2}:\d{2})\s+(?:\S+\s+)?dhcpd(?:\[\d+\])?:\s+"
    r"(?P<action>DHCPACK|DHCPOFFER|DHCPREQUEST|DHCPRELEASE|DHCPDECLINE|DHCPNAK)\s+"
    r"(?:on|for)\s+(?P<ip>[0-9A-Fa-f:.]+)\s+(?:to|from)\s+(?P<mac>[0-9A-Fa-f:-]{11,})"
    r"(?:\s+\((?P<hostname>[^)]*)\))?.*$"
)

DNS_BIND_RE = re.compile(
    r"^(?P<stamp>\d{1,2}-[A-Z][a-z]{2}-\d{4}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s+queries: info: client\s+"
    r"(?:@\S+\s+)?(?P<client_ip>[0-9A-Fa-f:.]+)#\d+(?:\s+\((?P<client_name>[^)]*)\))?:\s+query:\s+"
    r"(?P<query_name>\S+)\s+\S+\s+(?P<record_type>[A-Z0-9]+)(?:\s+.*)?$"
)

DNS_SYSLOG_RE = re.compile(
    r"^(?P<stamp>[A-Z][a-z]{2}\s+\d+\s+\d{2}:\d{2}:\d{2})\s+(?:\S+\s+)?named(?:\[\d+\])?:\s+client\s+"
    r"(?:@\S+\s+)?(?P<client_ip>[0-9A-Fa-f:.]+)#\d+(?:\s+\((?P<client_name>[^)]*)\))?:\s+query:\s+"
    r"(?P<query_name>\S+)\s+\S+\s+(?P<record_type>[A-Z0-9]+)(?:\s+.*)?$"
)
SYSLOG_PRI_PREFIX_RE = re.compile(r"^<\d+>")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _collector_timezone() -> timezone | ZoneInfo:
    raw = (os.getenv("COLLECTOR_TIMEZONE") or "UTC").strip()
    try:
        return ZoneInfo(raw)
    except Exception:
        return timezone.utc


def normalize_mac(value: str | None) -> str | None:
    if not value:
        return None
    text = re.sub(r"[^0-9A-Fa-f]", "", value).lower()
    if len(text) != 12:
        return value.strip().lower()
    return ":".join(text[index:index + 2] for index in range(0, 12, 2))


def normalize_ip(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(ip_address(value.strip()))
    except ValueError:
        return None


def short_hostname(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip().lower().rstrip(".")
    if not text:
        return None
    return text.split(".", 1)[0]


def strip_syslog_pri(value: str) -> str:
    return SYSLOG_PRI_PREFIX_RE.sub("", value, count=1).lstrip()


def parse_timestamp(text: str, *, yearless: bool = False) -> datetime | None:
    raw = text.strip()
    if not raw:
        return None
    formats = (
        ("%d-%b-%Y %H:%M:%S.%f", False),
        ("%d-%b-%Y %H:%M:%S", False),
        ("%b %d %H:%M:%S", True),
    )
    for fmt, needs_yearless in formats:
        if yearless != needs_yearless:
            continue
        try:
            parsed = datetime.strptime(raw, fmt)
            source_tz = _collector_timezone()
            if needs_yearless:
                now = _utc_now()
                local_now = now.astimezone(source_tz)
                parsed = parsed.replace(year=local_now.year)
                candidate = parsed.replace(tzinfo=source_tz).astimezone(timezone.utc)
                if candidate > now + timedelta(days=1):
                    parsed = parsed.replace(year=now.year - 1)
            return parsed.replace(tzinfo=source_tz).astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def make_source_record_uid(source_name: str, file_path: str, line_number: int, raw_line: str) -> str:
    digest = hashlib.sha1(f"{source_name}|{file_path}|{line_number}|{raw_line}".encode("utf-8")).hexdigest()
    return digest


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def build_base_document(
    *,
    meta: dict[str, Any],
    observed_at: datetime,
    source_record_uid: str,
    file_path: str,
    raw_line: str,
) -> dict[str, Any]:
    document: dict[str, Any] = {
        "@timestamp": observed_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "environment": meta["environment"],
        "tenant": meta.get("tenant"),
        "site": meta.get("site"),
        "segment": meta.get("segment"),
        "source_system": meta["source_system"],
        "source_record_uid": source_record_uid,
        "sensor_id": meta["sensor_id"],
        "collector_id": meta["collector_id"],
        "observer": {
            "name": meta["sensor_id"],
            "hostname": meta["collector_id"],
        },
        "edge": {
            "input_file": file_path,
            "raw_line": raw_line.rstrip("\n"),
            "parser_mode": meta["mode"],
        },
    }
    return {key: value for key, value in document.items() if value is not None}


def parse_dhcp_line(
    *,
    line: str,
    file_path: str,
    line_number: int,
    meta: dict[str, Any],
) -> dict[str, Any] | None:
    raw_line = line.strip()
    if not raw_line:
        return None
    raw = strip_syslog_pri(raw_line)

    mode = meta["mode"]
    if mode == "jsonl":
        payload = json.loads(raw)
        observed_at = parse_timestamp(str(payload.get("@timestamp") or payload.get("observed_at") or ""), yearless=False) or _utc_now()
        uid = str(payload.get("source_record_uid") or make_source_record_uid("dhcp", file_path, line_number, raw_line))
        base = build_base_document(meta=meta, observed_at=observed_at, source_record_uid=uid, file_path=file_path, raw_line=raw_line)
        return deep_merge(base, payload)

    if mode == "windows_dhcp_csv":
        row = next(csv.reader([raw]))
        if not row or row[0].lower() == "id":
            return None
        if len(row) < 7:
            return None
        observed_at = parse_timestamp(f"{row[1]} {row[2]}", yearless=False)
        if observed_at is None:
            try:
                observed_at = datetime.strptime(f"{row[1]} {row[2]}", "%m/%d/%y %H:%M:%S").replace(tzinfo=timezone.utc)
            except ValueError:
                observed_at = _utc_now()
        hostname = row[5].strip().lower() or None
        ip_value = normalize_ip(row[4])
        mac_value = normalize_mac(row[6])
        if not ip_value or not mac_value:
            return None
        action = row[3].strip().lower() or None
        uid = make_source_record_uid("dhcp", file_path, line_number, raw_line)
        base = build_base_document(meta=meta, observed_at=observed_at, source_record_uid=uid, file_path=file_path, raw_line=raw_line)
        payload = {
            "event": {"action": action},
            "host": {"name": hostname, "mac": mac_value},
            "client": {"ip": ip_value, "mac": mac_value},
            "dhcp": {
                "client": {"ip": ip_value, "mac": mac_value},
                "server": {"ip": meta.get("server_ip")},
                "relay": {"ip": meta.get("relay_ip")},
                "lease_state": action,
            },
            "asset_key": hostname or ip_value,
        }
        return deep_merge(base, payload)

    match = SYSLOG_DHCP_RE.match(raw)
    if not match:
        return None
    observed_at = parse_timestamp(match.group("stamp"), yearless=True) or _utc_now()
    action = match.group("action").lower()
    hostname = short_hostname(match.group("hostname"))
    ip_value = normalize_ip(match.group("ip"))
    mac_value = normalize_mac(match.group("mac"))
    if not ip_value or not mac_value:
        return None
    lease_state = {
        "dhcpack": "active",
        "dhcpoffer": "offered",
        "dhcprequest": "requested",
        "dhcprelease": "released",
        "dhcpdecline": "declined",
        "dhcpnak": "denied",
    }.get(action, action)
    uid = make_source_record_uid("dhcp", file_path, line_number, raw_line)
    base = build_base_document(meta=meta, observed_at=observed_at, source_record_uid=uid, file_path=file_path, raw_line=raw_line)
    payload = {
        "event": {"action": lease_state},
        "host": {"name": hostname, "mac": mac_value},
        "client": {"ip": ip_value, "mac": mac_value},
        "dhcp": {
            "client": {"ip": ip_value, "mac": mac_value},
            "server": {"ip": meta.get("server_ip")},
            "relay": {"ip": meta.get("relay_ip")},
            "lease_state": lease_state,
        },
        "asset_key": hostname or ip_value,
    }
    return deep_merge(base, payload)


def parse_dns_line(
    *,
    line: str,
    file_path: str,
    line_number: int,
    meta: dict[str, Any],
) -> dict[str, Any] | None:
    raw_line = line.strip()
    if not raw_line:
        return None
    raw = strip_syslog_pri(raw_line)

    mode = meta["mode"]
    if mode == "jsonl":
        payload = json.loads(raw)
        observed_at = parse_timestamp(str(payload.get("@timestamp") or payload.get("observed_at") or ""), yearless=False) or _utc_now()
        uid = str(payload.get("source_record_uid") or make_source_record_uid("dns", file_path, line_number, raw_line))
        base = build_base_document(meta=meta, observed_at=observed_at, source_record_uid=uid, file_path=file_path, raw_line=raw_line)
        return deep_merge(base, payload)

    is_syslog = bool(DNS_SYSLOG_RE.match(raw))
    match = DNS_BIND_RE.match(raw) or DNS_SYSLOG_RE.match(raw)
    if not match:
        return None
    observed_at = parse_timestamp(match.group("stamp"), yearless=is_syslog) or _utc_now()
    client_ip = normalize_ip(match.group("client_ip"))
    query_name = match.group("query_name").strip().lower().rstrip(".")
    record_type = match.group("record_type").strip().upper()
    hostname = short_hostname(match.group("client_name")) or short_hostname(query_name)
    uid = make_source_record_uid("dns", file_path, line_number, raw_line)
    base = build_base_document(meta=meta, observed_at=observed_at, source_record_uid=uid, file_path=file_path, raw_line=raw_line)
    payload = {
        "source": {"ip": client_ip},
        "host": {"name": hostname},
        "dns": {
            "question": {"name": query_name, "type": record_type},
            "response_code": None,
            "answers": [],
        },
        "asset_key": hostname or query_name,
        "fqdn": query_name if "." in query_name else None,
    }
    return deep_merge(base, payload)


def parse_flow_line(
    *,
    line: str,
    file_path: str,
    line_number: int,
    meta: dict[str, Any],
) -> dict[str, Any] | None:
    raw = line.strip()
    if not raw:
        return None
    payload = json.loads(raw)
    observed_at = parse_timestamp(str(payload.get("@timestamp") or payload.get("observed_at") or ""), yearless=False) or _utc_now()
    uid = str(payload.get("source_record_uid") or make_source_record_uid("flow", file_path, line_number, raw))
    base = build_base_document(meta=meta, observed_at=observed_at, source_record_uid=uid, file_path=file_path, raw_line=raw)

    source_ip = normalize_ip(
        payload.get("src_ip")
        or (payload.get("source") or {}).get("ip")
        or (payload.get("client") or {}).get("ip")
    )
    destination_ip = normalize_ip(
        payload.get("dst_ip")
        or (payload.get("destination") or {}).get("ip")
        or (payload.get("server") or {}).get("ip")
    )
    if not source_ip or not destination_ip:
        return None

    hostname = short_hostname(
        payload.get("hostname")
        or payload.get("asset_key")
        or (payload.get("host") or {}).get("name")
    )
    mac_value = normalize_mac(
        payload.get("mac_address")
        or (payload.get("host") or {}).get("mac")
        or (payload.get("source") or {}).get("mac")
    )
    generated = {
        "source": {
            "ip": source_ip,
            "port": payload.get("src_port") or (payload.get("source") or {}).get("port"),
            "bytes": payload.get("bytes_out") or (payload.get("source") or {}).get("bytes"),
            "packets": payload.get("packets_out") or (payload.get("source") or {}).get("packets"),
        },
        "destination": {
            "ip": destination_ip,
            "port": payload.get("dst_port") or (payload.get("destination") or {}).get("port"),
            "bytes": payload.get("bytes_in") or (payload.get("destination") or {}).get("bytes"),
            "packets": payload.get("packets_in") or (payload.get("destination") or {}).get("packets"),
        },
        "network": {
            "transport": payload.get("transport") or payload.get("protocol") or (payload.get("network") or {}).get("transport"),
            "protocol": payload.get("protocol") or (payload.get("network") or {}).get("protocol"),
        },
        "event": {
            "action": payload.get("action") or (payload.get("event") or {}).get("action"),
        },
        "host": {
            "name": hostname,
            "mac": mac_value,
        },
        "asset_key": payload.get("asset_key") or hostname or source_ip,
        "identity_key": payload.get("identity_key"),
        "fqdn": payload.get("fqdn"),
        "vlan": payload.get("vlan"),
    }
    return deep_merge(deep_merge(base, generated), payload)
