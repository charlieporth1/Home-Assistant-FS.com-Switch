"""Constants for the FS.com Switch (S3900 / FSOS) integration."""

from __future__ import annotations

DOMAIN = "fs_switch"
PLATFORMS = ["sensor", "switch", "button", "binary_sensor"]

# Configuration keys
CONF_HOST = "host"
CONF_PORT = "port"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_ENABLE_PASSWORD = "enable_password"
CONF_NAME = "name"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_TIMEOUT = "timeout"
CONF_AUTO_SAVE = "auto_save"
CONF_POE_SYNTAX = "poe_syntax"
CONF_DEMO_MODE = "demo_mode"
CONF_DEMO_MODEL = "demo_model"

# Defaults
DEFAULT_NAME = "FS S3900 Switch"
DEFAULT_PORT = 22
DEFAULT_SCAN_INTERVAL = 30
DEFAULT_TIMEOUT = 15
DEFAULT_AUTO_SAVE = False
DEFAULT_POE_SYNTAX = "auto"
DEFAULT_DEMO_MODEL = "S3900-24T4S"

# PoE syntax modes
POE_SYNTAX_AUTO = "auto"
POE_SYNTAX_FSOS = "fsos"  # poe enable / no poe enable
POE_SYNTAX_CISCO = "cisco"  # power inline auto / power inline never

# Frontend / Lovelace card
FRONTEND_SCRIPT_URL = f"/{DOMAIN}/fs-switch-card.js"
CARD_VERSION = "1.0.0"

# Services
SERVICE_REBOOT = "reboot"
SERVICE_SET_PORT = "set_port"
SERVICE_SET_POE = "set_poe"
SERVICE_SAVE_CONFIG = "save_config"
SERVICE_RUN_COMMAND = "run_command"

ATTR_ENTRY_ID = "entry_id"
ATTR_PORT = "port"
ATTR_ENABLED = "enabled"
ATTR_COMMAND = "command"
