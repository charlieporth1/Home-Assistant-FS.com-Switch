"""Button platform for FS.com Switch (Reboot, Refresh Now, Save Config)."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import FSSwitchCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up FS.com Switch button entities."""
    coordinator: FSSwitchCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            FSSwitchRebootButton(coordinator),
            FSSwitchSaveConfigButton(coordinator),
            FSSwitchRefreshButton(coordinator),
        ]
    )


class FSSwitchRebootButton(CoordinatorEntity[FSSwitchCoordinator], ButtonEntity):
    """Button to reboot the FS.com switch."""

    _attr_has_entity_name = True
    _attr_name = "Reboot Switch"
    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:restart"

    def __init__(self, coordinator: FSSwitchCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_reboot"
        self._attr_device_info = coordinator.device_info

    async def async_press(self) -> None:
        await self.coordinator.async_reboot()


class FSSwitchSaveConfigButton(CoordinatorEntity[FSSwitchCoordinator], ButtonEntity):
    """Button to save running-config to startup-config (write)."""

    _attr_has_entity_name = True
    _attr_name = "Save Configuration"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:content-save-cog"

    def __init__(self, coordinator: FSSwitchCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_save_config"
        self._attr_device_info = coordinator.device_info

    async def async_press(self) -> None:
        await self.coordinator.async_save_config()


class FSSwitchRefreshButton(CoordinatorEntity[FSSwitchCoordinator], ButtonEntity):
    """Button to force an immediate telemetry poll."""

    _attr_has_entity_name = True
    _attr_name = "Refresh Stats"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:refresh"

    def __init__(self, coordinator: FSSwitchCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.entry.entry_id}_refresh"
        self._attr_device_info = coordinator.device_info

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()
