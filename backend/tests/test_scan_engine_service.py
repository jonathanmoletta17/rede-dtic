from __future__ import annotations

from types import SimpleNamespace

from app.services.scan_engine_service import (
    NetworkScanEngineService,
    estimate_target_host_count,
)


def test_estimate_target_host_count_supports_subnet_ip_list_and_range():
    assert estimate_target_host_count("10.72.16.0/24", "subnet") == 256
    assert estimate_target_host_count("10.72.16.10,10.72.16.11,10.72.16.12", "ip_list") == 3
    assert estimate_target_host_count("10.72.16.10-20", "range") == 11


def test_build_command_is_host_discovery_only_by_default():
    job = SimpleNamespace(
        target="10.72.16.0/24",
        target_type="subnet",
        profile="standard",
        config={},
    )
    command = NetworkScanEngineService._build_command(job)

    assert command[0] == "nmap"
    assert "-sn" in command
    assert "-oX" in command
    assert "-n" in command
    assert "--host-timeout" in command
    assert "10.72.16.0/24" in command


def test_parse_nmap_xml_extracts_alive_hosts():
    xml_text = """
    <nmaprun>
      <host>
        <status state="up" reason="echo-reply" />
        <address addr="10.72.16.10" addrtype="ipv4" />
        <hostnames>
          <hostname name="ws-01.local" type="PTR" />
        </hostnames>
      </host>
      <host>
        <status state="up" reason="arp-response" />
        <address addr="10.72.16.20" addrtype="ipv4" />
        <address addr="00:11:22:33:44:55" addrtype="mac" vendor="Dell" />
      </host>
      <runstats>
        <hosts up="2" down="3" total="5" />
      </runstats>
    </nmaprun>
    """

    parsed = NetworkScanEngineService._parse_nmap_xml(xml_text)

    assert parsed.total_hosts == 5
    assert parsed.up_hosts == 2
    assert len(parsed.hosts) == 2
    assert parsed.hosts[0].ip == "10.72.16.10"
    assert parsed.hosts[0].hostname == "ws-01.local"
    assert parsed.hosts[1].mac_address == "001122334455"
    assert parsed.hosts[1].vendor == "Dell"
