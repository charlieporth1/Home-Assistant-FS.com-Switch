"""DataUpdateCoordinator for FS.com Switch."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import BaseFSSwitchClient
from .const import CONF_HOST, CONF_NAME, DEFAULT_NAME, DEFAULT_SCAN_INTERVAL, DOMAIN
from .models import SwitchState

_LOGGER = logging.getLogger(__name__)


class FSSwitchCoordinator(DataUpdateCoordinator[SwitchState]):
    """Coordinator managing polling and commands for a single FS.com switch."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: BaseFSSwitchClient,
        scan_interval: int = DEFAULT_SCAN_INTERVAL,
    ) -> None:
        self.entry = entry
        self.client = client
        self.switch_name: str = entry.data.get(CONF_NAME, DEFAULT_NAME)
        self.host: str = entry.data.get(CONF_HOST, "")

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{self.switch_name}",
            update_interval=timedelta(seconds=scan_interval),
        )

    async def _async_update_data(self) -> SwitchState:
        """Fetch latest state from the FS.com switch."""
        try:
            return await self.client.async_get_state()
        except Exception as err:
            raise UpdateFailed(f"Error communicating with FS.com switch {self.host}: {err}") from err

    @property
    def device_info(self) -> DeviceInfo:
        """Return Home Assistant DeviceInfo for this switch."""
        state = self.data
        model = state.settings.model if state else "S3900"
        sw_version = state.settings.firmware_version if state else None
        serial = state.settings.serial_number if state and state.settings.serial_number else None
        return DeviceInfo(
            identifiers={(DOMAIN, self.entry.entry_id)},
            name=self.switch_name,
            manufacturer="FS.com",
            model=model,
            sw_version=sw_version,
            serial_number=serial,
            configuration_url=f"http://{self.host}" if self.host else None,
        )

    async def async_set_port(self, port_name: str, enabled: bool) -> bool:
        """Toggle administrative state of a port and refresh."""
        ok = await self.client.async_set_port(port_name, enabled)
        await self.async_request_refresh()
        return ok

    async def async_set_poe(self, port_name: str, enabled: bool) -> bool:
        """Toggle PoE state of a port and refresh."""
        ok = await self.client.async_set_poe(port_name, enabled)
        await self.async_request_refresh()
        return ok

    async def async_save_config(self) -> str:
        """Save running-config to startup-config."""
        return await self.client.async_save_config()

    async def async_reboot(self) -> bool:
        """Reboot the switch."""
        ok = await self.client.async_reboot()
        await self.async_request_refresh()
        return ok

    async def async_run_command(self, command: str) -> str:
        """Execute a raw CLI command on the switch."""
        return await self.client.async_run_command(command)
