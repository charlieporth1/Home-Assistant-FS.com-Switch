# AI Changelog — ha-fs.com-switch

All notable changes and architectural decisions made by the AI assistant for the **FS.com Switch (`fs_switch`)** Home Assistant custom integration.

---

## [1.0.0] — 2026-12-12

### Added
- **Home Assistant Custom Integration (`custom_components/fs_switch`)**:
  - `manifest.json` & `const.py`: Defined `fs_switch` domain, `asyncssh>=2.14.0` dependency, constants, PoE syntax modes, and service names.
  - `models.py`: Added typed dataclasses (`PortInfo`, `SystemStats`, `PoeSummary`, `SwitchSettings`, `SwitchState`) for structured switch telemetry and serialization.
  - `client.py`:
    - Implemented `FSSwitchSSHClient` using `asyncssh` interactive PTY sessions tailored for **FS.com S3900 / FSOS** switches, including automatic legacy SSH algorithm fallback (`diffie-hellman-group14-sha1`, `ssh-rsa`, `aes128-cbc`), `enable` elevation, `--More--` pagination handling, and serialized command locking.
    - Implemented pure FSOS CLI parsers: `parse_version`, `parse_cpu`, `parse_memory`, `parse_disk`, `parse_environment`, `parse_interfaces`, `parse_poe_system`, `parse_poe_interfaces`, and `parse_vlans`.
    - Implemented port toggle (`shutdown` / `no shutdown`), PoE toggle (`poe enable` / `no poe enable` with automatic fallback to `power inline auto` / `power inline never`), config save (`write`), reboot (`reboot` / `reload`), and raw CLI execution.
    - Implemented `DemoFSSwitchClient` simulating FS.com S3900 models (`S3900-24T4S`, `S3900-48T6S-R`, `S3900-24F4S`, `S3400-24T4SP`) for testing without live hardware.
  - `coordinator.py`: Implemented `FSSwitchCoordinator` (`DataUpdateCoordinator`) per switch config entry, supporting unlimited switches with independent polling and HA Device registry entries.
  - `config_flow.py`, `strings.json`, `translations/en.json`: Multi-switch UI Config Flow with connection verification, Options Flow (polling interval, timeout, PoE syntax, auto-save), and Demo Mode toggle.
  - `sensor.py`: Added system sensors (CPU, RAM, Disk/Flash, Total/RX/TX Bandwidth, Power Usage, PoE Power Usage, Temperature, Uptime, Active Ports, Total Errors, Switch Settings) and per-port sensors (Port Bandwidth, Port PoE Power).
  - `switch.py`: Added per-port Admin Toggle switches and per-port PoE Toggle switches.
  - `button.py`: Added `Reboot Switch`, `Save Configuration`, and `Refresh Stats` button entities.
  - `binary_sensor.py`: Added `Online` and per-port `Link` binary sensors.
  - `__init__.py` & `services.yaml`: Registered static path `/fs_switch/fs-switch-card.js`, frontend JS auto-loading (`add_extra_js_url`), and 5 custom services (`set_port`, `set_poe`, `reboot`, `save_config`, `run_command`).
- **Custom Lovelace Card (`custom_components/fs_switch/frontend/fs-switch-card.js`)**:
  - Built `<fs-switch-card>` custom web component with multi-switch auto-discovery & selector, visual rack-mount port grid (RJ45 + SFP+ uplinks), click-to-inspect port drawer with Port & PoE toggle buttons, live per-port bandwidth tab, CPU/RAM/Disk/Power telemetry strip, Switch Settings tab, and confirmable Reboot/Save actions.
- **Lovelace Dashboard (`dashboards/fs_switch_dashboard.yaml`)**:
  - Created a multi-view dashboard (`Switch Rack & Control` and `Multi-Switch Telemetry`) ready for YAML mode or UI import.
- **Documentation & Packaging**:
  - Added `README.md`, `AI-Changelog.md`, `hacs.json`, and `LICENSE`.
- **Testing & Deployment**:
  - Added unit tests in `tests/test_parsers.py`.
  - Deployed to `max-ubuntu-server` (`/mnt/HDD/var/lib/docker/volumes/ha-config/_data/custom_components/fs_switch` and `dashboards/fs_switch_dashboard.yaml`) and verified in the live `home-assistant` (`2026.12.0`) container.
