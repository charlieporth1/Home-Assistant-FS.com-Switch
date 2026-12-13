"""Sensor platform for FS.com Switch (CPU, RAM, Disk, Bandwidth, Power, Stats, Settings, Ports)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    UnitOfDataRate,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import FSSwitchCoordinator
from .models import PortInfo, SwitchState


@dataclass(frozen=True, kw_only=True)
class FSSwitchSensorDescription(SensorEntityDescription):
    """Describe an FS.com Switch system-level sensor."""

    value_fn: Callable[[SwitchState], Any]
    attrs_fn: Callable[[SwitchState, FSSwitchCoordinator], dict[str, Any]] | None = None


SWITCH_SENSORS: tuple[FSSwitchSensorDescription, ...] = (
    FSSwitchSensorDescription(
        key="cpu_usage",
        name="CPU Usage",
        icon="mdi:cpu-64-bit",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.system.cpu_5s,
        attrs_fn=lambda s, _c: {
            "cpu_5s": s.system.cpu_5s,
            "cpu_1m": s.system.cpu_1m,
            "cpu_5m": s.system.cpu_5m,
        },
    ),
    FSSwitchSensorDescription(
        key="memory_usage",
        name="Memory Usage",
        icon="mdi:memory",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.system.memory_percent,
        attrs_fn=lambda s, _c: {
            "used_mb": s.system.memory_used_mb,
            "free_mb": s.system.memory_free_mb,
            "total_mb": s.system.memory_total_mb,
        },
    ),
    FSSwitchSensorDescription(
        key="disk_usage",
        name="Disk Usage",
        icon="mdi:harddisk",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.system.disk_percent,
        attrs_fn=lambda s, _c: {
            "used_mb": s.system.disk_used_mb,
            "free_mb": s.system.disk_free_mb,
            "total_mb": s.system.disk_total_mb,
        },
    ),
    FSSwitchSensorDescription(
        key="total_bandwidth",
        name="Total Bandwidth",
        icon="mdi:swap-vertical-bold",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.total_bandwidth_mbps,
        attrs_fn=lambda s, c: {
            "entry_id": c.entry.entry_id,
            "switch_name": c.switch_name,
            "host": c.host,
            "total_rx_mbps": s.total_rx_mbps,
            "total_tx_mbps": s.total_tx_mbps,
            "active_ports": s.active_ports,
            "total_ports": s.total_ports,
            "poe_supported": s.poe.supported,
            "poe_power_w": s.poe.total_power_w,
            "poe_budget_w": s.poe.budget_w,
            "poe_utilization_percent": s.poe.utilization_percent,
            "cpu_percent": s.system.cpu_5s,
            "memory_percent": s.system.memory_percent,
            "memory_used_mb": s.system.memory_used_mb,
            "memory_total_mb": s.system.memory_total_mb,
            "disk_percent": s.system.disk_percent,
            "disk_used_mb": s.system.disk_used_mb,
            "disk_total_mb": s.system.disk_total_mb,
            "temperature_c": s.system.temperature_c,
            "fan_status": s.system.fan_status,
            "psu_status": s.system.psu_status,
            "power_usage_w": s.total_power_w,
            "uptime": s.system.uptime_str,
            "total_errors": s.total_errors,
            "settings": s.settings.to_dict(),
            "ports": [p.to_dict() for p in s.ports.values()],
        },
    ),
    FSSwitchSensorDescription(
        key="total_rx_bandwidth",
        name="Total RX Bandwidth",
        icon="mdi:download-network",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.total_rx_mbps,
    ),
    FSSwitchSensorDescription(
        key="total_tx_bandwidth",
        name="Total TX Bandwidth",
        icon="mdi:upload-network",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.total_tx_mbps,
    ),
    FSSwitchSensorDescription(
        key="power_usage",
        name="Power Usage",
        icon="mdi:flash",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.total_power_w,
        attrs_fn=lambda s, _c: {
            "poe_supported": s.poe.supported,
            "poe_power_w": s.poe.total_power_w,
            "poe_budget_w": s.poe.budget_w,
            "poe_remaining_w": s.poe.remaining_w,
            "poe_utilization_percent": s.poe.utilization_percent,
            "poe_active_ports": s.poe.active_ports,
            "psu_status": s.system.psu_status,
        },
    ),
    FSSwitchSensorDescription(
        key="poe_power_usage",
        name="PoE Power Usage",
        icon="mdi:ethernet-cable",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.poe.total_power_w,
        attrs_fn=lambda s, _c: {
            "supported": s.poe.supported,
            "budget_w": s.poe.budget_w,
            "remaining_w": s.poe.remaining_w,
            "utilization_percent": s.poe.utilization_percent,
            "active_ports": s.poe.active_ports,
        },
    ),
    FSSwitchSensorDescription(
        key="temperature",
        name="Temperature",
        icon="mdi:thermometer",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.system.temperature_c,
    ),
    FSSwitchSensorDescription(
        key="uptime",
        name="Uptime",
        icon="mdi:clock-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.system.uptime_str,
        attrs_fn=lambda s, _c: {
            "uptime_seconds": s.system.uptime_seconds,
            "fan_status": s.system.fan_status,
            "psu_status": s.system.psu_status,
        },
    ),
    FSSwitchSensorDescription(
        key="active_ports",
        name="Active Ports",
        icon="mdi:ethernet",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.active_ports,
        attrs_fn=lambda s, _c: {
            "total_ports": s.total_ports,
            "inactive_ports": s.total_ports - s.active_ports,
            "poe_active_ports": s.poe.active_ports,
            "total_errors": s.total_errors,
        },
    ),
    FSSwitchSensorDescription(
        key="total_errors",
        name="Total Errors",
        icon="mdi:alert-circle-outline",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: s.total_errors,
    ),
    FSSwitchSensorDescription(
        key="settings",
        name="Switch Settings",
        icon="mdi:cog-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s: f"{s.settings.model} ({s.settings.firmware_version})",
        attrs_fn=lambda s, c: {
            "entry_id": c.entry.entry_id,
            **s.settings.to_dict(),
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up FS.com Switch sensors for a config entry."""
    coordinator: FSSwitchCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [
        FSSwitchSystemSensor(coordinator, desc) for desc in SWITCH_SENSORS
    ]

    if coordinator.data and coordinator.data.ports:
        for slug, port in coordinator.data.ports.items():
            entities.append(FSSwitchPortBandwidthSensor(coordinator, slug))
            if port.poe_capable:
                entities.append(FSSwitchPortPoePowerSensor(coordinator, slug))

    async_add_entities(entities)


