from __future__ import annotations

import hashlib
import json
import logging
import queue
import socket
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from ipaddress import ip_address
from typing import Any, Callable

import netflow
from netflow.ipfix import IPFIXTemplateNotRecognized
from netflow.utils import UnknownExportVersion
from netflow.v9 import V9TemplateNotRecognized

from parsers import (
    build_base_document,
    deep_merge,
    normalize_ip,
    normalize_mac,
    parse_dhcp_line,
    parse_dns_line,
    short_hostname,
)


logger = logging.getLogger("phase1-edge-collector.live")

PROTOCOL_NAMES = {
    1: "icmp",
    6: "tcp",
    17: "udp",
    47: "gre",
    50: "esp",
    58: "icmpv6",
}


@dataclass
class LiveMetricsSnapshot:
    received: int
    datagrams_received: int
    parse_errors: int
    buffered: int


class BufferedDocumentSink:
    def __init__(self, source_name: str) -> None:
        self.source_name = source_name
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._lock = threading.Lock()
        self._received = 0
        self._datagrams_received = 0
        self._parse_errors = 0

    def push(self, document: dict[str, Any]) -> None:
        self._queue.put(document)
        with self._lock:
            self._received += 1

    def requeue(self, document: dict[str, Any]) -> None:
        self._queue.put(document)

    def mark_parse_error(self) -> None:
        with self._lock:
            self._parse_errors += 1

    def mark_datagram(self) -> None:
        with self._lock:
            self._datagrams_received += 1

    def drain(self, max_items: int) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        while len(items) < max_items:
            try:
                items.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return items

    def snapshot_and_reset(self) -> LiveMetricsSnapshot:
        with self._lock:
            snapshot = LiveMetricsSnapshot(
                received=self._received,
                datagrams_received=self._datagrams_received,
                parse_errors=self._parse_errors,
                buffered=self._queue.qsize(),
            )
            self._received = 0
            self._datagrams_received = 0
            self._parse_errors = 0
        return snapshot


class BaseUDPListener(threading.Thread):
    def __init__(self, *, name: str, host: str, port: int) -> None:
        super().__init__(name=name, daemon=True)
        self.host = host
        self.port = port
        self._stop_event = threading.Event()
        self._socket: socket.socket | None = None

    def stop(self) -> None:
        self._stop_event.set()
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass

    def run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.settimeout(1.0)
        self._socket = sock
        logger.info("%s listening on udp://%s:%s", self.name, self.host, self.port)
        try:
            while not self._stop_event.is_set():
                try:
                    payload, addr = sock.recvfrom(65535)
                except socket.timeout:
                    continue
                except OSError:
                    if self._stop_event.is_set():
                        break
                    raise
                self.handle_datagram(payload, addr)
        finally:
            try:
                sock.close()
            except OSError:
                pass

    def handle_datagram(self, payload: bytes, addr: tuple[str, int]) -> None:
        raise NotImplementedError


class SyslogUDPListener(BaseUDPListener):
    def __init__(
        self,
        *,
        name: str,
        host: str,
        port: int,
        meta: dict[str, Any],
        source_name: str,
        sink: BufferedDocumentSink,
        parser: Callable[..., dict[str, Any] | None],
    ) -> None:
        super().__init__(name=name, host=host, port=port)
        self.meta = dict(meta)
        self.source_name = source_name
        self.sink = sink
        self.parser = parser
        self._line_number = 0

    def handle_datagram(self, payload: bytes, addr: tuple[str, int]) -> None:
        self.sink.mark_datagram()
        text = payload.decode("utf-8", errors="replace")
        synthetic_path = f"udp://{addr[0]}:{self.port}"
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            self._line_number += 1
            try:
                document = self.parser(
                    line=line,
                    file_path=synthetic_path,
                    line_number=self._line_number,
                    meta=self.meta,
                )
            except Exception:
                logger.exception(
                    "syslog parse error source=%s exporter=%s:%s",
                    self.source_name,
                    addr[0],
                    addr[1],
                )
                self.sink.mark_parse_error()
                continue
            if document is None:
                continue
            observer = document.setdefault("observer", {})
            observer["ip"] = addr[0]
            self.sink.push(document)


