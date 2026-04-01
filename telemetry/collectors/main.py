from __future__ import annotations

import argparse
import glob
import json
import logging
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import httpx

from live_sources import (
    BufferedDocumentSink,
    create_dhcp_listener,
    create_dns_listener,
    create_flow_listener,
)
from parsers import parse_dhcp_line, parse_dns_line, parse_flow_line


logger = logging.getLogger("phase1-edge-collector")

SOURCE_PORTS = {
    "flow": 2021,
    "dhcp": 2025,
    "dns": 2026,
}

ParserFn = Callable[..., dict[str, Any] | None]


def env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def env_text(name: str, default: str | None = None) -> str | None:
    raw = os.getenv(name)
    if raw is None:
        return default
    text = raw.strip()
    return text or default


def env_patterns(name: str, default: str) -> list[str]:
    raw = os.getenv(name, default)
    items = [item.strip() for chunk in raw.split(";") for item in chunk.split(",")]
    return [item for item in items if item]


def chunked(items: list[dict[str, Any]], size: int) -> list[list[dict[str, Any]]]:
    return [items[index:index + size] for index in range(0, len(items), size)]


@dataclass
class SourceConfig:
    name: str
    enabled: bool
    mode: str
    patterns: list[str]
    dataprepper_base_url: str
    batch_size: int
    max_lines_per_run: int
    environment: str
    tenant: str | None
    site: str | None
    segment: str | None
    source_system: str
    collector_id: str
    sensor_id: str
    server_ip: str | None = None
    relay_ip: str | None = None
    listen_enabled: bool = False
    listen_host: str = "0.0.0.0"
    listen_port: int = 0

    @property
    def endpoint_url(self) -> str:
        base = self.dataprepper_base_url.rstrip("/")
        port = SOURCE_PORTS[self.name]
        return f"{base}:{port}/{self.name}"

    @property
    def meta(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "environment": self.environment,
            "tenant": self.tenant,
            "site": self.site,
            "segment": self.segment,
            "source_system": self.source_system,
            "collector_id": self.collector_id,
            "sensor_id": self.sensor_id,
            "server_ip": self.server_ip,
            "relay_ip": self.relay_ip,
        }


class StateStore:
    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.data: dict[str, Any] = {"files": {}}
        self._changed = False

    def load(self) -> None:
        if not self.path.exists():
            self.data = {"files": {}}
            return
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            logger.warning("Ignoring invalid collector state file: %s", self.path)
            self.data = {"files": {}}

    def get(self, source_name: str, file_path: str) -> dict[str, Any]:
        return (
            self.data.setdefault("files", {})
            .setdefault(source_name, {})
            .get(file_path, {})
        )

    def set(self, source_name: str, file_path: str, value: dict[str, Any]) -> None:
        self.data.setdefault("files", {}).setdefault(source_name, {})[file_path] = value
        self._changed = True

    def save(self) -> None:
        if not self._changed:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, sort_keys=True), encoding="utf-8")
        self._changed = False


