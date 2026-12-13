"""Config flow and Options flow for FS.com Switch (multi-switch capable)."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult

from .client import DemoFSSwitchClient, FSSwitchSSHClient
from .const import (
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
    POE_SYNTAX_AUTO,
    POE_SYNTAX_CISCO,
    POE_SYNTAX_FSOS,
)

_LOGGER = logging.getLogger(__name__)

DEMO_MODELS = [
    "S3900-24T4S",
    "S3900-48T6S-R",
    "S3900-24F4S",
    "S3400-24T4SP",
]

POE_SYNTAX_OPTIONS = [
    POE_SYNTAX_AUTO,
    POE_SYNTAX_FSOS,
    POE_SYNTAX_CISCO,
]


class FSSwitchConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for FS.com Switch (supports adding multiple switches)."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step where the user configures a switch."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = int(user_input.get(CONF_PORT, DEFAULT_PORT))
            name = user_input.get(CONF_NAME, "").strip() or f"FS Switch ({host})"
            demo_mode = bool(user_input.get(CONF_DEMO_MODE, False))
            demo_model = user_input.get(CONF_DEMO_MODEL, DEFAULT_DEMO_MODEL)

            unique_id = f"demo_{host}_{name.lower().replace(' ', '_')}" if demo_mode else f"{host}:{port}"
            await self.async_set_unique_id(unique_id)
            self._abort_if_unique_id_configured()

            if demo_mode:
                client = DemoFSSwitchClient(host=host, model=demo_model, name=name)
            else:
                client = FSSwitchSSHClient(
                    host=host,
                    port=port,
                    username=user_input.get(CONF_USERNAME, "admin"),
                    password=user_input.get(CONF_PASSWORD, ""),
                    enable_password=user_input.get(CONF_ENABLE_PASSWORD, ""),
                    timeout=int(user_input.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)),
                    auto_save=bool(user_input.get(CONF_AUTO_SAVE, DEFAULT_AUTO_SAVE)),
                    poe_syntax=user_input.get(CONF_POE_SYNTAX, DEFAULT_POE_SYNTAX),
                )

            try:
                state = await client.async_test_connection()
            except Exception as err:  # noqa: BLE001
                _LOGGER.error("Failed to connect to FS.com switch at %s:%s: %s", host, port, err)
                err_str = str(err).lower()
                if "permission denied" in err_str or "auth" in err_str:
                    errors["base"] = "invalid_auth"
                else:
                    errors["base"] = "cannot_connect"
            else:
                await client.async_close()
                data = {
                    CONF_NAME: name,
                    CONF_HOST: host,
                    CONF_PORT: port,
                    CONF_USERNAME: user_input.get(CONF_USERNAME, "admin"),
                    CONF_PASSWORD: user_input.get(CONF_PASSWORD, ""),
                    CONF_ENABLE_PASSWORD: user_input.get(CONF_ENABLE_PASSWORD, ""),
                    CONF_DEMO_MODE: demo_mode,
                    CONF_DEMO_MODEL: demo_model,
                }
                options = {
                    CONF_SCAN_INTERVAL: int(user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
                    CONF_TIMEOUT: int(user_input.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)),
                    CONF_AUTO_SAVE: bool(user_input.get(CONF_AUTO_SAVE, DEFAULT_AUTO_SAVE)),
                    CONF_POE_SYNTAX: user_input.get(CONF_POE_SYNTAX, DEFAULT_POE_SYNTAX),
                }
                title = f"{name} ({state.settings.model})" if state.settings.model else name
                return self.async_create_entry(title=title, data=data, options=options)

            await client.async_close()

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_NAME): str,
                vol.Required(CONF_HOST, default="192.168.1.1"): str,
                vol.Optional(CONF_PORT, default=DEFAULT_PORT): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=65535)
                ),
                vol.Optional(CONF_USERNAME, default="admin"): str,
                vol.Optional(CONF_PASSWORD, default=""): str,
                vol.Optional(CONF_ENABLE_PASSWORD, default=""): str,
                vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.All(
                    vol.Coerce(int), vol.Range(min=5, max=3600)
                ),
                vol.Optional(CONF_POE_SYNTAX, default=DEFAULT_POE_SYNTAX): vol.In(POE_SYNTAX_OPTIONS),
                vol.Optional(CONF_AUTO_SAVE, default=DEFAULT_AUTO_SAVE): bool,
                vol.Optional(CONF_DEMO_MODE, default=False): bool,
                vol.Optional(CONF_DEMO_MODEL, default=DEFAULT_DEMO_MODEL): vol.In(DEMO_MODELS),
            }
        )

        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> FSSwitchOptionsFlow:
        """Return the options flow handler."""
        return FSSwitchOptionsFlow(config_entry)


class FSSwitchOptionsFlow(config_entries.OptionsFlow):
    """Handle options updates for an existing FS.com Switch entry."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage polling interval, timeout, PoE syntax, and auto-save."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        opts = self._config_entry.options
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(vol.Coerce(int), vol.Range(min=5, max=3600)),
                vol.Optional(
                    CONF_TIMEOUT,
                    default=opts.get(CONF_TIMEOUT, DEFAULT_TIMEOUT),
                ): vol.All(vol.Coerce(int), vol.Range(min=5, max=120)),
                vol.Optional(
                    CONF_POE_SYNTAX,
                    default=opts.get(CONF_POE_SYNTAX, DEFAULT_POE_SYNTAX),
                ): vol.In(POE_SYNTAX_OPTIONS),
                vol.Optional(
                    CONF_AUTO_SAVE,
                    default=opts.get(CONF_AUTO_SAVE, DEFAULT_AUTO_SAVE),
                ): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
