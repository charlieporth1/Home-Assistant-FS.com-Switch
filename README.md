# FS.com Switch (S3900 / FSOS) — Home Assistant Custom Integration

A full-featured Home Assistant custom integration (`fs_switch`), custom Lovelace rack card (`custom:fs-switch-card`), and ready-to-use multi-switch dashboard for **FS.com switches** running FSOS, tailored specifically for the **FS.com S3900 series** (and compatible FSOS PoE / non-PoE models).

---

## Features

- **Multi-Switch Support**: Add as many FS.com switches as you want via the Home Assistant UI Config Flow — each switch gets its own Device, Coordinator, Entities, and appears in the custom card's switch selector.
- **FS.com S3900 Series Tailored**: Built for FSOS CLI (`S3900-24T4S`, `S3900-24F4S`, `S3900-48T4S`, `S3900-48T6S-R`, etc.) with automatic legacy SSH algorithm fallback (`diffie-hellman-group14-sha1`, `ssh-rsa`, `aes128-cbc`) and `enable` mode elevation.
- **Toggle Switch Ports**: Administratively enable (`no shutdown`) or disable (`shutdown`) any port via `switch` entities, the custom card, or `fs_switch.set_port`.
- **Toggle PoE Ports**: Enable or disable Power over Ethernet per port (`poe enable` / `no poe enable`, with automatic fallback to `power inline auto` / `power inline never`) on PoE-capable FS.com switches (gracefully skipped on non-PoE S3900 models).
- **Per-Port Bandwidth & Telemetry**: Live RX, TX, and Total bandwidth (Mbps), packets/sec, errors, discards, speed/duplex, VLAN, media type, and link status for every port.
- **Total Switch Bandwidth**: Aggregate Total, RX, and TX bandwidth sensors (Mbps) across all ports.
- **Switch Power & PoE Usage**: Total power usage (W), PoE power draw (W), PoE budget, remaining budget, utilization %, active PoE port count, and PSU status.
- **CPU, RAM & Disk/Flash Usage**: Switch CPU (5s / 1m / 5m %), RAM (% + used/free/total MB), and Flash/Disk (% + used/free/total MB).
- **Switch Stats & Environment**: Uptime, temperature (°C), fan status, active port count, and total error counter.
- **Switch Settings View**: Hostname, model, FSOS firmware version, serial number, base MAC address, management IP, VLAN list, STP mode, SSH/SNMP status.
- **Reboot & Save Config**: Dedicated `Reboot Switch`, `Save Configuration` (`write`), and `Refresh Stats` button entities + services.
- **Custom Lovelace Rack Card (`custom:fs-switch-card`)**: Automatically served and registered by the integration — features an interactive rack faceplate (RJ45 + SFP+ uplinks), click-to-inspect port drawer, one-click Port/PoE toggles, live bandwidth bars, CPU/RAM/Disk/Power gauges, settings view, and confirmable Reboot button.
- **Multi-Switch Dashboard**: Ready-to-use Lovelace dashboard YAML in [`dashboards/fs_switch_dashboard.yaml`](dashboards/fs_switch_dashboard.yaml).
- **Built-in Demo / Simulator Mode**: Test the entire integration, card, and dashboard without needing live switch hardware connected.

---

## Prerequisites on Your FS.com S3900 Switch

Ensure SSH is enabled on your FS.com switch:

```text
Switch> enable
Switch# configure terminal
Switch(config)# crypto key generate rsa
Switch(config)# ip ssh server enable
Switch(config)# username admin password <your-password> privilege 15
Switch(config)# end
Switch# write
```

---

## Installation

### Option 1: HACS (Custom Repository)
1. Open **HACS → Integrations → ⋮ → Custom repositories**.
2. Add this repository URL with category **Integration**.
3. Search for **FS.com Switch** and click **Download**.
4. Restart Home Assistant.

### Option 2: Manual / Docker Installation
1. Copy `custom_components/fs_switch` into your Home Assistant `/config/custom_components/fs_switch` directory.
2. (Optional) Copy `dashboards/fs_switch_dashboard.yaml` into `/config/dashboards/fs_switch_dashboard.yaml`.
3. Restart Home Assistant.

---

## Configuration (Adding One or Multiple Switches)