class EdgeCollector:
    def __init__(self, *, state_file: str, interval_seconds: int) -> None:
        self.state = StateStore(state_file)
        self.interval_seconds = interval_seconds
        self.state.load()
        self.sources = self._load_sources()
        self.live_sinks: dict[str, BufferedDocumentSink] = {
            source.name: BufferedDocumentSink(source.name)
            for source in self.sources
        }
        self.live_listeners: list[Any] = []

    @staticmethod
    def _load_sources() -> list[SourceConfig]:
        dataprepper_base_url = env_text("DATAPREPPER_BASE_URL", "http://data-prepper") or "http://data-prepper"
        collector_id = env_text("COLLECTOR_ID", "phase1-edge-collector") or "phase1-edge-collector"
        environment = env_text("COLLECTOR_ENVIRONMENT", "prod") or "prod"
        tenant = env_text("COLLECTOR_TENANT")
        site = env_text("COLLECTOR_SITE")
        segment = env_text("COLLECTOR_SEGMENT")
        batch_size = env_int("COLLECTOR_BATCH_SIZE", 250)
        max_lines_per_run = env_int("COLLECTOR_MAX_LINES_PER_RUN", 1000)

        return [
            SourceConfig(
                name="dhcp",
                enabled=env_bool("DHCP_COLLECTOR_ENABLED", False),
                mode=env_text("DHCP_COLLECTOR_MODE", "isc_dhcpd") or "isc_dhcpd",
                patterns=env_patterns("DHCP_COLLECTOR_PATHS", "/inputs/dhcp/*.log"),
                dataprepper_base_url=dataprepper_base_url,
                batch_size=batch_size,
                max_lines_per_run=max_lines_per_run,
                environment=env_text("DHCP_COLLECTOR_ENVIRONMENT", environment) or environment,
                tenant=env_text("DHCP_COLLECTOR_TENANT", tenant),
                site=env_text("DHCP_COLLECTOR_SITE", site),
                segment=env_text("DHCP_COLLECTOR_SEGMENT", segment),
                source_system=env_text("DHCP_COLLECTOR_SOURCE_SYSTEM", "dhcp-log") or "dhcp-log",
                collector_id=env_text("DHCP_COLLECTOR_COLLECTOR_ID", collector_id) or collector_id,
                sensor_id=env_text("DHCP_COLLECTOR_SENSOR_ID", "dhcp-edge-01") or "dhcp-edge-01",
                server_ip=env_text("DHCP_COLLECTOR_SERVER_IP"),
                relay_ip=env_text("DHCP_COLLECTOR_RELAY_IP"),
                listen_enabled=env_bool("DHCP_COLLECTOR_UDP_ENABLED", False),
                listen_host=env_text("DHCP_COLLECTOR_UDP_HOST", "0.0.0.0") or "0.0.0.0",
                listen_port=env_int("DHCP_COLLECTOR_UDP_PORT", 5514),
            ),
            SourceConfig(
                name="dns",
                enabled=env_bool("DNS_COLLECTOR_ENABLED", False),
                mode=env_text("DNS_COLLECTOR_MODE", "bind_query") or "bind_query",
                patterns=env_patterns("DNS_COLLECTOR_PATHS", "/inputs/dns/*.log"),
                dataprepper_base_url=dataprepper_base_url,
                batch_size=batch_size,
                max_lines_per_run=max_lines_per_run,
                environment=env_text("DNS_COLLECTOR_ENVIRONMENT", environment) or environment,
                tenant=env_text("DNS_COLLECTOR_TENANT", tenant),
                site=env_text("DNS_COLLECTOR_SITE", site),
                segment=env_text("DNS_COLLECTOR_SEGMENT", segment),
                source_system=env_text("DNS_COLLECTOR_SOURCE_SYSTEM", "dns-log") or "dns-log",
                collector_id=env_text("DNS_COLLECTOR_COLLECTOR_ID", collector_id) or collector_id,
                sensor_id=env_text("DNS_COLLECTOR_SENSOR_ID", "dns-edge-01") or "dns-edge-01",
                listen_enabled=env_bool("DNS_COLLECTOR_UDP_ENABLED", False),
                listen_host=env_text("DNS_COLLECTOR_UDP_HOST", "0.0.0.0") or "0.0.0.0",
                listen_port=env_int("DNS_COLLECTOR_UDP_PORT", 5515),
            ),
            SourceConfig(
                name="flow",
                enabled=env_bool("FLOW_COLLECTOR_ENABLED", False),
                mode=env_text("FLOW_COLLECTOR_MODE", "jsonl") or "jsonl",
                patterns=env_patterns("FLOW_COLLECTOR_PATHS", "/inputs/flow/*.jsonl"),
                dataprepper_base_url=dataprepper_base_url,
                batch_size=batch_size,
                max_lines_per_run=max_lines_per_run,
                environment=env_text("FLOW_COLLECTOR_ENVIRONMENT", environment) or environment,
                tenant=env_text("FLOW_COLLECTOR_TENANT", tenant),
                site=env_text("FLOW_COLLECTOR_SITE", site),
                segment=env_text("FLOW_COLLECTOR_SEGMENT", segment),
                source_system=env_text("FLOW_COLLECTOR_SOURCE_SYSTEM", "flow-jsonl") or "flow-jsonl",
                collector_id=env_text("FLOW_COLLECTOR_COLLECTOR_ID", collector_id) or collector_id,
                sensor_id=env_text("FLOW_COLLECTOR_SENSOR_ID", "flow-edge-01") or "flow-edge-01",
                listen_enabled=env_bool("FLOW_COLLECTOR_UDP_ENABLED", False),
                listen_host=env_text("FLOW_COLLECTOR_UDP_HOST", "0.0.0.0") or "0.0.0.0",
                listen_port=env_int("FLOW_COLLECTOR_UDP_PORT", 2055),
            ),
        ]

    def run_forever(self) -> None:
        self._start_live_listeners()
        logger.info("Starting phase1 edge collector loop interval=%ss", self.interval_seconds)
        try:
            while True:
                self.run_once()
                time.sleep(self.interval_seconds)
        finally:
            self._stop_live_listeners()

    def run_once(self) -> dict[str, Any]:
        summary: dict[str, Any] = {}
        self.state.load()
        for source in self.sources:
            if not source.enabled:
                summary[source.name] = {"status": "disabled"}
                continue
            source_summary = self._collect_source(source)
            live_summary = self._flush_live_source(source)
            summary[source.name] = {**source_summary, **live_summary}
        self.state.save()
        logger.info("Collector cycle summary: %s", json.dumps(summary, sort_keys=True))
        return summary

    def _start_live_listeners(self) -> None:
        if self.live_listeners:
            return
        for source in self.sources:
            if not source.enabled or not source.listen_enabled:
                continue
            sink = self.live_sinks[source.name]
            if source.name == "dhcp":
                listener = create_dhcp_listener(source, sink)
            elif source.name == "dns":
                listener = create_dns_listener(source, sink)
            elif source.name == "flow":
                listener = create_flow_listener(source, sink)
            else:
                continue
            listener.start()
            self.live_listeners.append(listener)

    def _stop_live_listeners(self) -> None:
        for listener in self.live_listeners:
            try:
                listener.stop()
                listener.join(timeout=2.0)
            except Exception:
                logger.exception("Failed to stop live listener %s", getattr(listener, "name", "unknown"))
        self.live_listeners.clear()

    def _flush_live_source(self, source: SourceConfig) -> dict[str, Any]:
        sink = self.live_sinks[source.name]
        documents = sink.drain(source.max_lines_per_run)
        sent = 0
        post_error = None
        if documents:
            try:
                sent = self._post_documents(source, documents)
            except Exception as exc:
                logger.exception("Live source post failed source=%s", source.name)
                post_error = str(exc)
                for document in documents:
                    sink.requeue(document)
        metrics = sink.snapshot_and_reset()
        return {
            "listener_enabled": source.listen_enabled,
            "listener_endpoint": f"udp://{source.listen_host}:{source.listen_port}" if source.listen_enabled else None,
            "live_received": metrics.received,
            "live_documents_received": metrics.received,
            "live_datagrams_received": metrics.datagrams_received,
            "live_parse_errors": metrics.parse_errors,
            "live_buffered": metrics.buffered,
            "live_sent": sent,
            "live_post_error": post_error,
        }

    def _collect_source(self, source: SourceConfig) -> dict[str, Any]:
        parser_map: dict[str, ParserFn] = {
            "dhcp": parse_dhcp_line,
            "dns": parse_dns_line,
            "flow": parse_flow_line,
        }
        parser = parser_map[source.name]
        documents: list[dict[str, Any]] = []
        next_offsets: list[tuple[str, dict[str, Any]]] = []
        lines_read = 0
        parse_errors = 0
        files_seen = 0

        for pattern in source.patterns:
            for file_path in sorted(glob.glob(pattern)):
                path = Path(file_path)
                if not path.is_file():
                    continue
                files_seen += 1
                stat = path.stat()
                file_state = self.state.get(source.name, file_path)
                position = int(file_state.get("position") or 0)
                inode = int(file_state.get("inode") or 0)
                if inode and inode != int(stat.st_ino):
                    position = 0
                if stat.st_size < position:
                    position = 0

                with path.open("r", encoding="utf-8", errors="replace") as handle:
                    handle.seek(position)
                    line_number = int(file_state.get("line_number") or 0)
                    while lines_read < source.max_lines_per_run:
                        line = handle.readline()
                        if not line:
                            break
                        line_number += 1
                        lines_read += 1
                        try:
                            document = parser(
                                line=line,
                                file_path=file_path,
                                line_number=line_number,
                                meta=source.meta,
                            )
                        except Exception as exc:
                            parse_errors += 1
                            logger.warning("Parse error source=%s file=%s line=%s error=%s", source.name, file_path, line_number, exc)
                            continue
                        if document is None:
                            continue
                        documents.append(document)

                    next_offsets.append(
                        (
                            file_path,
                            {
                                "inode": int(stat.st_ino),
                                "position": handle.tell(),
                                "line_number": line_number,
                            },
                        )
                    )
                if lines_read >= source.max_lines_per_run:
                    break
            if lines_read >= source.max_lines_per_run:
                break

        sent = 0
        status = "idle"
        if documents:
            try:
                sent = self._post_documents(source, documents)
                status = "sent"
                for file_path, next_state in next_offsets:
                    self.state.set(source.name, file_path, next_state)
            except Exception as exc:
                logger.exception("Collector post failed source=%s", source.name)
                return {
                    "status": "post_failed",
                    "files_seen": files_seen,
                    "lines_read": lines_read,
                    "parsed": len(documents),
                    "parse_errors": parse_errors,
                    "sent": 0,
                    "error": str(exc),
                }
        else:
            status = "no_new_documents" if files_seen else "no_files"
            for file_path, next_state in next_offsets:
                self.state.set(source.name, file_path, next_state)

        return {
            "status": status,
            "files_seen": files_seen,
            "lines_read": lines_read,
            "parsed": len(documents),
            "parse_errors": parse_errors,
            "sent": sent,
            "endpoint": source.endpoint_url,
        }

    @staticmethod
    def _post_documents(source: SourceConfig, documents: list[dict[str, Any]]) -> int:
        sent = 0
        with httpx.Client(timeout=20.0) as client:
            for batch in chunked(documents, source.batch_size):
                response = client.post(source.endpoint_url, json=batch)
                response.raise_for_status()
                sent += len(batch)
        return sent


def configure_logging() -> None:
    level_name = env_text("COLLECTOR_LOG_LEVEL", "INFO") or "INFO"
    logging.basicConfig(
        level=getattr(logging, level_name.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stdout,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 1 edge collector for DHCP, DNS and Flow")
    parser.add_argument("--once", action="store_true", help="Run a single collection cycle and exit.")
    args = parser.parse_args()

    configure_logging()
    collector = EdgeCollector(
        state_file=env_text("COLLECTOR_STATE_FILE", "/state/collector-state.json") or "/state/collector-state.json",
        interval_seconds=env_int("COLLECTOR_LOOP_INTERVAL_SECONDS", 30),
    )
    if args.once:
        collector.run_once()
        return 0
    collector.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
