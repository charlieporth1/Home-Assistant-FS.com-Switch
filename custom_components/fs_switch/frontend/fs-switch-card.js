/**
 * FS.com Switch Card (S3900 / FSOS) for Home Assistant
 * Features:
 *  - Multi-switch auto-discovery & selector
 *  - Interactive rack-mount port faceplate (RJ45 + SFP+ uplinks)
 *  - One-click Port Admin Toggle & PoE Toggle
 *  - Live per-port & total bandwidth (Rx / Tx / Total Mbps)
 *  - CPU, RAM, Disk/Flash, Power, PoE Budget, Temperature, Uptime & Error stats
 *  - Switch Settings inspector & confirmable Reboot / Save Config actions
 */

class FSSwitchCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._selectedEntity = null;
    this._selectedPortSlug = null;
    this._activeTab = "ports"; // ports | bandwidth | settings
    this._confirmReboot = false;
    this._busyAction = null;
  }

  static getStubConfig() {
    return {
      title: "FS.com Switch",
      show_ports: true,
      show_bandwidth: true,
      show_settings: true,
    };
  }

  setConfig(config) {
    this._config = { ...config };
    if (config.entity) {
      this._selectedEntity = config.entity;
    }
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 8;
  }

  _discoverSwitchEntities() {
    if (!this._hass || !this._hass.states) return [];
    return Object.keys(this._hass.states)
      .filter((eid) => {
        if (!eid.startsWith("sensor.")) return false;
        const st = this._hass.states[eid];
        return (
          st &&
          st.attributes &&
          typeof st.attributes.entry_id === "string" &&
          Array.isArray(st.attributes.ports)
        );
      })
      .sort();
  }

  _getActiveStateObj() {
    const entities = this._discoverSwitchEntities();
    if (this._config.entity && this._hass?.states?.[this._config.entity]) {
      return { entityId: this._config.entity, stateObj: this._hass.states[this._config.entity], all: entities };
    }
    if (!this._selectedEntity || !entities.includes(this._selectedEntity)) {
      this._selectedEntity = entities[0] || null;
    }
    return {
      entityId: this._selectedEntity,
      stateObj: this._selectedEntity ? this._hass.states[this._selectedEntity] : null,
      all: entities,
    };
  }

  async _callService(service, data) {
    if (!this._hass) return;
    this._busyAction = service;
    this._render();
    try {
      await this._hass.callService("fs_switch", service, data);
    } catch (err) {
      console.error("FS Switch service error:", err);
    } finally {
      this._busyAction = null;
      this._confirmReboot = false;
      this._render();
    }
  }

  _fmtMbps(val) {
    const n = Number(val || 0);
    if (n >= 1000) return `${(n / 1000).toFixed(2)} Gbps`;
    if (n >= 10) return `${n.toFixed(1)} Mbps`;
    return `${n.toFixed(2)} Mbps`;
  }

  _barColor(pct) {
    if (pct >= 85) return "#ef4444";
    if (pct >= 65) return "#f59e0b";
    return "#22c55e";
  }

  _render() {
    if (!this.shadowRoot) return;
    const { entityId, stateObj, all } = this._getActiveStateObj();

    if (!stateObj) {
      this.shadowRoot.innerHTML = `
        <ha-card header="${this._config.title || "FS.com Switch"}">
          <div style="padding: 16px; color: var(--secondary-text-color);">
            No FS.com Switch entities found. Add a switch under
            <strong>Settings → Devices &amp; Services → Add Integration → FS.com Switch</strong>.
          </div>
        </ha-card>
      `;
      return;
    }

    const attrs = stateObj.attributes || {};
    const settings = attrs.settings || {};
    const ports = Array.isArray(attrs.ports) ? attrs.ports : [];
    const entryId = attrs.entry_id;
    const switchName = this._config.title || attrs.switch_name || settings.hostname || "FS.com Switch";

    const copperPorts = ports.filter((p) => !p.is_uplink);
    const uplinkPorts = ports.filter((p) => p.is_uplink);
    const selectedPort = ports.find((p) => p.slug === this._selectedPortSlug) || null;

    const cpu = Number(attrs.cpu_percent || 0);
    const mem = Number(attrs.memory_percent || 0);
    const disk = Number(attrs.disk_percent || 0);
    const poePct = Number(attrs.poe_utilization_percent || 0);
    const totalBw = Number(stateObj.state || 0);
    const totalRx = Number(attrs.total_rx_mbps || 0);
    const totalTx = Number(attrs.total_tx_mbps || 0);

    const switchSelectorHtml =
      all.length > 1 && !this._config.entity
        ? `<select class="switch-select" id="switchSelect">
            ${all
              .map((eid) => {
                const s = this._hass.states[eid];
                const label = s?.attributes?.switch_name || eid;
                return `<option value="${eid}" ${eid === entityId ? "selected" : ""}>${label}</option>`;
              })
              .join("")}
          </select>`
        : "";

    const renderPortTile = (p) => {
      const isSelected = p.slug === this._selectedPortSlug;
      let statusCls = "port-down";
      if (!p.admin_up) statusCls = "port-disabled";
      else if (p.link_up) statusCls = "port-up";
      const poeBadge = p.poe_delivering
        ? `<span class="poe-dot" title="PoE Delivering ${p.poe_power_w}W">⚡</span>`
        : p.poe_capable && p.poe_enabled
        ? `<span class="poe-ready" title="PoE Enabled">⚡</span>`
        : "";
      return `
        <button class="port-tile ${statusCls} ${p.is_uplink ? "port-sfp" : ""} ${isSelected ? "selected" : ""}"
                data-slug="${p.slug}"
                title="${p.name} ${p.description ? "(" + p.description + ")" : ""} • ${p.link_up ? p.speed_mbps + "M" : p.admin_up ? "No Link" : "Shutdown"} • ${this._fmtMbps(p.total_mbps)}">
          <div class="port-top">
            <span class="port-led"></span>
            ${poeBadge}
          </div>
          <div class="port-label">${p.short_name.replace(/^(Eth|Te|Gi)/i, "")}</div>
          <div class="port-bw">${p.link_up ? (p.total_mbps >= 1 ? Math.round(p.total_mbps) + "M" : "<1M") : (p.admin_up ? "--" : "OFF")}</div>
        </button>
      `;
    };

    const inspectorHtml = selectedPort
      ? `
        <div class="inspector">
          <div class="inspector-head">
            <div>
              <strong>${selectedPort.name}</strong>
              ${selectedPort.description ? `<span class="pill">${selectedPort.description}</span>` : ""}
              <span class="pill">VLAN ${selectedPort.vlan || "1"}</span>
              <span class="pill">${selectedPort.media_type}</span>
              <span class="pill">${selectedPort.link_up ? `${selectedPort.speed_mbps} Mbps ${selectedPort.duplex}` : selectedPort.admin_up ? "Link Down" : "Admin Shutdown"}</span>
            </div>
            <button class="btn-icon" id="closeInspector" title="Close">✕</button>
          </div>
          <div class="inspector-metrics">
            <div class="mini-stat"><span>RX Rate</span><strong>${this._fmtMbps(selectedPort.rx_mbps)}</strong><small>${selectedPort.rx_pps} pps</small></div>
            <div class="mini-stat"><span>TX Rate</span><strong>${this._fmtMbps(selectedPort.tx_mbps)}</strong><small>${selectedPort.tx_pps} pps</small></div>
            <div class="mini-stat"><span>Errors / Discards</span><strong>${selectedPort.rx_errors + selectedPort.tx_errors} / ${selectedPort.rx_discards + selectedPort.tx_discards}</strong><small>RX+TX</small></div>
            ${
              selectedPort.poe_capable
                ? `<div class="mini-stat"><span>PoE Power</span><strong>${selectedPort.poe_power_w} W</strong><small>${selectedPort.poe_class} (${selectedPort.poe_enabled ? "On" : "Off"})</small></div>`
                : ""
            }
          </div>
          <div class="inspector-actions">
            <button class="btn ${selectedPort.admin_up ? "btn-danger" : "btn-ok"}" id="togglePortBtn" ${this._busyAction ? "disabled" : ""}>
              ${selectedPort.admin_up ? "Shutdown Port" : "Enable Port"}
            </button>
            ${
              selectedPort.poe_capable
                ? `<button class="btn ${selectedPort.poe_enabled ? "btn-warn" : "btn-ok"}" id="togglePoeBtn" ${this._busyAction ? "disabled" : ""}>
                    ${selectedPort.poe_enabled ? "Disable PoE ⚡" : "Enable PoE ⚡"}
                  </button>`
                : ""
            }
          </div>
        </div>
      `
      : `<div class="hint">Click any port above to inspect live bandwidth, errors, and toggle Port or PoE.</div>`;

    const sortedBwPorts = [...ports].sort((a, b) => b.total_mbps - a.total_mbps);
    const maxPortBw = Math.max(1, ...sortedBwPorts.map((p) => p.total_mbps));
    const bandwidthTabHtml = `
      <div class="bw-table">
        ${sortedBwPorts
          .slice(0, 16)
          .map((p) => {
            const pct = Math.min(100, (p.total_mbps / maxPortBw) * 100);
            return `
              <div class="bw-row">
                <div class="bw-name">
                  <span class="dot ${p.link_up ? "dot-up" : "dot-down"}"></span>
                  <strong>${p.short_name}</strong>
                  <span class="muted">${p.description || ""}</span>
                </div>
                <div class="bw-bar-wrap">
                  <div class="bw-bar" style="width:${pct}%"></div>
                </div>
                <div class="bw-vals">
                  <span>↓ ${this._fmtMbps(p.rx_mbps)}</span>
                  <span>↑ ${this._fmtMbps(p.tx_mbps)}</span>
                </div>
              </div>
            `;
          })
          .join("")}
      </div>
    `;

    const settingsTabHtml = `
      <div class="settings-grid">
        <div class="setting-item"><span>Hostname</span><strong>${settings.hostname || "N/A"}</strong></div>
        <div class="setting-item"><span>Model</span><strong>${settings.model || "S3900"}</strong></div>
        <div class="setting-item"><span>Firmware</span><strong>${settings.firmware_version || "Unknown"}</strong></div>
        <div class="setting-item"><span>Management IP</span><strong>${settings.management_ip || attrs.host || "N/A"}</strong></div>
        <div class="setting-item"><span>Base MAC</span><strong>${settings.base_mac || "N/A"}</strong></div>
        <div class="setting-item"><span>Serial Number</span><strong>${settings.serial_number || "N/A"}</strong></div>
        <div class="setting-item"><span>STP</span><strong>${settings.stp_enabled ? settings.stp_mode || "Enabled" : "Disabled"}</strong></div>
        <div class="setting-item"><span>SSH / SNMP</span><strong>${settings.ssh_enabled ? "SSH On" : "SSH Off"} / ${settings.snmp_enabled ? "SNMP On" : "SNMP Off"}</strong></div>
        <div class="setting-item"><span>Fan / PSU</span><strong>${attrs.fan_status || "OK"} / ${attrs.psu_status || "OK"}</strong></div>
        <div class="setting-item"><span>PoE Support</span><strong>${settings.poe_supported ? `Yes (${attrs.poe_budget_w || 0}W Budget)` : "Non-PoE Model"}</strong></div>
      </div>
      <div class="vlans-box">
        <span>VLANs (${(settings.vlans || []).length}):</span>
        <div class="vlan-pills">
          ${(settings.vlans || []).length ? settings.vlans.map((v) => `<span class="pill">${v}</span>`).join("") : `<span class="muted">Default VLAN 1</span>`}
        </div>
      </div>
    `;

    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; }
        ha-card {
          padding: 16px;
          background: var(--ha-card-background, var(--card-background-color, #1c1e24));
          color: var(--primary-text-color, #e5e7eb);
          border-radius: var(--ha-card-border-radius, 12px);
        }
        .header {
          display: flex;
          flex-wrap: wrap;
          justify-content: space-between;
          align-items: center;
          gap: 10px;
          margin-bottom: 14px;
        }
        .title-block h2 {
          margin: 0;
          font-size: 1.15rem;
          font-weight: 600;
          display: flex;
          align-items: center;
          gap: 8px;
        }
        .subtitle {
          font-size: 0.78rem;
          color: var(--secondary-text-color, #9ca3af);
          margin-top: 2px;
        }
        .header-controls {
          display: flex;
          align-items: center;
          gap: 8px;
          flex-wrap: wrap;
        }
        .switch-select {
          background: var(--secondary-background-color, #2a2d36);
          color: var(--primary-text-color, #fff);
          border: 1px solid var(--divider-color, #3f4451);
          border-radius: 8px;
          padding: 5px 10px;
          font-size: 0.82rem;
        }
        .stats-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(125px, 1fr));
          gap: 10px;
          margin-bottom: 14px;
        }
        .stat-card {
          background: var(--secondary-background-color, rgba(255,255,255,0.04));
          border: 1px solid var(--divider-color, rgba(255,255,255,0.08));
          border-radius: 10px;
          padding: 10px 12px;
        }
        .stat-label {
          font-size: 0.72rem;
          text-transform: uppercase;
          letter-spacing: 0.04em;
          color: var(--secondary-text-color, #9ca3af);
        }
        .stat-val {
          font-size: 1.05rem;
          font-weight: 700;
          margin: 3px 0;
        }
        .stat-sub {
          font-size: 0.72rem;
          color: var(--secondary-text-color, #9ca3af);
        }
        .progress {
          height: 5px;
          background: rgba(128,128,128,0.22);
          border-radius: 99px;
          overflow: hidden;
          margin-top: 6px;
        }
        .progress > div { height: 100%; border-radius: 99px; transition: width 0.3s ease; }

        .tabs {
          display: flex;
          gap: 6px;
          border-bottom: 1px solid var(--divider-color, rgba(255,255,255,0.1));
          margin-bottom: 12px;
          padding-bottom: 8px;
        }
        .tab-btn {
          background: transparent;
          border: 1px solid transparent;
          color: var(--secondary-text-color, #9ca3af);
          padding: 5px 12px;
          border-radius: 8px;
          cursor: pointer;
          font-size: 0.84rem;
          font-weight: 600;
        }
        .tab-btn.active {
          background: var(--primary-color, #03a9f4);
          color: #fff;
        }

        .chassis {
          background: #111318;
          border: 1px solid #2c313d;
          border-radius: 10px;
          padding: 12px;
          display: flex;
          flex-wrap: wrap;
          gap: 14px;
          align-items: center;
        }
        .port-group {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(46px, 1fr));
          gap: 6px;
          flex: 1 1 320px;
        }
        .uplink-group {
          display: grid;
          grid-template-columns: repeat(2, 54px);
          gap: 6px;
          padding-left: 12px;
          border-left: 1px dashed #374151;
        }
        .port-tile {
          background: #1d212b;
          border: 1px solid #323846;
          border-radius: 6px;
          padding: 4px 3px;
          color: #e5e7eb;
          cursor: pointer;
          display: flex;
          flex-direction: column;
          align-items: center;
          transition: transform 0.1s ease, border-color 0.15s ease;
        }
        .port-tile:hover { transform: translateY(-1px); border-color: #60a5fa; }
        .port-tile.selected { border: 2px solid #38bdf8; background: #1e293b; }
        .port-sfp { background: #1a2232; border-color: #3b4b6b; }
        .port-top { display: flex; align-items: center; justify-content: space-between; width: 100%; padding: 0 3px; font-size: 9px; }
        .port-led { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
        .port-up .port-led { background: #22c55e; box-shadow: 0 0 6px #22c55e; }
        .port-down .port-led { background: #6b7280; }
        .port-disabled .port-led { background: #ef4444; }
        .port-disabled { opacity: 0.55; }
        .poe-dot { color: #facc15; font-size: 10px; }
        .poe-ready { color: #64748b; font-size: 9px; }
        .port-label { font-size: 0.72rem; font-weight: 700; margin-top: 2px; }
        .port-bw { font-size: 0.62rem; color: #9ca3af; }

        .inspector {
          margin-top: 12px;
          background: var(--secondary-background-color, rgba(255,255,255,0.04));
          border: 1px solid var(--divider-color, rgba(255,255,255,0.1));
          border-radius: 10px;
          padding: 12px;
        }
        .inspector-head {
          display: flex;
          justify-content: space-between;
          align-items: center;
          flex-wrap: wrap;
          gap: 6px;
          margin-bottom: 10px;
        }
        .inspector-metrics {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
          gap: 8px;
          margin-bottom: 10px;
        }
        .mini-stat {
          background: rgba(0,0,0,0.18);
          border-radius: 8px;
          padding: 8px;
          display: flex;
          flex-direction: column;
        }
        .mini-stat span { font-size: 0.7rem; color: var(--secondary-text-color, #9ca3af); }
        .mini-stat strong { font-size: 0.92rem; }
        .mini-stat small { font-size: 0.68rem; color: var(--secondary-text-color, #9ca3af); }
        .inspector-actions { display: flex; gap: 8px; flex-wrap: wrap; }

        .btn {
          border: none;
          border-radius: 8px;
          padding: 7px 12px;
          font-size: 0.8rem;
          font-weight: 600;
          cursor: pointer;
          color: #fff;
          background: #3b82f6;
        }
        .btn:disabled { opacity: 0.5; cursor: not-allowed; }
        .btn-ok { background: #16a34a; }
        .btn-warn { background: #d97706; }
        .btn-danger { background: #dc2626; }
        .btn-ghost {
          background: var(--secondary-background-color, rgba(255,255,255,0.08));
          color: var(--primary-text-color, #e5e7eb);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.15));
        }
        .btn-icon {
          background: transparent;
          border: none;
          color: var(--secondary-text-color, #9ca3af);
          cursor: pointer;
          font-size: 1rem;
        }
        .pill {
          display: inline-block;
          background: rgba(59,130,246,0.18);
          color: #93c5fd;
          border-radius: 99px;
          padding: 2px 8px;
          font-size: 0.72rem;
          margin-left: 4px;
        }
        .hint {
          margin-top: 10px;
          font-size: 0.78rem;
          color: var(--secondary-text-color, #9ca3af);
          text-align: center;
        }
        .bw-table { display: flex; flex-direction: column; gap: 7px; }
        .bw-row {
          display: grid;
          grid-template-columns: 160px 1fr 165px;
          align-items: center;
          gap: 10px;
          font-size: 0.8rem;
        }
        .bw-name { display: flex; align-items: center; gap: 6px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
        .bw-bar-wrap { height: 8px; background: rgba(128,128,128,0.2); border-radius: 99px; overflow: hidden; }
        .bw-bar { height: 100%; background: linear-gradient(90deg, #38bdf8, #818cf8); border-radius: 99px; }
        .bw-vals { display: flex; justify-content: flex-end; gap: 8px; font-variant-numeric: tabular-nums; font-size: 0.75rem; }
        .dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
        .dot-up { background: #22c55e; }
        .dot-down { background: #6b7280; }
        .muted { color: var(--secondary-text-color, #9ca3af); font-size: 0.75rem; }

        .settings-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
          gap: 8px;
        }
        .setting-item {
          background: var(--secondary-background-color, rgba(255,255,255,0.04));
          border-radius: 8px;
          padding: 8px 10px;
          display: flex;
          flex-direction: column;
        }
        .setting-item span { font-size: 0.7rem; color: var(--secondary-text-color, #9ca3af); }
        .setting-item strong { font-size: 0.84rem; margin-top: 2px; word-break: break-all; }
        .vlans-box { margin-top: 10px; font-size: 0.8rem; }
        .vlan-pills { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
      </style>

      <ha-card>
        <div class="header">
          <div class="title-block">
            <h2>
              <span class="dot dot-up"></span>
              ${switchName}
              <span class="pill">${settings.model || "S3900"}</span>
            </h2>
            <div class="subtitle">
              ${attrs.host || settings.management_ip || ""} • Uptime: ${attrs.uptime || "N/A"} • Temp: ${attrs.temperature_c != null ? attrs.temperature_c + "°C" : "N/A"} • Active: ${attrs.active_ports || 0}/${attrs.total_ports || 0}
            </div>
          </div>
          <div class="header-controls">
            ${switchSelectorHtml}
            <button class="btn btn-ghost" id="saveBtn" title="Save Running Config" ${this._busyAction ? "disabled" : ""}>Save</button>
            ${
              this._confirmReboot
                ? `<button class="btn btn-danger" id="confirmRebootBtn">Confirm Reboot?</button>
                   <button class="btn btn-ghost" id="cancelRebootBtn">Cancel</button>`
                : `<button class="btn btn-danger" id="rebootBtn" ${this._busyAction ? "disabled" : ""}>Reboot</button>`
            }
          </div>
        </div>

        <div class="stats-grid">
          <div class="stat-card">
            <div class="stat-label">Total Bandwidth</div>
            <div class="stat-val">${this._fmtMbps(totalBw)}</div>
            <div class="stat-sub">↓ ${this._fmtMbps(totalRx)} • ↑ ${this._fmtMbps(totalTx)}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Power / PoE</div>
            <div class="stat-val">${Number(attrs.power_usage_w || 0).toFixed(1)} W</div>
            <div class="stat-sub">${attrs.poe_supported ? `PoE ${Number(attrs.poe_power_w || 0).toFixed(1)} / ${Number(attrs.poe_budget_w || 0)}W` : `PSU: ${attrs.psu_status || "OK"}`}</div>
            ${attrs.poe_supported ? `<div class="progress"><div style="width:${Math.min(100, poePct)}%;background:${this._barColor(poePct)}"></div></div>` : ""}
          </div>
          <div class="stat-card">
            <div class="stat-label">CPU Usage</div>
            <div class="stat-val">${cpu.toFixed(1)}%</div>
            <div class="progress"><div style="width:${Math.min(100, cpu)}%;background:${this._barColor(cpu)}"></div></div>
          </div>
          <div class="stat-card">
            <div class="stat-label">RAM Usage</div>
            <div class="stat-val">${mem.toFixed(1)}%</div>
            <div class="stat-sub">${Number(attrs.memory_used_mb || 0).toFixed(0)} / ${Number(attrs.memory_total_mb || 0).toFixed(0)} MB</div>
            <div class="progress"><div style="width:${Math.min(100, mem)}%;background:${this._barColor(mem)}"></div></div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Disk / Flash</div>
            <div class="stat-val">${disk.toFixed(1)}%</div>
            <div class="stat-sub">${Number(attrs.disk_used_mb || 0).toFixed(1)} / ${Number(attrs.disk_total_mb || 0).toFixed(1)} MB</div>
            <div class="progress"><div style="width:${Math.min(100, disk)}%;background:${this._barColor(disk)}"></div></div>
          </div>
        </div>

        <div class="tabs">
          <button class="tab-btn ${this._activeTab === "ports" ? "active" : ""}" data-tab="ports">Ports (${ports.length})</button>
          <button class="tab-btn ${this._activeTab === "bandwidth" ? "active" : ""}" data-tab="bandwidth">Bandwidth</button>
          <button class="tab-btn ${this._activeTab === "settings" ? "active" : ""}" data-tab="settings">Settings &amp; Stats</button>
        </div>

        ${
          this._activeTab === "ports"
            ? `
              <div class="chassis">
                <div class="port-group">${copperPorts.map(renderPortTile).join("")}</div>
                ${uplinkPorts.length ? `<div class="uplink-group">${uplinkPorts.map(renderPortTile).join("")}</div>` : ""}
              </div>
              ${inspectorHtml}
            `
            : this._activeTab === "bandwidth"
            ? bandwidthTabHtml
            : settingsTabHtml
        }
      </ha-card>
    `;

    // Bind events
    const sel = this.shadowRoot.getElementById("switchSelect");
    if (sel) {
      sel.addEventListener("change", (e) => {
        this._selectedEntity = e.target.value;
        this._selectedPortSlug = null;
        this._render();
      });
    }

    this.shadowRoot.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._activeTab = btn.dataset.tab;
        this._render();
      });
    });

    this.shadowRoot.querySelectorAll(".port-tile").forEach((tile) => {
      tile.addEventListener("click", () => {
        const slug = tile.dataset.slug;
        this._selectedPortSlug = this._selectedPortSlug === slug ? null : slug;
        this._render();
      });
    });

    const closeBtn = this.shadowRoot.getElementById("closeInspector");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => {
        this._selectedPortSlug = null;
        this._render();
      });
    }

    const togglePortBtn = this.shadowRoot.getElementById("togglePortBtn");
    if (togglePortBtn && selectedPort) {
      togglePortBtn.addEventListener("click", () => {
        this._callService("set_port", {
          entry_id: entryId,
          port: selectedPort.name,
          enabled: !selectedPort.admin_up,
        });
      });
    }

    const togglePoeBtn = this.shadowRoot.getElementById("togglePoeBtn");
    if (togglePoeBtn && selectedPort) {
      togglePoeBtn.addEventListener("click", () => {
        this._callService("set_poe", {
          entry_id: entryId,
          port: selectedPort.name,
          enabled: !selectedPort.poe_enabled,
        });
      });
    }

    const saveBtn = this.shadowRoot.getElementById("saveBtn");
    if (saveBtn) {
      saveBtn.addEventListener("click", () => {
        this._callService("save_config", { entry_id: entryId });
      });
    }

    const rebootBtn = this.shadowRoot.getElementById("rebootBtn");
    if (rebootBtn) {
      rebootBtn.addEventListener("click", () => {
        this._confirmReboot = true;
        this._render();
      });
    }

    const cancelRebootBtn = this.shadowRoot.getElementById("cancelRebootBtn");
    if (cancelRebootBtn) {
      cancelRebootBtn.addEventListener("click", () => {
        this._confirmReboot = false;
        this._render();
      });
    }

    const confirmRebootBtn = this.shadowRoot.getElementById("confirmRebootBtn");
    if (confirmRebootBtn) {
      confirmRebootBtn.addEventListener("click", () => {
        this._callService("reboot", { entry_id: entryId });
      });
    }
  }
}

if (!customElements.get("fs-switch-card")) {
  customElements.define("fs-switch-card", FSSwitchCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "fs-switch-card")) {
  window.customCards.push({
    type: "fs-switch-card",
    name: "FS.com Switch Card",
    description:
      "Interactive FS.com S3900 / FSOS switch rack card with port & PoE toggles, bandwidth, CPU/RAM/Disk, power, settings, and reboot.",
    preview: true,
  });
}
