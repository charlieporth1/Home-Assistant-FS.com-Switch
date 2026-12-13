"""Unit tests for FS.com S3900 / FSOS CLI parsers and DemoFSSwitchClient."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# Allow importing directly from custom_components/fs_switch without full HA runtime
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "custom_components"))

from fs_switch.client import (  # noqa: E402
    DemoFSSwitchClient,
    parse_cpu,
    parse_disk,
    parse_environment,
    parse_interfaces,
    parse_memory,
    parse_poe_interfaces,
    parse_poe_system,
    parse_version,
    parse_vlans,
)

SAMPLE_SHOW_VERSION = """
Fiberstore Co., Limited Internetwork Operating System Software
S3900-48T6S-R Series Software, Version 2.2.0F Build 107821, RELEASE SOFTWARE
Copyright (c) 2021 by FS.COM All Rights Reserved
Compiled: 2022-12-22 9:00:00

FS S3900-48T6S-R RISC 524288K bytes of memory, 16384K bytes of flash
Base ethernet MAC Address: 64:9d:99:aa:bb:cc
Serial Number: FS2025090123
PCB version: J

fs-core-01 uptime is 19:11:58:47, The current time: 2026-06-06 14:30:22
"""

SAMPLE_SHOW_CPU = """
===============================================
CPU Using Rate Information
===============================================
CPU utilization in five seconds: 3.40%
CPU utilization in one minute:   3.12%
CPU utilization in five minutes: 3.05%
"""

SAMPLE_SHOW_MEMORY = """
Total Memory: 536870912 bytes
Used Memory:  214748364 bytes
Used percent: 40%
"""

SAMPLE_DIR = """
Directory of flash:/
  1  -rw-  4521984  Jan 01 00:00  Switch.bin
  2  -rw-    12480  Jun 05 12:00  startup-config
16384 KB total (6144 KB free)
"""

SAMPLE_ENV = """
System Temperature: 41.5 C
Fan 1: Normal
Power Supply 1: OK
Total Power: 38.4 W
"""

SAMPLE_SHOW_INTERFACE = """
Ethernet 1/1 is up, line protocol is up
  Hardware is 1000BASE-T, address is 64:9d:99:aa:bb:cc
  Description: Link-To-Upstream-Router
  MTU 1500 bytes, BW 1000000 kb/sec, DLY 10 usec
  Full-duplex, 1000Mb/s, media type is RJ45
  input rate 12450000 bits/sec, 1420 packets/sec; output rate 9820000 bits/sec, 1100 packets/sec
  RX Unicast: 512034, Multicast: 12400, Broadcast: 3120, Discards: 1, Errors: 2
  TX Unicast: 412090, Multicast: 8900,  Broadcast: 1450, Discards: 0, Errors: 0

Ethernet 1/2 is administratively down, line protocol is down
  Hardware is 1000BASE-T, address is 64:9d:99:aa:bb:cd
  Description: Disabled-Port
  MTU 1500 bytes, BW 1000000 kb/sec, DLY 10 usec
  input rate 0 bits/sec, 0 packets/sec; output rate 0 bits/sec, 0 packets/sec
  RX Unicast: 0, Multicast: 0, Broadcast: 0, Discards: 0, Errors: 0
  TX Unicast: 0, Multicast: 0, Broadcast: 0, Discards: 0, Errors: 0

TenGigabitEthernet 1/1 is up, line protocol is up
  Hardware is 10GBASE-SR, address is 64:9d:99:aa:bb:ce
  Description: Core-10G-Trunk
  Full-duplex, 10Gb/s, media type is SFP+
  input rate 250000000 bits/sec, 25000 packets/sec; output rate 125000000 bits/sec, 14000 packets/sec
  RX Unicast: 999999, Multicast: 500, Broadcast: 100, Discards: 0, Errors: 0
  TX Unicast: 888888, Multicast: 400, Broadcast: 50, Discards: 0, Errors: 0
