"""network_monitor.py — Gather network interface & connection info.

Emits:
  • network_snapshot  – full interface list every SNAPSHOT_INTERVAL
  • network_update    – when active-connection count changes significantly
"""

import asyncio
import logging
import platform
import time

import psutil

from .. import config

log = logging.getLogger("lab_guardian.monitor.network")

_prev_info: dict | None = None


# ---------------------------------------------------------------------------
# Collectors
# ---------------------------------------------------------------------------

def _get_interfaces() -> list[dict]:
    """Return list of network interfaces with IP addresses."""
    interfaces: list[dict] = []
    try:
        import netifaces  # noqa: E402

        for iface in netifaces.interfaces():
            addrs = netifaces.ifaddresses(iface)
            ipv4_list = addrs.get(netifaces.AF_INET, [])
            ipv4 = ipv4_list[0]["addr"] if ipv4_list else None
            gateways = netifaces.gateways()
            default_gw = None
            if "default" in gateways and netifaces.AF_INET in gateways["default"]:
                default_gw = gateways["default"][netifaces.AF_INET][0]
            interfaces.append({
                "name": iface,
                "ipv4": ipv4,
                "gateway": default_gw,
            })
    except ImportError:
        # Fallback: psutil only
        for name, addrs in psutil.net_if_addrs().items():
            ipv4 = None
            for a in addrs:
                if a.family.name == "AF_INET":
                    ipv4 = a.address
                    break
            interfaces.append({"name": name, "ipv4": ipv4, "gateway": None})
    return interfaces


def _get_dns_servers() -> list[str]:
    """Parse DNS servers from /etc/resolv.conf (Linux/macOS)."""
    servers: list[str] = []
    if platform.system() in ("Linux", "Darwin"):
        try:
            with open("/etc/resolv.conf") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("nameserver"):
                        parts = line.split()
                        if len(parts) >= 2:
                            servers.append(parts[1])
        except OSError:
            pass
    return servers


def _get_active_connections() -> int:
    """Count established TCP connections."""
    try:
        conns = psutil.net_connections(kind="tcp")
        return sum(1 for c in conns if c.status == "ESTABLISHED")
    except (psutil.AccessDenied, OSError):
        return -1


def _collect() -> dict:
    interfaces = _get_interfaces()
    # Pick the primary interface's IP and gateway
    primary_ip = None
    primary_gw = None
    for iface in interfaces:
        if iface.get("ipv4") and not iface["ipv4"].startswith("127."):
            primary_ip = iface["ipv4"]
            primary_gw = iface.get("gateway")
            break

    return {
        "ip": primary_ip,
        "gateway": primary_gw,
        "dns": _get_dns_servers(),
        "activeConnections": _get_active_connections(),
    }


# ---------------------------------------------------------------------------
# Main coroutine
# ---------------------------------------------------------------------------

async def run(send_fn):
    """Long-running coroutine for network monitoring."""
    global _prev_info

    log.info("Network monitor started")
    last_snapshot_ts = 0.0

    while True:
        now = time.monotonic()
        info = await asyncio.get_event_loop().run_in_executor(None, _collect)

        if now - last_snapshot_ts >= config.SNAPSHOT_INTERVAL or _prev_info is None:
            await send_fn({
                "type": "network_snapshot",
                "data": info,
                "ts": time.time(),
            })
            last_snapshot_ts = now
        else:
            # Emit update only if connection count changed notably
            prev_conn = (_prev_info or {}).get("activeConnections", 0)
            curr_conn = info.get("activeConnections", 0)
            if abs(curr_conn - prev_conn) >= 3:
                await send_fn({
                    "type": "network_update",
                    "data": info,
                    "ts": time.time(),
                })

        _prev_info = info
        await asyncio.sleep(config.NETWORK_POLL_INTERVAL)
