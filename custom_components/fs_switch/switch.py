"""Switch platform for FS.com Switch (Per-Port Admin Toggle & Per-Port PoE Toggle)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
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
    """Set up FS.com Switch port & PoE toggle entities."""
    coordinator: FSSwitchCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SwitchEntity] = []

    if coordinator.data and coordinator.data.ports:
        for slug, port in coordinator.data.ports.items():
            entities.append(FSSwitchPortToggle(coordinator, slug))
            if port.poe_capable:
                entities.append(FSSwitchPortPoeToggle(coordinator, slug))

    async_add_entities(entities)


class FSSwitchPortToggle(CoordinatorEntity[FSSwitchCoordinator], SwitchEntity):
    """Toggle a switch port administratively Up/Down (no shutdown / shutdown)."""

    _attr_has_entity_name = True
    _attr_device_class = SwitchDeviceClass.SWITCH
    _attr_icon = "mdi:ethernet"

    def __init__(self, coordinator: FSSwitchCoordinator, port_slug: str) -> None:
        super().__init__(coordinator)
        self._slug = port_slug
        port = self._port
        label = port.short_name if port else port_slug
        self._attr_name = f"Port {label}"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_port_{port_slug}_admin"
        self._attr_device_info = coordinator.device_info

    @property
    def _port(self) -> PortInfo | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.ports.get(self._slug)

    @property
    def is_on(self) -> bool | None:
        port = self._port
        return port.admin_up if port else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        port = self._port
        if not port:
            return None
        return {
            "port_name": port.name,
            "description": port.description,
            "link_up": port.link_up,
            "speed_mbps": port.speed_mbps,
            "vlan": port.vlan,
            "rx_mbps": port.rx_mbps,
            "tx_mbps": port.tx_mbps,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        port = self._port
        if port:
            await self.coordinator.async_set_port(port.name, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        port = self._port
        if port:
            await self.coordinator.async_set_port(port.name, False)


class FSSwitchPortPoeToggle(CoordinatorEntity[FSSwitchCoordinator], SwitchEntity):
    """Toggle PoE power delivery on a PoE-capable switch port."""

    _attr_has_entity_name = True
    _attr_device_class = SwitchDeviceClass.OUTLET
    _attr_icon = "mdi:lightning-bolt-circle"

    def __init__(self, coordinator: FSSwitchCoordinator, port_slug: str) -> None:
        super().__init__(coordinator)
        self._slug = port_slug
        port = self._port
        label = port.short_name if port else port_slug
        self._attr_name = f"Port {label} PoE"
        self._attr_unique_id = f"{coordinator.entry.entry_id}_port_{port_slug}_poe"
        self._attr_device_info = coordinator.device_info

    @property
    def _port(self) -> PortInfo | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.ports.get(self._slug)

    @property
    def is_on(self) -> bool | None:
        port = self._port
        return port.poe_enabled if port else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        port = self._port
        if not port:
            return None
        return {
            "port_name": port.name,
            "poe_delivering": port.poe_delivering,
            "poe_power_w": port.poe_power_w,
            "poe_class": port.poe_class,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        port = self._port
        if port:
            await self.coordinator.async_set_poe(port.name, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        port = self._port
        if port:
            await self.coordinator.async_set_poe(port.name, False)