"""

SAMPLE_POE_SYSTEM = """
PoE System Information
Maximum Power: 370.0 W
Power Consumed: 24.5 W
Remaining Power: 345.5 W
"""

SAMPLE_POE_INTERFACE = """
Interface       Admin     Oper        Power(W)  Class
Ethernet 1/1    enable    delivering  12.4      Class 3
Ethernet 1/2    disable   off         0.0       Class 0
"""

SAMPLE_VLAN = """
VLAN  Name            Status
1     default         active
10    Servers         active
20    Cameras         static
"""


def test_parse_version() -> None:
    res = parse_version(SAMPLE_SHOW_VERSION)
    assert res["model"] == "S3900-48T6S-R"
    assert "2.2.0F" in res["firmware_version"]
    assert res["base_mac"] == "64:9d:99:aa:bb:cc"
    assert res["serial_number"] == "FS2025090123"
    assert res["hostname"] == "fs-core-01"
    assert res["uptime_str"] == "19d 11h 58m 47s"
    assert res["memory_total_kb"] == 524288
    assert res["flash_total_kb"] == 16384


def test_parse_cpu_memory_disk_env() -> None:
    c5, c1m, c5m = parse_cpu(SAMPLE_SHOW_CPU)
    assert (c5, c1m, c5m) == (3.4, 3.12, 3.05)

    mem = parse_memory(SAMPLE_SHOW_MEMORY)
    assert mem["memory_percent"] == 40.0
    assert mem["memory_total_mb"] == 512.0

    disk = parse_disk(SAMPLE_DIR)
    assert disk["disk_total_mb"] == 16.0
    assert disk["disk_free_mb"] == 6.0
    assert disk["disk_used_mb"] == 10.0
    assert disk["disk_percent"] == 62.5

    env = parse_environment(SAMPLE_ENV)
    assert env["temperature_c"] == 41.5
    assert env["fan_status"] == "OK"
    assert env["psu_status"] == "OK"
    assert env["system_power_w"] == 38.4


def test_parse_interfaces_and_poe() -> None:
    ports = parse_interfaces(SAMPLE_SHOW_INTERFACE)
    assert len(ports) == 3
    p1 = ports["eth_1_1"]
    assert p1.admin_up is True
    assert p1.link_up is True
    assert p1.speed_mbps == 1000
    assert p1.rx_mbps == 12.45
    assert p1.tx_mbps == 9.82
    assert p1.rx_errors == 2
    assert p1.rx_discards == 1

    p2 = ports["eth_1_2"]
    assert p2.admin_up is False
    assert p2.link_up is False

    uplink = ports["te_1_1"]
    assert uplink.is_uplink is True
    assert uplink.speed_mbps == 10000
    assert uplink.rx_mbps == 250.0

    poe_sys = parse_poe_system(SAMPLE_POE_SYSTEM)
    assert poe_sys.supported is True
    assert poe_sys.budget_w == 370.0
    assert poe_sys.total_power_w == 24.5

    active_poe = parse_poe_interfaces(SAMPLE_POE_INTERFACE, ports)
    assert active_poe == 1
    assert p1.poe_capable is True
    assert p1.poe_enabled is True
    assert p1.poe_delivering is True
    assert p1.poe_power_w == 12.4
    assert p2.poe_enabled is False

    # Non-PoE switch graceful handling
    non_poe = parse_poe_system("% Unknown command.")
    assert non_poe.supported is False


def test_parse_vlans() -> None:
    vlans = parse_vlans(SAMPLE_VLAN)
    assert vlans == ["1 (default)", "10 (Servers)", "20 (Cameras)"]


def test_demo_client_operations() -> None:
    async def _run() -> None:
        client = DemoFSSwitchClient(host="10.0.0.10", model="S3900-24T4S", name="Lab S3900")
        state = await client.async_get_state()
        assert state.online is True
        assert state.total_ports == 28  # 24 copper + 4 SFP+
        assert state.total_bandwidth_mbps > 0
        assert state.system.cpu_5s > 0
        assert state.system.memory_percent > 0
        assert state.system.disk_percent > 0

        # Toggle port off and back on
        assert await client.async_set_port("Ethernet 1/1", False) is True
        state2 = await client.async_get_state()
        assert state2.ports["eth_1_1"].admin_up is False
        assert state2.ports["eth_1_1"].link_up is False

        assert await client.async_set_port("Ethernet 1/1", True) is True
        state3 = await client.async_get_state()
        assert state3.ports["eth_1_1"].admin_up is True

        # Toggle PoE off and back on
        assert await client.async_set_poe("Ethernet 1/2", False) is True
        state4 = await client.async_get_state()
        assert state4.ports["eth_1_2"].poe_enabled is False
        assert state4.ports["eth_1_2"].poe_power_w == 0.0

        assert await client.async_set_poe("Ethernet 1/2", True) is True
        state5 = await client.async_get_state()
        assert state5.ports["eth_1_2"].poe_enabled is True

        # Reboot resets uptime
        assert await client.async_reboot() is True
        state6 = await client.async_get_state()
        assert state6.system.uptime_seconds < 5

    asyncio.run(_run())
