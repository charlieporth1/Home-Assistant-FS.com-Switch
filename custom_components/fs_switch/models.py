"""Data models for the FS.com Switch integration."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class PortInfo:
    """Represents a physical switch port and its live telemetry."""

    name: str  # Full CLI interface name, e.g. "Ethernet 1/1" or "GigabitEthernet 0/1"
    short_name: str  # Compact identifier, e.g. "Eth1/1", "Gi0/1", "Te0/1"
    slug: str  # Safe entity slug, e.g. "eth1_1", "gi0_1"
    port_number: int  # Ordering index (1..N)
    is_uplink: bool = False  # True for SFP / SFP+ / 10G / 25G uplink ports
    description: str = ""
    admin_up: bool = True
    link_up: bool = False
    speed_mbps: int = 0
    duplex: str = "auto"
    vlan: str = "1"
    media_type: str = "RJ45"

    # Bandwidth & traffic counters
    rx_bps: float = 0.0
    tx_bps: float = 0.0
    rx_pps: float = 0.0
    tx_pps: float = 0.0
    rx_bytes: int = 0
    tx_bytes: int = 0
    rx_packets: int = 0
    tx_packets: int = 0
    rx_errors: int = 0
    tx_errors: int = 0
    rx_discards: int = 0
    tx_discards: int = 0

    # PoE telemetry
    poe_capable: bool = False
    poe_enabled: bool = False
    poe_delivering: bool = False
    poe_power_w: float = 0.0
    poe_class: str = "N/A"

    @property
    def rx_mbps(self) -> float:
        """Return receive rate in Mbps."""
        return round(self.rx_bps / 1_000_000.0, 3)

    @property
    def tx_mbps(self) -> float:
        """Return transmit rate in Mbps."""
        return round(self.tx_bps / 1_000_000.0, 3)

    @property
    def total_mbps(self) -> float:
        """Return combined Rx+Tx rate in Mbps."""
        return round((self.rx_bps + self.tx_bps) / 1_000_000.0, 3)

    def to_dict(self) -> dict:
        """Serialize port info for entity attributes and frontend card."""
        return {
            "name": self.name,
            "short_name": self.short_name,
            "slug": self.slug,
            "port_number": self.port_number,
            "is_uplink": self.is_uplink,
            "description": self.description,
            "admin_up": self.admin_up,
            "link_up": self.link_up,
            "speed_mbps": self.speed_mbps,
            "duplex": self.duplex,
            "vlan": self.vlan,
            "media_type": self.media_type,
            "rx_mbps": self.rx_mbps,
            "tx_mbps": self.tx_mbps,
            "total_mbps": self.total_mbps,
            "rx_pps": round(self.rx_pps, 1),
            "tx_pps": round(self.tx_pps, 1),
            "rx_errors": self.rx_errors,
            "tx_errors": self.tx_errors,
            "rx_discards": self.rx_discards,
            "tx_discards": self.tx_discards,
            "poe_capable": self.poe_capable,
            "poe_enabled": self.poe_enabled,
            "poe_delivering": self.poe_delivering,
            "poe_power_w": round(self.poe_power_w, 2),
            "poe_class": self.poe_class,
        }


@dataclass
class SystemStats:
    """Switch CPU, RAM, Disk/Flash, Temperature, Fan, PSU, and Uptime."""

    cpu_5s: float = 0.0
    cpu_1m: float = 0.0
    cpu_5m: float = 0.0

    memory_percent: float = 0.0
    memory_used_mb: float = 0.0
    memory_total_mb: float = 0.0
    memory_free_mb: float = 0.0

    disk_percent: float = 0.0
    disk_used_mb: float = 0.0
    disk_total_mb: float = 0.0
    disk_free_mb: float = 0.0

    temperature_c: float | None = None
    fan_status: str = "OK"
    psu_status: str = "OK"
    system_power_w: float | None = None

    uptime_str: str = "Unknown"
    uptime_seconds: int = 0


@dataclass
class PoeSummary:
    """Switch-wide PoE budget and consumption."""

    supported: bool = False
    total_power_w: float = 0.0
    budget_w: float = 0.0
    remaining_w: float = 0.0
    utilization_percent: float = 0.0
    active_ports: int = 0


@dataclass
class SwitchSettings:
    """Switch configuration and identity summary."""

    hostname: str = "FS-Switch"
    model: str = "S3900"
    firmware_version: str = "Unknown"
    serial_number: str = ""
    base_mac: str = ""
    management_ip: str = ""
    vlans: list[str] = field(default_factory=list)
    stp_enabled: bool = True
    stp_mode: str = "RSTP"
    ssh_enabled: bool = True
    snmp_enabled: bool = False
    poe_supported: bool = False

    def to_dict(self) -> dict:
        """Serialize settings for sensor attributes."""
        return {
            "hostname": self.hostname,
            "model": self.model,
            "firmware_version": self.firmware_version,
            "serial_number": self.serial_number,
            "base_mac": self.base_mac,
            "management_ip": self.management_ip,
            "vlans": self.vlans,
            "vlan_count": len(self.vlans),
            "stp_enabled": self.stp_enabled,
            "stp_mode": self.stp_mode,
            "ssh_enabled": self.ssh_enabled,
            "snmp_enabled": self.snmp_enabled,
            "poe_supported": self.poe_supported,
        }


@dataclass
class SwitchState:
    """Complete snapshot of an FS.com switch."""

    online: bool = False
    system: SystemStats = field(default_factory=SystemStats)
    poe: PoeSummary = field(default_factory=PoeSummary)
    settings: SwitchSettings = field(default_factory=SwitchSettings)
    ports: dict[str, PortInfo] = field(default_factory=dict)  # keyed by slug
    last_updated: datetime | None = None

    @property
    def total_rx_mbps(self) -> float:
        """Aggregate receive bandwidth across all ports in Mbps."""
        return round(sum(p.rx_bps for p in self.ports.values()) / 1_000_000.0, 3)

    @property
    def total_tx_mbps(self) -> float:
        """Aggregate transmit bandwidth across all ports in Mbps."""
        return round(sum(p.tx_bps for p in self.ports.values()) / 1_000_000.0, 3)

    @property
    def total_bandwidth_mbps(self) -> float:
        """Aggregate total (Rx + Tx) bandwidth across all ports in Mbps."""
        return round(
            sum(p.rx_bps + p.tx_bps for p in self.ports.values()) / 1_000_000.0, 3
        )

    @property
    def total_power_w(self) -> float:
        """Total switch power consumption in Watts (system PSU + PoE or PoE total)."""
        if self.system.system_power_w is not None:
            return round(self.system.system_power_w, 2)
        if self.poe.supported:
            return round(self.poe.total_power_w, 2)
        # Fallback estimate if hardware does not expose PSU wattage sensor
        return 0.0

    @property
    def active_ports(self) -> int:
        """Number of ports with active link up."""
        return sum(1 for p in self.ports.values() if p.link_up)

    @property
    def total_ports(self) -> int:
        """Total number of physical ports discovered."""
        return len(self.ports)

    @property
    def total_errors(self) -> int:
        """Total RX + TX errors and discards across all ports."""
        return sum(
            p.rx_errors + p.tx_errors + p.rx_discards + p.tx_discards
            for p in self.ports.values()
        )
