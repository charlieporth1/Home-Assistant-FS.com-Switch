"""The FS.com Switch (S3900 / FSOS) integration for Home Assistant."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .client import BaseFSSwitchClient, DemoFSSwitchClient, FSSwitchSSHClient
from .const import (
    ATTR_COMMAND,
    ATTR_ENABLED,
    ATTR_ENTRY_ID,
    ATTR_PORT,
    CARD_VERSION,
    CONF_AUTO_SAVE,
    CONF_DEMO_MODE,
    CONF_DEMO_MODEL,
    CONF_ENABLE_PASSWORD,
    CONF_HOST,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_POE_SYNTAX,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_TIMEOUT,
    CONF_USERNAME,
    DEFAULT_AUTO_SAVE,
    DEFAULT_DEMO_MODEL,
    DEFAULT_NAME,
    DEFAULT_POE_SYNTAX,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TIMEOUT,
    DOMAIN,
    FRONTEND_SCRIPT_URL,
    PLATFORMS,
    SERVICE_REBOOT,
    SERVICE_RUN_COMMAND,
    SERVICE_SAVE_CONFIG,
    SERVICE_SET_POE,
    SERVICE_SET_PORT,
)
from .coordinator import FSSwitchCoordinator

_LOGGER = logging.getLogger(__name__)

_FRONTEND_REGISTERED_KEY = f"{DOMAIN}_frontend_registered"
_SERVICES_REGISTERED_KEY = f"{DOMAIN}_services_registered"


async def _async_register_frontend(hass: HomeAssistant) -> None:
    """Serve and register the custom FS.com Switch Lovelace card."""
    if hass.data.get(_FRONTEND_REGISTERED_KEY):
        return

    frontend_dir = Path(__file__).parent / "frontend"
    card_path = frontend_dir / "fs-switch-card.js"
    if not card_path.exists():
        _LOGGER.warning("FS.com Switch Lovelace card not found at %s", card_path)
        return

    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                url_path=FRONTEND_SCRIPT_URL,
                path=str(card_path),
                cache_headers=False,
            )
        ]
    )
    add_extra_js_url(hass, f"{FRONTEND_SCRIPT_URL}?v={CARD_VERSION}")
    hass.data[_FRONTEND_REGISTERED_KEY] = True
    _LOGGER.info("Registered FS.com Switch Lovelace card at %s", FRONTEND_SCRIPT_URL)


def _get_coordinator(hass: HomeAssistant, entry_id: str | None) -> FSSwitchCoordinator:
    """Resolve a coordinator by entry_id (or the sole configured switch if omitted)."""
    coordinators: dict[str, FSSwitchCoordinator] = hass.data.get(DOMAIN, {})
    if not coordinators:
        raise HomeAssistantError("No FS.com Switch instances are configured.")
    if entry_id:
        if entry_id not in coordinators:
            raise HomeAssistantError(f"FS.com Switch entry_id '{entry_id}' not found.")
        return coordinators[entry_id]
    if len(coordinators) == 1:
        return next(iter(coordinators.values()))
    raise HomeAssistantError(
        "Multiple FS.com switches are configured; please specify 'entry_id'."
    )


def _async_register_services(hass: HomeAssistant) -> None:
    """Register domain services once."""
    if hass.data.get(_SERVICES_REGISTERED_KEY):
        return

    async def handle_set_port(call: ServiceCall) -> None:
        coord = _get_coordinator(hass, call.data.get(ATTR_ENTRY_ID))
        await coord.async_set_port(call.data[ATTR_PORT], call.data[ATTR_ENABLED])

    async def handle_set_poe(call: ServiceCall) -> None:
        coord = _get_coordinator(hass, call.data.get(ATTR_ENTRY_ID))
        await coord.async_set_poe(call.data[ATTR_PORT], call.data[ATTR_ENABLED])

    async def handle_reboot(call: ServiceCall) -> None:
        coord = _get_coordinator(hass, call.data.get(ATTR_ENTRY_ID))
        await coord.async_reboot()

    async def handle_save_config(call: ServiceCall) -> None:
        coord = _get_coordinator(hass, call.data.get(ATTR_ENTRY_ID))
        await coord.async_save_config()

    async def handle_run_command(call: ServiceCall) -> ServiceResponse:
        coord = _get_coordinator(hass, call.data.get(ATTR_ENTRY_ID))
        output = await coord.async_run_command(call.data[ATTR_COMMAND])
        return {"output": output, "switch": coord.switch_name}

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_PORT,
        handle_set_port,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_ENTRY_ID): cv.string,
                vol.Required(ATTR_PORT): cv.string,
                vol.Required(ATTR_ENABLED): cv.boolean,
            }
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_POE,
        handle_set_poe,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_ENTRY_ID): cv.string,
                vol.Required(ATTR_PORT): cv.string,
                vol.Required(ATTR_ENABLED): cv.boolean,
            }
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_REBOOT,
        handle_reboot,
        schema=vol.Schema({vol.Optional(ATTR_ENTRY_ID): cv.string}),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_SAVE_CONFIG,
        handle_save_config,
        schema=vol.Schema({vol.Optional(ATTR_ENTRY_ID): cv.string}),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_RUN_COMMAND,
        handle_run_command,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_ENTRY_ID): cv.string,
                vol.Required(ATTR_COMMAND): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.data[_SERVICES_REGISTERED_KEY] = True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up an FS.com Switch from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    await _async_register_frontend(hass)
    _async_register_services(hass)

    data = entry.data
    opts = entry.options

    scan_interval = int(opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
    timeout = int(opts.get(CONF_TIMEOUT, DEFAULT_TIMEOUT))
    auto_save = bool(opts.get(CONF_AUTO_SAVE, DEFAULT_AUTO_SAVE))
    poe_syntax = opts.get(CONF_POE_SYNTAX, DEFAULT_POE_SYNTAX)

    client: BaseFSSwitchClient
    if data.get(CONF_DEMO_MODE, False):
        client = DemoFSSwitchClient(
            host=data.get(CONF_HOST, "192.168.1.10"),
            model=data.get(CONF_DEMO_MODEL, DEFAULT_DEMO_MODEL),
            name=data.get(CONF_NAME, DEFAULT_NAME),
        )
    else:
        client = FSSwitchSSHClient(
            host=data[CONF_HOST],
            port=int(data.get(CONF_PORT, DEFAULT_PORT)),
            username=data.get(CONF_USERNAME, "admin"),
            password=data.get(CONF_PASSWORD, ""),
            enable_password=data.get(CONF_ENABLE_PASSWORD, ""),
            timeout=timeout,
            auto_save=auto_save,
            poe_syntax=poe_syntax,
        )

    coordinator = FSSwitchCoordinator(
        hass=hass,
        entry=entry,
        client=client,
        scan_interval=scan_interval,
    )
    await coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload an FS.com Switch config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: FSSwitchCoordinator | None = hass.data.get(DOMAIN, {}).pop(
            entry.entry_id, None
        )
        if coordinator:
            await coordinator.client.async_close()
    return unload_ok