class NetFlowUDPListener(BaseUDPListener):
    def __init__(
        self,
        *,
        name: str,
        host: str,
        port: int,
        config: Any,
        sink: BufferedDocumentSink,
    ) -> None:
        super().__init__(name=name, host=host, port=port)
        self.config = config
        self.sink = sink
        self._templates: dict[str, dict[int, Any]] = {"netflow": {}, "ipfix": {}}
        self._pending_packets: deque[tuple[bytes, tuple[str, int]]] = deque(maxlen=256)

    def handle_datagram(self, payload: bytes, addr: tuple[str, int]) -> None:
        self.sink.mark_datagram()
        if not self._try_parse_packet(payload, addr, allow_buffer=True):
            return
        if self._pending_packets:
            self._replay_pending()

    def _replay_pending(self) -> None:
        for _ in range(len(self._pending_packets)):
            payload, addr = self._pending_packets.popleft()
            if not self._try_parse_packet(payload, addr, allow_buffer=False):
                self._pending_packets.append((payload, addr))

    def _try_parse_packet(
        self,
        payload: bytes,
        addr: tuple[str, int],
        *,
        allow_buffer: bool,
    ) -> bool:
        try:
            export = netflow.parse_packet(payload, self._templates)
        except (V9TemplateNotRecognized, IPFIXTemplateNotRecognized):
            if allow_buffer:
                self._pending_packets.append((payload, addr))
            return False
        except UnknownExportVersion:
            logger.warning("unsupported netflow export from %s:%s", addr[0], addr[1])
            self.sink.mark_parse_error()
            return False
        except Exception:
            logger.exception("netflow parse error exporter=%s:%s", addr[0], addr[1])
            self.sink.mark_parse_error()
            return False

        observed_at = _export_observed_at(export)
        sequence = _export_sequence(export)
        version = _export_version(export)
        for index, flow in enumerate(getattr(export, "flows", []) or []):
            document = _build_flow_document(
                config=self.config,
                exporter_ip=addr[0],
                exporter_port=addr[1],
                observed_at=observed_at,
                version=version,
                sequence=sequence,
                flow_index=index,
                flow=flow,
            )
            if document is None:
                continue
            self.sink.push(document)
        return True


def create_dhcp_listener(config: Any, sink: BufferedDocumentSink) -> SyslogUDPListener:
    return SyslogUDPListener(
        name=f"dhcp-udp-{config.listen_port}",
        host=config.listen_host,
        port=config.listen_port,
        meta=config.meta,
        source_name="dhcp",
        sink=sink,
        parser=parse_dhcp_line,
    )


def create_dns_listener(config: Any, sink: BufferedDocumentSink) -> SyslogUDPListener:
    return SyslogUDPListener(
        name=f"dns-udp-{config.listen_port}",
        host=config.listen_host,
        port=config.listen_port,
        meta=config.meta,
        source_name="dns",
        sink=sink,
        parser=parse_dns_line,
    )


def create_flow_listener(config: Any, sink: BufferedDocumentSink) -> NetFlowUDPListener:
    return NetFlowUDPListener(
        name=f"flow-udp-{config.listen_port}",
        host=config.listen_host,
        port=config.listen_port,
        config=config,
        sink=sink,
    )


def _export_observed_at(export: Any) -> datetime:
    header = getattr(export, "header", None)
    timestamp = getattr(header, "timestamp", None)
    if isinstance(timestamp, (int, float)) and timestamp > 0:
        return datetime.fromtimestamp(timestamp, tz=timezone.utc)
    export_uptime = getattr(header, "export_uptime", None)
    if isinstance(export_uptime, (int, float)) and export_uptime > 1_000_000_000:
        return datetime.fromtimestamp(export_uptime, tz=timezone.utc)
    return datetime.now(timezone.utc)


def _export_sequence(export: Any) -> int | None:
    header = getattr(export, "header", None)
    for attribute in ("sequence", "sequence_number"):
        value = getattr(header, attribute, None)
        if isinstance(value, int):
            return value
    return None


def _export_version(export: Any) -> int | None:
    header = getattr(export, "header", None)
    value = getattr(header, "version", None)
    return value if isinstance(value, int) else None