1. Go to **Settings → Devices & Services → Add Integration**.
2. Search for **FS.com Switch**.
3. Enter your switch details:
   - **Switch Name**: Friendly name (e.g., `Core S3900-24T4S`, `Rack 2 S3900-48T6S`).
   - **Host / IP Address**: Switch management IP or hostname.
   - **SSH Port**: Default `22`.
   - **Username / Password**: Switch SSH credentials.
   - **Enable Password**: Optional (used if login lands in `>` user EXEC mode).
   - **Polling Interval**: Default `30` seconds.
   - **PoE CLI Syntax**: `auto` (recommended), `fsos` (`poe enable`), or `cisco` (`power inline auto`).
   - **Auto-save config**: Automatically run `write` after port/PoE toggles.
   - **Demo / Simulator Mode**: Check this to simulate an FS.com S3900 switch for testing.
4. Repeat **Add Integration → FS.com Switch** to add additional switches.

---

## Entities Created Per Switch

| Platform | Entity | Description |
|---|---|---|
| `sensor` | `CPU Usage` | CPU utilization (%) with 5s, 1m, 5m attributes |
| `sensor` | `Memory Usage` | RAM utilization (%) with used/free/total MB |
| `sensor` | `Disk Usage` | Flash/Disk utilization (%) with used/free/total MB |
| `sensor` | `Total Bandwidth` | Aggregate Rx+Tx Mbps (plus full switch/port telemetry attributes) |
| `sensor` | `Total RX Bandwidth` | Aggregate RX Mbps |
| `sensor` | `Total TX Bandwidth` | Aggregate TX Mbps |
| `sensor` | `Power Usage` | Total switch power usage (W) & PSU/PoE status |
| `sensor` | `PoE Power Usage` | Total PoE power draw (W), budget, remaining, % |
| `sensor` | `Temperature` | Switch chassis temperature (°C) |
| `sensor` | `Uptime` | Formatted uptime string + seconds, fan & PSU status |
| `sensor` | `Active Ports` | Count of active link-up ports + total/PoE counts |
| `sensor` | `Total Errors` | Aggregate RX/TX errors & discards |
| `sensor` | `Switch Settings` | Model/firmware + hostname, serial, MAC, VLANs, STP, SSH, SNMP |
| `sensor` | `Port <id> Bandwidth` | Per-port total Mbps + rx/tx Mbps, pps, errors, VLAN, speed |
| `sensor` | `Port <id> PoE Power` | Per-port PoE wattage (W) *(PoE-capable ports)* |
| `switch` | `Port <id>` | Toggle port admin state (`no shutdown` / `shutdown`) |
| `switch` | `Port <id> PoE` | Toggle PoE power on/off *(PoE-capable ports)* |
| `binary_sensor` | `Online` | Switch SSH reachability |
| `binary_sensor` | `Port <id> Link` | Per-port physical link status |
| `button` | `Reboot Switch` | Reboot the switch |
| `button` | `Save Configuration` | Save running-config to startup-config (`write`) |
| `button` | `Refresh Stats` | Trigger immediate poll |

---

## Custom Lovelace Card (`custom:fs-switch-card`)

The card script is automatically served at `/fs_switch/fs-switch-card.js` and registered with Home Assistant's frontend.

Add it via the UI Card Picker (**FS.com Switch Card**) or YAML:

```yaml
# Auto-discovers all configured FS.com switches with a header selector:
type: custom:fs-switch-card
title: FS.com Switch Rack Manager
```

Or pin a specific switch when displaying multiple switches side-by-side:

```yaml
type: custom:fs-switch-card
title: Core S3900-24T4S
entity: sensor.core_s3900_24t4s_total_bandwidth
```

---

## Dashboard Setup

You can add [`dashboards/fs_switch_dashboard.yaml`](dashboards/fs_switch_dashboard.yaml) to Home Assistant in either of two ways:

1. **Via `configuration.yaml`** (creates a dedicated sidebar dashboard):
   ```yaml
   lovelace:
     dashboards:
       fs-switches:
         mode: yaml
         title: FS.com Switches
         icon: mdi:switch
         show_in_sidebar: true
         filename: dashboards/fs_switch_dashboard.yaml
   ```
2. **Via UI**: Go to **Settings → Dashboards → Add Dashboard**, open it, click **⋮ → Edit Dashboard → ⋮ → Raw configuration editor**, and paste the contents of `dashboards/fs_switch_dashboard.yaml`.

---

## Services (Actions)

- `fs_switch.set_port` — Toggle port admin state (`port`, `enabled`, optional `entry_id`).
- `fs_switch.set_poe` — Toggle port PoE state (`port`, `enabled`, optional `entry_id`).
- `fs_switch.reboot` — Reboot switch (optional `entry_id`).
- `fs_switch.save_config` — Save running config to startup config (optional `entry_id`).
- `fs_switch.run_command` — Run a privileged FSOS CLI command and return its output (`command`, optional `entry_id`).

---

## Running Unit Tests

```bash
python3 -m pytest tests/test_parsers.py -v
```
