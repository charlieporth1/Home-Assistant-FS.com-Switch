"""Binary sensor platform for FS.com Switch (Online status & Per-port Link Up)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import FSSwitchCoordinator
from .models import PortInfo


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up FS.com Switch binary sensors."""
    coordinator: FSSwitchCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[BinarySensorEntity] = [FSSwitchOnlineBinarySensor(coordinator)]

    if coordinator.data and coordinator.data.ports:
        for slug in coordinator.data.ports:
            entities.append(FSSwitchPortLinkBinarySensor(coordinator, slug))

    async_add_entities(entities)


class FSSwitchOnlineBinarySensor(CoordinatorEntity[FSSwitchCoordinator], BinarySensorEntity):
    """Indicates whether the FS.com switch is reachable."""

    _attr_has_entity_name = True
    _attr_name = "Online"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: FSSwitchCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_online"
        self._attr_device_info = coordinator.device_info

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.last_update_success and self.coordinator.data and self.coordinator.data.online)


class FSSwitchPortLinkBinarySensor(CoordinatorEntity[FSSwitchCoordinator], BinarySensorEntity):
    """Per-port physical link status binary sensor."""

    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator: FSSwitchCoordinator, port_slug: str) -> None:
        super().__init__(coordinator)
        self._slug = port_slug
        port = self._port
        label = port.short_name if port else port_slug
        self._attr_name = f"Port {label} Link"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_port_{port_slug}_link"
        self._attr_device_info = coordinator.device_info

    @property
    def _port(self) -> PortInfo | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.ports.get(self._slug)

    @property
    def is_on(self) -> bool | None:
        port = self._port
        return port.link_up if port else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        port = self._port
        if not port:
            return None
        return {
            "port_name": port.name,
            "admin_up": port.admin_up,
            "speed_mbps": port.speed_mbps,
            "duplex": port.duplex,
            "vlan": port.vlan,
            "description": port.description,
        }
