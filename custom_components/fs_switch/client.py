"""Async SSH client, FSOS S3900 CLI parsers, and demo simulator for FS.com switches."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
import random
import re
import time
from typing import Any

import asyncssh

from .const import (
    DEFAULT_DEMO_MODEL,
    DEFAULT_PORT,
    DEFAULT_TIMEOUT,
    POE_SYNTAX_AUTO,
    POE_SYNTAX_CISCO,
    POE_SYNTAX_FSOS,
)
from .models import PoeSummary, PortInfo, SwitchSettings, SwitchState, SystemStats

_LOGGER = logging.getLogger(__name__)

# Regex to strip ANSI escape sequences from switch CLI output
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# Prompt detection for FSOS / S3900 (e.g., "Switch#", "FS>", "S3900_config#", "Switch(config-if)#")
_PROMPT_RE = re.compile(r"[^\r\n]*[#>]\s*$")
_MORE_RE = re.compile(r"--\s*More\s*--", re.IGNORECASE)


def _clean_output(text: str) -> str:
    """Strip ANSI codes and normalize line endings."""
    text = _ANSI_RE.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text


def normalize_port_slug(name: str) -> str:
    """Create a stable, HA-friendly slug from an FSOS interface name."""
    cleaned = name.strip().lower()
    cleaned = cleaned.replace("tengigabitethernet", "te")
    cleaned = cleaned.replace("tgigaethernet", "tg")
    cleaned = cleaned.replace("gigabitethernet", "gi")
    cleaned = cleaned.replace("gigaethernet", "g")
    cleaned = cleaned.replace("fastethernet", "fa")
    cleaned = cleaned.replace("ethernet", "eth")
    cleaned = re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_")
    return cleaned


def make_short_port_name(name: str) -> str:
    """Create a compact display label like 'Eth1/1', 'Gi0/1', 'Te0/1'."""
    s = name.strip()
    replacements = [
        (r"(?i)^TenGigabitEthernet\s*", "Te"),
        (r"(?i)^TGigaEthernet\s*", "TG"),
        (r"(?i)^GigabitEthernet\s*", "Gi"),
        (r"(?i)^GigaEthernet\s*", "G"),
        (r"(?i)^FastEthernet\s*", "Fa"),
        (r"(?i)^Ethernet\s*", "Eth"),
        (r"(?i)^eth-", "Eth"),
    ]
    for pattern, repl in replacements:
        if re.match(pattern, s):
            return re.sub(pattern, repl, s)
    return s


def _extract_port_sort_key(name: str) -> tuple[int, tuple[int, ...]]:
    """Sort uplink ports after access ports, numerically by slot/port."""
    is_uplink = 1 if re.search(r"(?i)(ten|tg|sfp|25g|40g|100g)", name) else 0
    nums = tuple(int(n) for n in re.findall(r"\d+", name))
    return (is_uplink, nums or (0,))


# ---------------------------------------------------------------------------
# Pure FSOS / S3900 CLI Parsers
# ---------------------------------------------------------------------------


def parse_version(output: str) -> dict[str, Any]:
    """Parse FSOS `show version` output."""
    result: dict[str, Any] = {
        "model": "S3900",
        "firmware_version": "Unknown",
        "serial_number": "",
        "base_mac": "",
        "hostname": "",
        "uptime_str": "Unknown",
        "uptime_seconds": 0,
        "memory_total_kb": 0,
        "flash_total_kb": 0,
    }
    if not output:
        return result

    # Model & Version: "S3900-48T6S-R Series Software, Version 2.2.0F Build 107821"
    m = re.search(
        r"(S\d{4}[A-Za-z0-9\-]*)\s+Series\s+Software,\s+Version\s+([^\r\n,]+)",
        output,
        re.IGNORECASE,
    )
    if m:
        result["model"] = m.group(1).strip()
        result["firmware_version"] = m.group(2).strip()
    else:
        m_model = re.search(r"\b(S\d{4}[A-Za-z0-9\-]*)\b", output)
        if m_model:
            result["model"] = m_model.group(1).strip()
        m_ver = re.search(r"Version\s+([^\r\n,]+)", output, re.IGNORECASE)
        if m_ver:
            result["firmware_version"] = m_ver.group(1).strip()

    # Memory / Flash hardware line:
    # "FS S3900-48T6S-R RISC 524288K bytes of memory, 16384K bytes of flash"
    m_mem = re.search(r"(\d+)\s*K\s+bytes\s+of\s+memory", output, re.IGNORECASE)
    if m_mem:
        result["memory_total_kb"] = int(m_mem.group(1))
    m_flash = re.search(r"(\d+)\s*K\s+bytes\s+of\s+flash", output, re.IGNORECASE)
    if m_flash:
        result["flash_total_kb"] = int(m_flash.group(1))

    # Base MAC address
    m_mac = re.search(
        r"(?:Base\s+ethernet\s+MAC\s+Address|MAC\s+Address)\s*:\s*([0-9a-fA-F:\.-]{11,17})",
        output,
        re.IGNORECASE,
    )
    if m_mac:
        result["base_mac"] = m_mac.group(1).strip().lower()

    # Serial number
    m_sn = re.search(
        r"(?:Serial\s+(?:Number|No\.?)|System\s+serial\s+number)\s*:\s*([A-Za-z0-9\-]+)",
        output,
        re.IGNORECASE,
    )
    if m_sn:
        result["serial_number"] = m_sn.group(1).strip()

    # Uptime: "fs01 uptime is 19:11:58:47" or "Switch uptime is 5 days, 3 hours, 12 minutes"
    m_up_colon = re.search(
        r"(\S+)\s+uptime\s+is\s+(\d+):(\d+):(\d+):(\d+)", output, re.IGNORECASE
    )
    if m_up_colon:
        result["hostname"] = m_up_colon.group(1).strip()
        d, h, mi, s = (int(m_up_colon.group(i)) for i in range(2, 6))
        result["uptime_seconds"] = d * 86400 + h * 3600 + mi * 60 + s
        result["uptime_str"] = f"{d}d {h}h {mi}m {s}s"
    else:
        m_up_words = re.search(r"(\S+)\s+uptime\s+is\s+([^\r\n]+)", output, re.IGNORECASE)
        if m_up_words:
            result["hostname"] = m_up_words.group(1).strip()
            up_text = m_up_words.group(2).split(", The current time")[0].strip()
            result["uptime_str"] = up_text
            secs = 0
            for val, unit in re.findall(r"(\d+)\s*(week|day|hour|minute|second)", up_text, re.I):
                v = int(val)
                u = unit.lower()
                if u == "week":
                    secs += v * 604800
                elif u == "day":
                    secs += v * 86400
                elif u == "hour":
                    secs += v * 3600
                elif u == "minute":
                    secs += v * 60
                elif u == "second":
                    secs += v
            result["uptime_seconds"] = secs

    return result


def parse_cpu(output: str) -> tuple[float, float, float]:
    """Parse FSOS `show cpu` / `show cpu utilization` output -> (5s, 1m, 5m)."""
    c5 = c1m = c5m = 0.0
    if not output:
        return (c5, c1m, c5m)

    m5 = re.search(r"five\s+seconds\s*:\s*([\d.]+)\s*%", output, re.IGNORECASE)
    m1m = re.search(r"one\s+minute\s*:\s*([\d.]+)\s*%", output, re.IGNORECASE)
    m5m = re.search(r"five\s+minutes\s*:\s*([\d.]+)\s*%", output, re.IGNORECASE)

    if m5:
        c5 = float(m5.group(1))
    if m1m:
        c1m = float(m1m.group(1))
    if m5m:
        c5m = float(m5m.group(1))

    # Alternate format: "CPU utilization: 12%" or "5 sec: 4%, 1 min: 3%, 5 min: 2%"
    if not (m5 or m1m or m5m):
        m_alt = re.search(
            r"5\s*sec\w*\s*[:=]\s*([\d.]+)%.*?1\s*min\w*\s*[:=]\s*([\d.]+)%.*?5\s*min\w*\s*[:=]\s*([\d.]+)%",
            output,
            re.IGNORECASE | re.DOTALL,
        )
        if m_alt:
            c5, c1m, c5m = float(m_alt.group(1)), float(m_alt.group(2)), float(m_alt.group(3))
        else:
            m_any = re.search(r"CPU\s+(?:utilization|usage)\s*[:=]\s*([\d.]+)\s*%", output, re.I)
            if m_any:
                c5 = c1m = c5m = float(m_any.group(1))

    return (round(c5, 2), round(c1m, 2), round(c5m, 2))


def parse_memory(output: str, fallback_total_kb: int = 0) -> dict[str, float]:
    """Parse FSOS `show memory` output."""
    total_mb = round(fallback_total_kb / 1024.0, 2) if fallback_total_kb else 0.0
    used_mb = 0.0
    free_mb = 0.0
    pct = 0.0

    if not output:
        return {
            "memory_percent": pct,
            "memory_used_mb": used_mb,
            "memory_total_mb": total_mb,
            "memory_free_mb": free_mb,
        }

    def _to_mb(val: float, unit: str) -> float:
        u = unit.lower()
        if u.startswith("g"):
            return val * 1024.0
        if u.startswith("m"):
            return val
        if u.startswith("k"):
            return val / 1024.0
        return val / (1024.0 * 1024.0)

    m_tot = re.search(r"Total\s+Memory\s*:\s*([\d.]+)\s*(bytes|kb|k|mb|m|gb|g)?", output, re.I)
    m_used = re.search(r"Used\s+Memory\s*:\s*([\d.]+)\s*(bytes|kb|k|mb|m|gb|g)?", output, re.I)
    m_free = re.search(r"Free\s+Memory\s*:\s*([\d.]+)\s*(bytes|kb|k|mb|m|gb|g)?", output, re.I)
    m_pct = re.search(
        r"(?:Used\s+percent|Memory\s+(?:utilization|usage))\s*:\s*([\d.]+)\s*%", output, re.I
    )

    if m_tot:
        total_mb = _to_mb(float(m_tot.group(1)), m_tot.group(2) or "bytes")
    if m_used:
        used_mb = _to_mb(float(m_used.group(1)), m_used.group(2) or "bytes")
    if m_free:
        free_mb = _to_mb(float(m_free.group(1)), m_free.group(2) or "bytes")

    if total_mb > 0 and used_mb == 0 and free_mb > 0:
        used_mb = max(0.0, total_mb - free_mb)
    elif total_mb > 0 and free_mb == 0 and used_mb > 0:
        free_mb = max(0.0, total_mb - used_mb)

    if m_pct:
        pct = float(m_pct.group(1))
    elif total_mb > 0:
        pct = (used_mb / total_mb) * 100.0

    if used_mb == 0 and total_mb > 0 and pct > 0:
        used_mb = total_mb * (pct / 100.0)
        free_mb = max(0.0, total_mb - used_mb)

    return {
        "memory_percent": round(pct, 2),
        "memory_used_mb": round(used_mb, 2),
        "memory_total_mb": round(total_mb, 2),
        "memory_free_mb": round(free_mb, 2),
    }


def parse_disk(output: str, fallback_total_kb: int = 0) -> dict[str, float]:
    """Parse FSOS `dir` / `show flash` output for flash/disk usage."""
    total_mb = round(fallback_total_kb / 1024.0, 2) if fallback_total_kb else 0.0
    used_mb = 0.0
    free_mb = 0.0
    pct = 0.0

    if not output:
        return {
            "disk_percent": pct,
            "disk_used_mb": used_mb,
            "disk_total_mb": total_mb,
            "disk_free_mb": free_mb,
        }

    # Format 1: "16384 KB total (6144 KB free)" or "16777216 bytes total (6291456 bytes free)"
    m_tf = re.search(
        r"([\d,]+)\s*(bytes|kb|k|mb|m)\s+total\s*\(\s*([\d,]+)\s*(bytes|kb|k|mb|m)\s+free\s*\)",
        output,
        re.IGNORECASE,
    )
    if m_tf:
        t_val = float(m_tf.group(1).replace(",", ""))
        t_unit = m_tf.group(2).lower()
        f_val = float(m_tf.group(3).replace(",", ""))
        f_unit = m_tf.group(4).lower()
        total_mb = t_val / (1024 * 1024) if t_unit.startswith("b") else (t_val / 1024 if t_unit.startswith("k") else t_val)
        free_mb = f_val / (1024 * 1024) if f_unit.startswith("b") else (f_val / 1024 if f_unit.startswith("k") else f_val)
        used_mb = max(0.0, total_mb - free_mb)
    else:
        # Format 2: "Free space: 8192 KB" / "Used space: 4096 KB"
        m_free = re.search(r"Free\s+(?:space|size)?\s*[:=]\s*([\d,]+)\s*(bytes|kb|k|mb|m)?", output, re.I)
        m_used = re.search(r"Used\s+(?:space|size)?\s*[:=]\s*([\d,]+)\s*(bytes|kb|k|mb|m)?", output, re.I)
        if m_free:
            f_val = float(m_free.group(1).replace(",", ""))
            u = (m_free.group(2) or "bytes").lower()
            free_mb = f_val / (1024 * 1024) if u.startswith("b") else (f_val / 1024 if u.startswith("k") else f_val)
        if m_used:
            u_val = float(m_used.group(1).replace(",", ""))
            u = (m_used.group(2) or "bytes").lower()
            used_mb = u_val / (1024 * 1024) if u.startswith("b") else (u_val / 1024 if u.startswith("k") else u_val)

        # Fallback: sum individual file sizes in `dir` listing if no summary line
        if used_mb == 0 and free_mb == 0:
            file_bytes = 0
            for line in output.splitlines():
                # e.g. "-rw-r--r--  1  root  4521984  Jan 01 00:00  Switch.bin" or "1  -rw-  4521984  startup-config"
                m_file = re.search(r"\s(\d{4,10})\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|\d{4}-\d{2}-\d{2})", line)
                if m_file:
                    file_bytes += int(m_file.group(1))
            if file_bytes > 0:
                used_mb = file_bytes / (1024.0 * 1024.0)

        if total_mb > 0 and free_mb > 0 and used_mb == 0:
            used_mb = max(0.0, total_mb - free_mb)
        elif total_mb > 0 and used_mb > 0 and free_mb == 0:
            free_mb = max(0.0, total_mb - used_mb)
        elif total_mb == 0 and (used_mb > 0 or free_mb > 0):
            total_mb = used_mb + free_mb

    if total_mb > 0:
        pct = min(100.0, (used_mb / total_mb) * 100.0)

    return {
        "disk_percent": round(pct, 2),
        "disk_used_mb": round(used_mb, 2),
        "disk_total_mb": round(total_mb, 2),
        "disk_free_mb": round(free_mb, 2),
    }


def parse_environment(output: str) -> dict[str, Any]:
    """Parse FSOS `show environment` / `show power` output."""
    res: dict[str, Any] = {
        "temperature_c": None,
        "fan_status": "OK",
        "psu_status": "OK",
        "system_power_w": None,
    }
    if not output:
        return res

    # Temperature: "Temperature: 42 C" or "Current Temp: 38.5C" or "39°C"
    m_temp = re.search(
        r"(?:temp(?:erature)?|sensor)[^\r\n]*?(\d+(?:\.\d+)?)\s*(?:°?\s*C\b)",
        output,
        re.IGNORECASE,
    )
    if m_temp:
        res["temperature_c"] = float(m_temp.group(1))

    # Fan status
    if re.search(r"fan[^\r\n]*(?:fail|fault|alarm|error|down)", output, re.IGNORECASE):
        res["fan_status"] = "Fault"
    elif re.search(r"fan[^\r\n]*(?:normal|ok|good|running)", output, re.IGNORECASE):
        res["fan_status"] = "OK"

    # Power supply status
    if re.search(r"(?:power|psu)[^\r\n]*(?:fail|fault|absent|down)", output, re.IGNORECASE):
        res["psu_status"] = "Fault"
    elif re.search(r"(?:power|psu)[^\r\n]*(?:normal|ok|good|up)", output, re.IGNORECASE):
        res["psu_status"] = "OK"

    # System power draw if reported (e.g. "Total Power: 45.2 W" or "Power Consumption: 32W")
    m_pwr = re.search(
        r"(?:system\s+power|power\s+consumption|total\s+power)\s*[:=]\s*([\d.]+)\s*W",
        output,
        re.IGNORECASE,
    )
    if m_pwr:
        res["system_power_w"] = float(m_pwr.group(1))

    return res


def parse_interfaces(
    detailed_output: str,
    brief_output: str = "",
    prev_ports: dict[str, PortInfo] | None = None,
    elapsed_sec: float = 0.0,
) -> dict[str, PortInfo]:
    """Parse FSOS `show interface` and optional `show interface brief` output."""
    ports: dict[str, PortInfo] = {}
    prev_ports = prev_ports or {}

    # 1. Parse detailed `show interface` blocks
    # Split on lines like "Ethernet 1/1 is up, line protocol is up" or
    # "GigabitEthernet0/1 is administratively down, line protocol is down"
    header_re = re.compile(
        r"^(?P<name>(?:TenGigabitEthernet|TGigaEthernet|GigabitEthernet|GigaEthernet|FastEthernet|Ethernet)\s*\d+(?:/\d+)*)\s+is\s+(?P<admin>administratively\s+down|up|down),\s+line\s+protocol\s+is\s+(?P<link>up|down)",
        re.IGNORECASE | re.MULTILINE,
    )
    matches = list(header_re.finditer(detailed_output or ""))

    for idx, m in enumerate(matches):
        start = m.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(detailed_output)
        block = detailed_output[start:end]

        name = re.sub(r"\s+", " ", m.group("name").strip())
        slug = normalize_port_slug(name)
        admin_str = m.group("admin").lower()
        link_str = m.group("link").lower()
        admin_up = "administratively down" not in admin_str
        link_up = link_str == "up" and admin_up

        is_uplink = bool(re.search(r"(?i)(ten|tg|sfp|25g|40g)", name))

        desc = ""
        m_desc = re.search(r"Description\s*:\s*([^\r\n]+)", block, re.IGNORECASE)
        if m_desc:
            desc = m_desc.group(1).strip()

        speed_mbps = 0
        m_spd = re.search(r"(\d+)\s*(?:Mb/s|Mbps)", block, re.IGNORECASE)
        if m_spd:
            speed_mbps = int(m_spd.group(1))
        else:
            m_g = re.search(r"(\d+)\s*(?:Gb/s|Gbps)", block, re.IGNORECASE)
            if m_g:
                speed_mbps = int(m_g.group(1)) * 1000
            elif link_up:
                m_bw = re.search(r"BW\s+(\d+)\s*kb/sec", block, re.IGNORECASE)
                if m_bw:
                    speed_mbps = int(m_bw.group(1)) // 1000

        duplex = "auto"
        if re.search(r"full[- ]?duplex", block, re.IGNORECASE):
            duplex = "full"
        elif re.search(r"half[- ]?duplex", block, re.IGNORECASE):
            duplex = "half"

        media = "SFP+" if is_uplink else "RJ45"
        m_media = re.search(r"media\s+type\s+is\s+(\S+)", block, re.IGNORECASE)
        if m_media:
            media = m_media.group(1).strip()
        elif re.search(r"1000BASE-X|10GBASE|SFP", block, re.IGNORECASE):
            media = "SFP+" if "10G" in block.upper() else "SFP"

        # Input / Output rates (bits/sec, packets/sec)
        rx_bps = tx_bps = rx_pps = tx_pps = 0.0
        m_in = re.search(
            r"input\s+rate\s+([\d.]+)\s*(bits|bytes)/sec(?:,\s*([\d.]+)\s*packets/sec)?",
            block,
            re.IGNORECASE,
        )
        if m_in:
            val = float(m_in.group(1))
            rx_bps = val * 8.0 if m_in.group(2).lower() == "bytes" else val
            if m_in.group(3):
                rx_pps = float(m_in.group(3))

        m_out = re.search(
            r"output\s+rate\s+([\d.]+)\s*(bits|bytes)/sec(?:,\s*([\d.]+)\s*packets/sec)?",
            block,
            re.IGNORECASE,
        )
        if m_out:
            val = float(m_out.group(1))
            tx_bps = val * 8.0 if m_out.group(2).lower() == "bytes" else val
            if m_out.group(3):
                tx_pps = float(m_out.group(3))

        # Counters: bytes, packets, errors, discards
        rx_bytes = tx_bytes = rx_packets = tx_packets = 0
        rx_errors = tx_errors = rx_discards = tx_discards = 0

        m_rx_oct = re.search(r"(\d+)\s+packets\s+input,\s+(\d+)\s+bytes", block, re.IGNORECASE)
        if m_rx_oct:
            rx_packets = int(m_rx_oct.group(1))
            rx_bytes = int(m_rx_oct.group(2))
        m_tx_oct = re.search(r"(\d+)\s+packets\s+output,\s+(\d+)\s+bytes", block, re.IGNORECASE)
        if m_tx_oct:
            tx_packets = int(m_tx_oct.group(1))
            tx_bytes = int(m_tx_oct.group(2))

        # FSOS S3900 style RX/TX lines:
        # "RX Unicast: 512034, Multicast: 12400, Broadcast: 3120, Discards: 0, Errors: 0"
        m_rx_line = re.search(
            r"RX\s+Unicast:\s*(\d+),\s*Multicast:\s*(\d+),\s*Broadcast:\s*(\d+),\s*Discards:\s*(\d+),\s*Errors:\s*(\d+)",
            block,
            re.IGNORECASE,
        )
        if m_rx_line:
            rx_packets = int(m_rx_line.group(1)) + int(m_rx_line.group(2)) + int(m_rx_line.group(3))
            rx_discards = int(m_rx_line.group(4))
            rx_errors = int(m_rx_line.group(5))

        m_tx_line = re.search(
            r"TX\s+Unicast:\s*(\d+),\s*Multicast:\s*(\d+),\s*Broadcast:\s*(\d+),\s*Discards:\s*(\d+),\s*Errors:\s*(\d+)",
            block,
            re.IGNORECASE,
        )
        if m_tx_line:
            tx_packets = int(m_tx_line.group(1)) + int(m_tx_line.group(2)) + int(m_tx_line.group(3))
            tx_discards = int(m_tx_line.group(4))
            tx_errors = int(m_tx_line.group(5))

        # Fallback bps calculation from byte deltas if switch didn't output rates
        if rx_bps == 0.0 and tx_bps == 0.0 and elapsed_sec > 0 and slug in prev_ports:
            prev = prev_ports[slug]
            if rx_bytes >= prev.rx_bytes and prev.rx_bytes > 0:
                rx_bps = ((rx_bytes - prev.rx_bytes) * 8.0) / elapsed_sec
            if tx_bytes >= prev.tx_bytes and prev.tx_bytes > 0:
                tx_bps = ((tx_bytes - prev.tx_bytes) * 8.0) / elapsed_sec

        ports[slug] = PortInfo(
            name=name,
            short_name=make_short_port_name(name),
            slug=slug,
            port_number=idx + 1,
            is_uplink=is_uplink,
            description=desc,
            admin_up=admin_up,
            link_up=link_up,
            speed_mbps=speed_mbps,
            duplex=duplex,
            media_type=media,
            rx_bps=rx_bps,
            tx_bps=tx_bps,
            rx_pps=rx_pps,
            tx_pps=tx_pps,
            rx_bytes=rx_bytes,
            tx_bytes=tx_bytes,
            rx_packets=rx_packets,
            tx_packets=tx_packets,
            rx_errors=rx_errors,
            tx_errors=tx_errors,
            rx_discards=rx_discards,
            tx_discards=tx_discards,
        )

    # 2. Enrich or fallback from `show interface brief` / `show interfaces status` (VLANs, descriptions, or missing ports)
    if brief_output:
        for line in brief_output.splitlines():
            m_b = re.match(
                r"^\s*(?P<name>(?:Eth|Gi|G|Te|TG|Fa|Ethernet|GigabitEthernet|TenGigabitEthernet)\s*\d+(?:/\d+)*)\s+"
                r"(?P<rest>.+)$",
                line,
                re.IGNORECASE,
            )
            if not m_b:
                continue
            raw_name = re.sub(r"\s+", " ", m_b.group("name").strip())
            slug = normalize_port_slug(raw_name)
            rest = m_b.group("rest")
            if slug in ports:
                # Extract VLAN if present (e.g., "access 10" or "trunk" or standalone integer)
                m_vlan = re.search(r"\b(trunk|routed|\d{1,4})\b", rest, re.IGNORECASE)
                if m_vlan and ports[slug].vlan == "1":
                    ports[slug].vlan = m_vlan.group(1)
            else:
                admin_up = "admin" not in rest.lower() and "disabled" not in rest.lower()
                link_up = bool(re.search(r"\b(up|connected)\b", rest, re.IGNORECASE)) and admin_up
                is_uplink = bool(re.search(r"(?i)(ten|tg|sfp|25g|40g)", raw_name))
                ports[slug] = PortInfo(
                    name=raw_name,
                    short_name=make_short_port_name(raw_name),
                    slug=slug,
                    port_number=len(ports) + 1,
                    is_uplink=is_uplink,
                    admin_up=admin_up,
                    link_up=link_up,
                )

    # Assign deterministic port_number ordering
    ordered_slugs = sorted(ports.keys(), key=lambda s: _extract_port_sort_key(ports[s].name))
    ordered_ports: dict[str, PortInfo] = {}
    for num, slug in enumerate(ordered_slugs, start=1):
        ports[slug].port_number = num
        ordered_ports[slug] = ports[slug]

    return ordered_ports


def parse_poe_system(output: str) -> PoeSummary:
    """Parse FSOS `show poe system` / `show power inline` summary output."""
    summary = PoeSummary(supported=False)
    if not output:
        return summary

    # If the switch rejected the command (e.g., non-PoE S3900-24T4S)
    if re.search(r"(?:unknown\s+command|invalid\s+input|unrecognized|not\s+support)", output, re.I):
        return summary

    m_budget = re.search(
        r"(?:Max(?:imum)?\s+Power|Total\s+(?:Available\s+)?Power|Power\s+Budget|System\s+Power)\s*[:=]\s*([\d.]+)\s*W?",
        output,
        re.IGNORECASE,
    )
    m_used = re.search(
        r"(?:Power\s+Consum(?:ed|ption)|Used\s+Power|Current\s+Power|Allocated\s+Power)\s*[:=]\s*([\d.]+)\s*W?",
        output,
        re.IGNORECASE,
    )
    m_rem = re.search(
        r"(?:Remaining\s+Power|Available\s+Power|Free\s+Power)\s*[:=]\s*([\d.]+)\s*W?",
        output,
        re.IGNORECASE,
    )

    if m_budget or m_used:
        summary.supported = True
        summary.budget_w = float(m_budget.group(1)) if m_budget else 0.0
        summary.total_power_w = float(m_used.group(1)) if m_used else 0.0
        if m_rem:
            summary.remaining_w = float(m_rem.group(1))
        elif summary.budget_w > 0:
            summary.remaining_w = max(0.0, summary.budget_w - summary.total_power_w)
        if summary.budget_w > 0:
            summary.utilization_percent = round((summary.total_power_w / summary.budget_w) * 100.0, 2)

    return summary


def parse_poe_interfaces(output: str, ports: dict[str, PortInfo]) -> int:
    """Parse FSOS `show poe interface` / `show power inline` per-port output.

    Returns the number of active PoE delivering ports.
    """
    if not output or re.search(r"(?:unknown\s+command|invalid\s+input|unrecognized)", output, re.I):
        return 0

    active = 0
    for line in output.splitlines():
        m = re.match(
            r"^\s*(?P<name>(?:Eth|Gi|G|Fa|Ethernet|GigabitEthernet|FastEthernet)\s*\d+(?:/\d+)*)\s+"
            r"(?P<admin>enable[d]?|disable[d]?|auto|off|never|on)\s+"
            r"(?P<oper>\S+)\s+"
            r"(?P<power>[\d.]+)\s*(?:W|mW)?",
            line,
            re.IGNORECASE,
        )
        if not m:
            continue

        slug = normalize_port_slug(m.group("name"))
        if slug not in ports:
            continue

        port = ports[slug]
        port.poe_capable = True
        admin_val = m.group("admin").lower()
        oper_val = m.group("oper").lower()
        pwr = float(m.group("power"))
        if "mw" in line.lower() and pwr > 100:
            pwr = pwr / 1000.0

        port.poe_enabled = admin_val in ("enable", "enabled", "auto", "on")
        port.poe_delivering = oper_val in ("on", "delivering", "powering", "up", "active") or pwr > 0.1
        port.poe_power_w = round(pwr, 2)
        if port.poe_delivering:
            active += 1

        m_cls = re.search(r"\bclass\s*([0-8])\b", line, re.IGNORECASE)
        if m_cls:
            port.poe_class = f"Class {m_cls.group(1)}"

    return active


def parse_vlans(output: str) -> list[str]:
    """Parse FSOS `show vlan` output into concise VLAN labels."""
    vlans: list[str] = []
    if not output:
        return vlans
    for line in output.splitlines():
        m = re.match(r"^\s*(\d{1,4})\s+([A-Za-z0-9_\-\.]+)\s+(?:active|static|dynamic)", line, re.I)
        if m:
            vlans.append(f"{m.group(1)} ({m.group(2)})")
    return vlans


# ---------------------------------------------------------------------------
# Base Client Interface
# ---------------------------------------------------------------------------


class BaseFSSwitchClient:
    """Abstract interface for FS.com switch clients."""

    async def async_test_connection(self) -> SwitchState:
        """Test connectivity and return an initial SwitchState."""
        raise NotImplementedError

    async def async_get_state(self) -> SwitchState:
        """Poll switch state."""
        raise NotImplementedError

    async def async_set_port(self, port_name: str, enabled: bool) -> bool:
        """Administratively enable or disable a port."""
        raise NotImplementedError

    async def async_set_poe(self, port_name: str, enabled: bool) -> bool:
        """Enable or disable PoE on a port."""
        raise NotImplementedError

    async def async_save_config(self) -> str:
        """Persist running configuration to startup-config."""
        raise NotImplementedError

    async def async_reboot(self) -> bool:
        """Reboot the switch."""
        raise NotImplementedError

    async def async_run_command(self, command: str) -> str:
        """Run a raw CLI command."""
        raise NotImplementedError

    async def async_close(self) -> None:
        """Close any open connections."""


# ---------------------------------------------------------------------------
# Live Async SSH Client for FS.com S3900 / FSOS Switches
# ---------------------------------------------------------------------------


class FSSwitchSSHClient(BaseFSSwitchClient):
    """Async SSH CLI client tailored for FS.com S3900 / FSOS switches."""

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        port: int = DEFAULT_PORT,
        enable_password: str = "",
        timeout: int = DEFAULT_TIMEOUT,
        auto_save: bool = False,
        poe_syntax: str = POE_SYNTAX_AUTO,
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.enable_password = enable_password
        self.timeout = timeout
        self.auto_save = auto_save
        self.poe_syntax = poe_syntax

        self._conn: asyncssh.SSHClientConnection | None = None
        self._proc: asyncssh.SSHClientProcess | None = None
        self._lock = asyncio.Lock()
        self._prev_ports: dict[str, PortInfo] = {}
        self._last_poll_ts: float = 0.0
        self._detected_poe_syntax: str | None = None

    async def _ensure_connected(self) -> None:
        """Open SSH connection + interactive shell if not already active."""
        if self._conn is not None and self._proc is not None and not self._conn.is_closed():
            return

        await self._disconnect_unlocked()

        # FS.com S3900 switches often require legacy kex/cipher/host-key algorithms
        connect_kwargs: dict[str, Any] = {
            "host": self.host,
            "port": self.port,
            "username": self.username,
            "password": self.password,
            "known_hosts": None,
            "connect_timeout": self.timeout,
            "login_timeout": self.timeout,
        }
        try:
            self._conn = await asyncssh.connect(**connect_kwargs)
        except (asyncssh.DisconnectError, asyncssh.KeyExchangeFailed, asyncssh.Error):
            # Retry with broader legacy algorithms for older FSOS S3900 firmware
            connect_kwargs.update(
                {
                    "kex_algs": [
                        "curve25519-sha256",
                        "ecdh-sha2-nistp256",
                        "diffie-hellman-group-exchange-sha256",
                        "diffie-hellman-group14-sha256",
                        "diffie-hellman-group14-sha1",
                        "diffie-hellman-group1-sha1",
                    ],
                    "encryption_algs": [
                        "aes128-ctr",
                        "aes256-ctr",
                        "aes128-gcm@openssh.com",
                        "aes256-gcm@openssh.com",
                        "aes128-cbc",
                        "aes256-cbc",
                        "3des-cbc",
                    ],
                    "server_host_key_algs": [
                        "ssh-ed25519",
                        "rsa-sha2-512",
                        "rsa-sha2-256",
                        "ssh-rsa",
                        "ecdsa-sha2-nistp256",
                    ],
                }
            )
            self._conn = await asyncssh.connect(**connect_kwargs)

        self._proc = await self._conn.create_process(term_type="vt100", term_size=(200, 60))

        # Read initial banner and prompt
        banner = await self._read_until_prompt(timeout=self.timeout)
        if banner.rstrip().endswith(">"):
            # Elevate to privileged EXEC mode
            self._proc.stdin.write("enable\n")
            out = await self._read_until_prompt_or_password(timeout=self.timeout)
            if re.search(r"password\s*:", out, re.IGNORECASE):
                self._proc.stdin.write(f"{self.enable_password or self.password}\n")
                await self._read_until_prompt(timeout=self.timeout)

        # Disable paging
        await self._send_command_unlocked("terminal length 0")
        await self._send_command_unlocked("terminal width 0")

    async def _read_until_prompt(self, timeout: float = 15.0) -> str:
        """Read from interactive shell until a CLI prompt (# or >) is detected."""
        assert self._proc is not None
        buf = ""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            remaining = max(0.1, deadline - time.monotonic())
            try:
                chunk = await asyncio.wait_for(self._proc.stdout.read(4096), timeout=remaining)
            except asyncio.TimeoutError:
                break
            if not chunk:
                break
            buf += chunk
            cleaned = _clean_output(buf)
            if _MORE_RE.search(cleaned[-40:]):
                self._proc.stdin.write(" ")
                continue
            last_line = cleaned.rstrip("\n").split("\n")[-1]
            if _PROMPT_RE.match(last_line):
                break
        return _clean_output(buf)

    async def _read_until_prompt_or_password(self, timeout: float = 10.0) -> str:
        """Read until prompt or password/confirmation challenge."""
        assert self._proc is not None
        buf = ""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            remaining = max(0.1, deadline - time.monotonic())
            try:
                chunk = await asyncio.wait_for(self._proc.stdout.read(4096), timeout=remaining)
            except asyncio.TimeoutError:
                break
            if not chunk:
                break
            buf += chunk
            cleaned = _clean_output(buf)
            tail = cleaned.rstrip("\n").split("\n")[-1]
            if _PROMPT_RE.match(tail) or re.search(
                r"(password\s*:|\[y/n\]|\[yes/no\]|\[confirm\]|continue\?)", tail, re.IGNORECASE
            ):
                break
        return _clean_output(buf)

    async def _send_command_unlocked(self, command: str, timeout: float | None = None) -> str:
        """Send a command and return stripped output without echoed command or trailing prompt."""
        assert self._proc is not None
        self._proc.stdin.write(f"{command}\n")
        raw = await self._read_until_prompt(timeout=timeout or self.timeout)
        lines = raw.splitlines()
        # Strip echoed command on first line and trailing prompt on last line
        if lines and command.strip() in lines[0]:
            lines = lines[1:]
        if lines and _PROMPT_RE.match(lines[-1]):
            lines = lines[:-1]
        return "\n".join(lines).strip()

    async def _disconnect_unlocked(self) -> None:
        if self._proc is not None:
            try:
                self._proc.close()
            except Exception:  # noqa: BLE001
                pass
            self._proc = None
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:  # noqa: BLE001
                pass
            self._conn = None

    async def async_close(self) -> None:
        async with self._lock:
            await self._disconnect_unlocked()

    async def async_test_connection(self) -> SwitchState:
        return await self.async_get_state()

    async def async_get_state(self) -> SwitchState:
        async with self._lock:
            try:
                await self._ensure_connected()
                now_ts = time.monotonic()
                elapsed = now_ts - self._last_poll_ts if self._last_poll_ts > 0 else 0.0

                ver_out = await self._send_command_unlocked("show version")
                cpu_out = await self._send_command_unlocked("show cpu")
                if not cpu_out or "unknown" in cpu_out.lower() or "invalid" in cpu_out.lower():
                    cpu_out = await self._send_command_unlocked("show cpu utilization")
                mem_out = await self._send_command_unlocked("show memory")
                dir_out = await self._send_command_unlocked("dir")
                env_out = await self._send_command_unlocked("show environment")
                iface_out = await self._send_command_unlocked("show interface", timeout=max(self.timeout, 25))
                brief_out = await self._send_command_unlocked("show interface brief")
                poe_sys_out = await self._send_command_unlocked("show poe system")
                poe_if_out = await self._send_command_unlocked("show poe interface")
                if "unknown" in poe_sys_out.lower() or "invalid" in poe_sys_out.lower():
                    # Try Cisco-style PoE command as fallback
                    alt_poe = await self._send_command_unlocked("show power inline")
                    if alt_poe and "unknown" not in alt_poe.lower() and "invalid" not in alt_poe.lower():
                        poe_sys_out = alt_poe
                        poe_if_out = alt_poe
                vlan_out = await self._send_command_unlocked("show vlan")
                stp_out = await self._send_command_unlocked("show spanning-tree summary")
                snmp_out = await self._send_command_unlocked("show snmp")

                ver = parse_version(ver_out)
                c5, c1m, c5m = parse_cpu(cpu_out)
                mem = parse_memory(mem_out, ver["memory_total_kb"])
                disk = parse_disk(dir_out, ver["flash_total_kb"])
                env = parse_environment(env_out)
                ports = parse_interfaces(iface_out, brief_out, self._prev_ports, elapsed)
                poe_summary = parse_poe_system(poe_sys_out)
                poe_active = parse_poe_interfaces(poe_if_out, ports)
                if poe_active > 0 or any(p.poe_capable for p in ports.values()):
                    poe_summary.supported = True
                    poe_summary.active_ports = poe_active
                    if poe_summary.total_power_w == 0.0:
                        poe_summary.total_power_w = round(sum(p.poe_power_w for p in ports.values()), 2)

                vlans = parse_vlans(vlan_out)
                stp_enabled = not bool(re.search(r"(?:disabled|not\s+enabled|no\s+spanning)", stp_out, re.I))
                stp_mode = "RSTP"
                m_stp = re.search(r"\b(MSTP|RSTP|PVST|STP)\b", stp_out, re.I)
                if m_stp:
                    stp_mode = m_stp.group(1).upper()
                snmp_enabled = bool(snmp_out) and not bool(
                    re.search(r"(?:disabled|not\s+enabled|unknown|invalid)", snmp_out, re.I)
                )

                self._prev_ports = ports
                self._last_poll_ts = now_ts

                system = SystemStats(
                    cpu_5s=c5,
                    cpu_1m=c1m,
                    cpu_5m=c5m,
                    memory_percent=mem["memory_percent"],
                    memory_used_mb=mem["memory_used_mb"],
                    memory_total_mb=mem["memory_total_mb"],
                    memory_free_mb=mem["memory_free_mb"],
                    disk_percent=disk["disk_percent"],
                    disk_used_mb=disk["disk_used_mb"],
                    disk_total_mb=disk["disk_total_mb"],
                    disk_free_mb=disk["disk_free_mb"],
                    temperature_c=env["temperature_c"],
                    fan_status=env["fan_status"],
                    psu_status=env["psu_status"],
                    system_power_w=env["system_power_w"],
                    uptime_str=ver["uptime_str"],
                    uptime_seconds=ver["uptime_seconds"],
                )
                settings = SwitchSettings(
                    hostname=ver["hostname"] or self.host,
                    model=ver["model"],
                    firmware_version=ver["firmware_version"],
                    serial_number=ver["serial_number"],
                    base_mac=ver["base_mac"],
                    management_ip=self.host,
                    vlans=vlans,
                    stp_enabled=stp_enabled,
                    stp_mode=stp_mode,
                    ssh_enabled=True,
                    snmp_enabled=snmp_enabled,
                    poe_supported=poe_summary.supported,
                )

                return SwitchState(
                    online=True,
                    system=system,
                    poe=poe_summary,
                    settings=settings,
                    ports=ports,
                    last_updated=datetime.now(timezone.utc),
                )
            except Exception:
                await self._disconnect_unlocked()
                raise

    async def async_set_port(self, port_name: str, enabled: bool) -> bool:
        async with self._lock:
            await self._ensure_connected()
            await self._send_command_unlocked("configure terminal")
            await self._send_command_unlocked(f"interface {port_name}")
            cmd = "no shutdown" if enabled else "shutdown"
            out = await self._send_command_unlocked(cmd)
            await self._send_command_unlocked("end")
            if self.auto_save:
                await self._send_command_unlocked("write")
            if re.search(r"(?:invalid|unknown|error)", out, re.I):
                _LOGGER.warning("Port toggle warning on %s (%s): %s", port_name, cmd, out)
                return False
            return True

    async def async_set_poe(self, port_name: str, enabled: bool) -> bool:
        async with self._lock:
            await self._ensure_connected()
            await self._send_command_unlocked("configure terminal")
            await self._send_command_unlocked(f"interface {port_name}")

            syntax = self._detected_poe_syntax or self.poe_syntax
            if syntax == POE_SYNTAX_CISCO:
                cmd = "power inline auto" if enabled else "power inline never"
                out = await self._send_command_unlocked(cmd)
            else:
                cmd = "poe enable" if enabled else "no poe enable"
                out = await self._send_command_unlocked(cmd)
                if syntax == POE_SYNTAX_AUTO and re.search(r"(?:invalid|unknown|unrecognized)", out, re.I):
                    # Fallback to Cisco-style PoE command
                    alt_cmd = "power inline auto" if enabled else "power inline never"
                    out = await self._send_command_unlocked(alt_cmd)
                    if not re.search(r"(?:invalid|unknown|unrecognized)", out, re.I):
                        self._detected_poe_syntax = POE_SYNTAX_CISCO
                elif not re.search(r"(?:invalid|unknown|unrecognized)", out, re.I):
                    self._detected_poe_syntax = POE_SYNTAX_FSOS

            await self._send_command_unlocked("end")
            if self.auto_save:
                await self._send_command_unlocked("write")
            if re.search(r"(?:invalid|unknown|unrecognized|not\s+support)", out, re.I):
                _LOGGER.warning("PoE toggle failed on %s: %s", port_name, out)
                return False
            return True

    async def async_save_config(self) -> str:
        async with self._lock:
            await self._ensure_connected()
            out = await self._send_command_unlocked("write")
            if re.search(r"(?:invalid|unknown)", out, re.I):
                out = await self._send_command_unlocked("write memory")
            return out

    async def async_reboot(self) -> bool:
        async with self._lock:
            await self._ensure_connected()
            assert self._proc is not None
            self._proc.stdin.write("reboot\n")
            out = await self._read_until_prompt_or_password(timeout=8.0)
            if re.search(r"(?:invalid|unknown)", out, re.I):
                self._proc.stdin.write("reload\n")
                out = await self._read_until_prompt_or_password(timeout=8.0)
            if re.search(r"(\[y/n\]|\[yes/no\]|\[confirm\]|continue\?|proceed)", out, re.I):
                self._proc.stdin.write("y\n")
                await asyncio.sleep(0.5)
            await self._disconnect_unlocked()
            return True

    async def async_run_command(self, command: str) -> str:
        async with self._lock:
            await self._ensure_connected()
            return await self._send_command_unlocked(command)


# ---------------------------------------------------------------------------
# Built-in Demo / Simulator Client (for testing without live hardware)
# ---------------------------------------------------------------------------


class DemoFSSwitchClient(BaseFSSwitchClient):
    """Realistic FS.com S3900 switch simulator for testing and UI validation."""

    def __init__(
        self,
        host: str = "192.168.1.10",
        model: str = DEFAULT_DEMO_MODEL,
        name: str = "FS S3900 Demo",
    ) -> None:
        self.host = host
        self.model = model
        self.name = name
        self._boot_ts = time.monotonic() - 1_684_727  # ~19d 11h uptime
        self._ports: dict[str, PortInfo] = {}
        self._poe_supported = True  # Enabled in demo so PoE toggles can be tested
        self._poe_budget_w = 370.0
        self._init_ports()

    def _init_ports(self) -> None:
        """Create a realistic 24x 1G + 4x 10G SFP+ S3900-24T4S port layout."""
        copper_count = 48 if "48" in self.model else 24
        sfp_count = 6 if "6S" in self.model else 4

        sample_descriptions = {
            1: "Uplink-Router",
            2: "AP-LivingRoom",
            3: "AP-Office",
            4: "Camera-FrontDoor",
            5: "Camera-Driveway",
            6: "NAS-Synology",
            7: "Proxmox-Node1",
            8: "HomeAssistant-Server",
            9: "AppleTV-Media",
            10: "Desktop-Workstation",
        }
        poe_devices = {2: 8.4, 3: 9.2, 4: 5.1, 5: 6.3}

        idx = 1
        for i in range(1, copper_count + 1):
            name = f"Ethernet 1/{i}"
            slug = normalize_port_slug(name)
            link_up = i in sample_descriptions or (i % 5 == 0 and i <= 15)
            poe_w = poe_devices.get(i, 0.0)
            self._ports[slug] = PortInfo(
                name=name,
                short_name=f"Eth1/{i}",
                slug=slug,
                port_number=idx,
                is_uplink=False,
                description=sample_descriptions.get(i, ""),
                admin_up=True,
                link_up=link_up,
                speed_mbps=1000 if link_up else 0,
                duplex="full" if link_up else "auto",
                vlan="20" if i in (4, 5) else ("10" if i in (2, 3) else "1"),
                media_type="RJ45",
                poe_capable=self._poe_supported,
                poe_enabled=True,
                poe_delivering=poe_w > 0,
                poe_power_w=poe_w,
                poe_class="Class 3" if poe_w > 0 else "Class 0",
            )
            idx += 1

        for j in range(1, sfp_count + 1):
            name = f"TenGigabitEthernet 1/{j}"
            slug = normalize_port_slug(name)
            link_up = j <= 2
            self._ports[slug] = PortInfo(
                name=name,
                short_name=f"Te1/{j}",
                slug=slug,
                port_number=idx,
                is_uplink=True,
                description="Core-Trunk-10G" if j == 1 else ("NAS-10G" if j == 2 else ""),
                admin_up=True,
                link_up=link_up,
                speed_mbps=10000 if link_up else 0,
                duplex="full" if link_up else "auto",
                vlan="trunk" if j == 1 else "1",
                media_type="SFP+",
                poe_capable=False,
                poe_enabled=False,
                poe_delivering=False,
                poe_power_w=0.0,
                poe_class="N/A",
            )
            idx += 1

    async def async_test_connection(self) -> SwitchState:
        return await self.async_get_state()

    async def async_get_state(self) -> SwitchState:
        # Update dynamic bandwidth & telemetry slightly on each poll
        total_poe = 0.0
        poe_active = 0
        for p in self._ports.values():
            if p.admin_up and p.link_up:
                base_rx = 180_000_000 if p.is_uplink else 12_000_000
                base_tx = 140_000_000 if p.is_uplink else 8_500_000
                p.rx_bps = round(base_rx * random.uniform(0.35, 1.45), 1)
                p.tx_bps = round(base_tx * random.uniform(0.35, 1.45), 1)
                p.rx_pps = round(p.rx_bps / 6400.0, 1)
                p.tx_pps = round(p.tx_bps / 6400.0, 1)
                p.rx_bytes += int(p.rx_bps / 8 * 30)
                p.tx_bytes += int(p.tx_bps / 8 * 30)
            else:
                p.rx_bps = p.tx_bps = p.rx_pps = p.tx_pps = 0.0

            if p.poe_capable and p.poe_enabled and p.admin_up and p.poe_delivering:
                p.poe_power_w = round(max(1.5, p.poe_power_w + random.uniform(-0.3, 0.3)), 2)
                total_poe += p.poe_power_w
                poe_active += 1
            else:
                if not (p.poe_enabled and p.admin_up):
                    p.poe_power_w = 0.0
                    p.poe_delivering = False

        uptime_sec = int(time.monotonic() - self._boot_ts)
        d, rem = divmod(uptime_sec, 86400)
        h, rem = divmod(rem, 3600)
        mi, s = divmod(rem, 60)

        cpu_5s = round(random.uniform(3.2, 11.8), 2)
        mem_used = round(random.uniform(195.0, 228.0), 2)
        mem_total = 512.0
        disk_used = 7.42
        disk_total = 16.0

        system = SystemStats(
            cpu_5s=cpu_5s,
            cpu_1m=round(cpu_5s * 0.92, 2),
            cpu_5m=round(cpu_5s * 0.88, 2),
            memory_percent=round((mem_used / mem_total) * 100.0, 2),
            memory_used_mb=mem_used,
            memory_total_mb=mem_total,
            memory_free_mb=round(mem_total - mem_used, 2),
            disk_percent=round((disk_used / disk_total) * 100.0, 2),
            disk_used_mb=disk_used,
            disk_total_mb=disk_total,
            disk_free_mb=round(disk_total - disk_used, 2),
            temperature_c=round(random.uniform(38.0, 43.5), 1),
            fan_status="OK",
            psu_status="OK",
            system_power_w=round(24.5 + total_poe, 2),
            uptime_str=f"{d}d {h}h {mi}m {s}s",
            uptime_seconds=uptime_sec,
        )
        poe = PoeSummary(
            supported=self._poe_supported,
            total_power_w=round(total_poe, 2),
            budget_w=self._poe_budget_w,
            remaining_w=round(self._poe_budget_w - total_poe, 2),
            utilization_percent=round((total_poe / self._poe_budget_w) * 100.0, 2),
            active_ports=poe_active,
        )
        settings = SwitchSettings(
            hostname=self.name.lower().replace(" ", "-"),
            model=self.model,
            firmware_version="2.2.0F Build 107821 (Demo)",
            serial_number=f"FS{abs(hash(self.host)) % 10**8:08d}",
            base_mac="64:9d:99:aa:bb:cc",
            management_ip=self.host,
            vlans=["1 (default)", "10 (WiFi)", "20 (Cameras)", "30 (Servers)"],
            stp_enabled=True,
            stp_mode="RSTP",
            ssh_enabled=True,
            snmp_enabled=True,
            poe_supported=self._poe_supported,
        )
        return SwitchState(
            online=True,
            system=system,
            poe=poe,
            settings=settings,
            ports=dict(self._ports),
            last_updated=datetime.now(timezone.utc),
        )

    async def async_set_port(self, port_name: str, enabled: bool) -> bool:
        slug = normalize_port_slug(port_name)
        if slug not in self._ports:
            return False
        port = self._ports[slug]
        port.admin_up = enabled
        port.link_up = enabled and (bool(port.description) or port.port_number % 5 == 0)
        port.speed_mbps = (10000 if port.is_uplink else 1000) if port.link_up else 0
        return True

    async def async_set_poe(self, port_name: str, enabled: bool) -> bool:
        slug = normalize_port_slug(port_name)
        if slug not in self._ports:
            return False
        port = self._ports[slug]
        if not port.poe_capable:
            return False
        port.poe_enabled = enabled
        if enabled and port.admin_up and port.description:
            port.poe_delivering = True
            port.poe_power_w = port.poe_power_w or 6.5
        else:
            port.poe_delivering = False
            port.poe_power_w = 0.0
        return True

    async def async_save_config(self) -> str:
        return "Building configuration...\n[OK] Demo configuration saved."

    async def async_reboot(self) -> bool:
        self._boot_ts = time.monotonic()
        return True

    async def async_run_command(self, command: str) -> str:
        return f"[Demo Mode] Executed: {command}"