class FSSwitchSystemSensor(CoordinatorEntity[FSSwitchCoordinator], SensorEntity):
    """System-level sensor for an FS.com switch."""

    _attr_has_entity_name = True
    entity_description: FSSwitchSensorDescription

    def __init__(
        self,
        coordinator: FSSwitchCoordinator,
        description: FSSwitchSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{description.key}"
        self._attr_device_info = coordinator.device_info

    @property
    def native_value(self) -> Any:
        if not self.coordinator.data:
            return None
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if not self.coordinator.data or not self.entity_description.attrs_fn:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data, self.coordinator)


class FSSwitchPortBandwidthSensor(CoordinatorEntity[FSSwitchCoordinator], SensorEntity):
    """Per-port bandwidth sensor (total Mbps, with Rx/Tx & error attributes)."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.DATA_RATE
    _attr_native_unit_of_measurement = UnitOfDataRate.MEGABITS_PER_SECOND
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:ethernet"

    def __init__(self, coordinator: FSSwitchCoordinator, port_slug: str) -> None:
        super().__init__(coordinator)
        self._slug = port_slug
        port = self._port
        label = port.short_name if port else port_slug
        self._attr_name = f"Port {label} Bandwidth"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_port_{port_slug}_bandwidth"
        self._attr_device_info = coordinator.device_info

    @property
    def _port(self) -> PortInfo | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.ports.get(self._slug)

    @property
    def native_value(self) -> float | None:
        port = self._port
        return port.total_mbps if port else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        port = self._port
        return port.to_dict() if port else None


class FSSwitchPortPoePowerSensor(CoordinatorEntity[FSSwitchCoordinator], SensorEntity):
    """Per-port PoE power draw sensor (Watts)."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:lightning-bolt"

    def __init__(self, coordinator: FSSwitchCoordinator, port_slug: str) -> None:
        super().__init__(coordinator)
        self._slug = port_slug
        port = self._port
        label = port.short_name if port else port_slug
        self._attr_name = f"Port {label} PoE Power"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_port_{port_slug}_poe_power"
        self._attr_device_info = coordinator.device_info

    @property
    def _port(self) -> PortInfo | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.ports.get(self._slug)

    @property
    def native_value(self) -> float | None:
        port = self._port
        return port.poe_power_w if port else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        port = self._port
        if not port:
            return None
        return {
            "port_name": port.name,
            "poe_enabled": port.poe_enabled,
            "poe_delivering": port.poe_delivering,
            "poe_class": port.poe_class,
        }