def _flow_get(flow_data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in flow_data and flow_data[key] not in {None, ""}:
            return flow_data[key]
    return None


def _normalize_protocol(value: Any) -> str | None:
    if value in {None, ""}:
        return None
    if isinstance(value, int):
        return PROTOCOL_NAMES.get(value, str(value))
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return PROTOCOL_NAMES.get(int(text), text)
    return text.lower()


def _normalize_ip_like(value: Any) -> str | None:
    if value in {None, ""}:
        return None
    if isinstance(value, int):
        try:
            return str(ip_address(value))
        except ValueError:
            return None
    return normalize_ip(str(value))


def _make_flow_uid(
    *,
    source_system: str,
    exporter_ip: str,
    observed_at: datetime,
    sequence: int | None,
    flow_index: int,
    src_ip: str,
    dst_ip: str,
    src_port: int | None,
    dst_port: int | None,
    protocol: str | None,
) -> str:
    digest = hashlib.sha1(
        "|".join(
            [
                source_system,
                exporter_ip,
                observed_at.isoformat(),
                str(sequence or ""),
                str(flow_index),
                src_ip,
                dst_ip,
                str(src_port or ""),
                str(dst_port or ""),
                str(protocol or ""),
            ]
        ).encode("utf-8")
    ).hexdigest()
    return digest


def _build_flow_document(
    *,
    config: Any,
    exporter_ip: str,
    exporter_port: int,
    observed_at: datetime,
    version: int | None,
    sequence: int | None,
    flow_index: int,
    flow: Any,
) -> dict[str, Any] | None:
    flow_data = getattr(flow, "data", None)
    if not isinstance(flow_data, dict):
        return None

    src_ip = _normalize_ip_like(
        _flow_get(
            flow_data,
            "IPV4_SRC_ADDR",
            "IPV6_SRC_ADDR",
            "sourceIPv4Address",
            "sourceIPv6Address",
        )
    )
    dst_ip = _normalize_ip_like(
        _flow_get(
            flow_data,
            "IPV4_DST_ADDR",
            "IPV6_DST_ADDR",
            "destinationIPv4Address",
            "destinationIPv6Address",
        )
    )
    if not src_ip or not dst_ip:
        return None

    src_port = _to_int(_flow_get(flow_data, "SRC_PORT", "L4_SRC_PORT", "sourceTransportPort"))
    dst_port = _to_int(_flow_get(flow_data, "DST_PORT", "L4_DST_PORT", "destinationTransportPort"))
    bytes_out = _to_int(
        _flow_get(
            flow_data,
            "IN_OCTETS",
            "IN_BYTES",
            "octetDeltaCount",
            "postOctetDeltaCount",
        )
    )
    packets_out = _to_int(
        _flow_get(
            flow_data,
            "IN_PACKETS",
            "IN_PKTS",
            "packetDeltaCount",
            "postPacketDeltaCount",
        )
    )
    protocol = _normalize_protocol(_flow_get(flow_data, "PROTO", "PROTOCOL", "protocolIdentifier"))
    mac_address = normalize_mac(_flow_get(flow_data, "IN_SRC_MAC", "sourceMacAddress"))
    vlan = _flow_get(flow_data, "SRC_VLAN", "vlanId")
    hostname = short_hostname(_flow_get(flow_data, "HOSTNAME", "hostName"))
    uid = _make_flow_uid(
        source_system=config.source_system,
        exporter_ip=exporter_ip,
        observed_at=observed_at,
        sequence=sequence,
        flow_index=flow_index,
        src_ip=src_ip,
        dst_ip=dst_ip,
        src_port=src_port,
        dst_port=dst_port,
        protocol=protocol,
    )
    raw_line = json.dumps(
        {
            "exporter_ip": exporter_ip,
            "exporter_port": exporter_port,
            "version": version,
            "sequence": sequence,
            "flow_index": flow_index,
        },
        separators=(",", ":"),
        sort_keys=True,
    )
    base = build_base_document(
        meta=config.meta,
        observed_at=observed_at,
        source_record_uid=uid,
        file_path=f"udp://{exporter_ip}:{config.listen_port}",
        raw_line=raw_line,
    )
    document = deep_merge(
        base,
        {
            "source": {
                "ip": src_ip,
                "port": src_port,
                "bytes": bytes_out,
                "packets": packets_out,
                "mac": mac_address,
            },
            "destination": {
                "ip": dst_ip,
                "port": dst_port,
            },
            "network": {
                "transport": protocol,
                "protocol": protocol,
            },
            "event": {
                "action": "flow",
            },
            "host": {
                "name": hostname,
                "mac": mac_address,
            },
            "asset_key": hostname or src_ip,
            "fqdn": None,
            "vlan": str(vlan) if vlan is not None else None,
            "observer": {
                "ip": exporter_ip,
                "name": config.sensor_id,
                "hostname": config.collector_id,
            },
            "flow": {
                "export_version": version,
                "sequence": sequence,
                "flow_index": flow_index,
            },
        },
    )
    return document


def _to_int(value: Any) -> int | None:
    if value in {None, ""}:
        return None
    try:
        return int(value)
    except Exception:
        return None
