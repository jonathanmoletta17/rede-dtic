from __future__ import annotations

import logging
import os
import random
import socket
import struct
import time
from dataclasses import dataclass
from datetime import datetime
from ipaddress import ip_address
from zoneinfo import ZoneInfo

import httpx


logger = logging.getLogger("phase1-replay")

FLOW_DESTINATIONS = [
    "1.1.1.1",
    "8.8.8.8",
    "8.8.4.4",
    "104.26.10.78",
    "172.67.74.64",
]

DNS_QUERIES = [
    "intranet.rs.gov.br",
    "portal.rs.gov.br",
    "updates.rs.gov.br",
    "wsus.rs.gov.br",
    "glpi.rs.gov.br",
]


def env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def env_text(name: str, default: str) -> str:
    raw = os.getenv(name)
    if raw is None:
        return default
    text = raw.strip()
    return text or default


def configure_logging() -> None:
    level_name = env_text("REPLAY_LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level_name, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


@dataclass
class AssetSeed:
    asset_id: int
    ip: str
    hostname: str


class ReplayClient:
    def __init__(self) -> None:
        self.backend_base_url = env_text("REPLAY_BACKEND_URL", "http://backend:8080").rstrip("/")
        self.collector_host = env_text("REPLAY_COLLECTOR_HOST", "telemetry-collector")
        self.dhcp_port = env_int("REPLAY_DHCP_PORT", 5514)
        self.dns_port = env_int("REPLAY_DNS_PORT", 5515)
        self.flow_port = env_int("REPLAY_FLOW_PORT", 2055)
        self.batch_size = env_int("REPLAY_BATCH_SIZE", 100)
        self.max_assets = env_int("REPLAY_MAX_ASSETS", 1000)
        self.loop_interval_seconds = env_int("REPLAY_LOOP_INTERVAL_SECONDS", 10)
        self.refresh_every_cycles = env_int("REPLAY_REFRESH_EVERY_CYCLES", 6)
        self.timezone = ZoneInfo(env_text("REPLAY_TIMEZONE", "America/Sao_Paulo"))
        self.sequence = env_int("REPLAY_INITIAL_SEQUENCE", 10000)
        self.assets: list[AssetSeed] = []
        self.cursor = 0
        self.cycle = 0

    def next_batch(self) -> list[AssetSeed]:
        if not self.assets:
            return []
        if self.cursor >= len(self.assets):
            self.cursor = 0
        end = min(self.cursor + self.batch_size, len(self.assets))
        batch = self.assets[self.cursor:end]
        self.cursor = 0 if end >= len(self.assets) else end
        return batch

    def run_forever(self) -> None:
        while True:
            if not self.assets or self.cycle % self.refresh_every_cycles == 0:
                try:
                    refreshed_assets = self._load_assets_sync()
                    if refreshed_assets:
                        self.assets = refreshed_assets
                    elif self.assets:
                        logger.warning(
                            "Backend returned no replay assets; keeping previous batch size=%s",
                            len(self.assets),
                        )
                except Exception as exc:
                    logger.warning("Asset refresh failed; keeping previous cache: %s", exc)
            batch = self.next_batch()
            if not batch:
                logger.warning("No assets available for replay")
                time.sleep(self.loop_interval_seconds)
                continue
            sent = self.emit_batch(batch)
            self.cycle += 1
            logger.info("Replay cycle=%s sent=%s assets cursor=%s", self.cycle, sent, self.cursor)
            time.sleep(self.loop_interval_seconds)

    def _load_assets_sync(self) -> list[AssetSeed]:
        with httpx.Client(timeout=20.0) as client:
            response = client.get(
                f"{self.backend_base_url}/api/v1/assets",
                params={"limit": 5000, "offset": 0, "environment": "all"},
            )
            response.raise_for_status()
            payload = response.json()

        assets: list[AssetSeed] = []
        for item in payload.get("items", []):
            ip_value = str(item.get("ip") or "").strip()
            hostname = str(item.get("hostname") or item.get("name") or "").strip().lower()
            if not ip_value or not hostname:
                continue
            try:
                ip_obj = ip_address(ip_value)
            except ValueError:
                continue
            if ip_obj.version != 4 or not ip_obj.is_private:
                continue
            assets.append(AssetSeed(asset_id=int(item["id"]), ip=str(ip_obj), hostname=hostname))
            if self.max_assets > 0 and len(assets) >= self.max_assets:
                break
        limit_label = "unlimited" if self.max_assets <= 0 else str(self.max_assets)
        logger.info("Loaded %s replay assets from backend cap=%s", len(assets), limit_label)
        return assets

    def emit_batch(self, assets: list[AssetSeed]) -> int:
        stamp = datetime.now(self.timezone).strftime("%b %d %H:%M:%S")
        count = 0
        for index, asset in enumerate(assets, start=1):
            mac_address = self.synthetic_mac(asset.asset_id)
            dns_query = random.choice(DNS_QUERIES)
            flow_destination = random.choice(FLOW_DESTINATIONS)

            self.send_udp(
                self.dhcp_port,
                f"{stamp} replay-dhcp dhcpd[3001]: DHCPACK on {asset.ip} to {mac_address} ({asset.hostname}) via 10.72.0.254",
            )
            self.send_udp(
                self.dns_port,
                f"{stamp} replay-dns named[3002]: client {asset.ip}#53000 ({asset.hostname}): query: {dns_query} IN A +E(0)DC",
            )
            self.send_flow(asset.ip, flow_destination, 50000 + (asset.asset_id % 1000), 443, self.sequence + index)
            count += 1
        self.sequence += len(assets)
        return count

    def send_udp(self, port: int, line: str) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.sendto(line.encode("utf-8"), (self.collector_host, port))
        finally:
            sock.close()

    def send_flow(self, src_ip: str, dst_ip: str, src_port: int, dst_port: int, sequence: int) -> None:
        header = struct.pack("!HHIIIIBBH", 5, 1, 12345, int(time.time()), 0, sequence, 0, 0, 0)
        flow = struct.pack(
            "!IIIHHIIIIHHxBBBHHBBxx",
            int(ip_address(src_ip)),
            int(ip_address(dst_ip)),
            0,
            1,
            2,
            random.randint(12, 40),
            random.randint(2048, 24576),
            0,
            0,
            src_port,
            dst_port,
            24,
            6,
            0,
            0,
            0,
            24,
            0,
        )
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.sendto(header + flow, (self.collector_host, self.flow_port))
        finally:
            sock.close()

    @staticmethod
    def synthetic_mac(asset_id: int) -> str:
        return "02:00:%02x:%02x:%02x:%02x" % (
            (asset_id >> 24) & 0xFF,
            (asset_id >> 16) & 0xFF,
            (asset_id >> 8) & 0xFF,
            asset_id & 0xFF,
        )


def main() -> int:
    configure_logging()
    client = ReplayClient()
    try:
        client.assets = client._load_assets_sync()
    except Exception as exc:
        logger.warning("Initial asset load failed; replay will retry in loop: %s", exc)
        client.assets = []
    client.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
