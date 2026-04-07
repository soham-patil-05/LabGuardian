"""network_monitor.py — Gather network interface & connection info.

Emits:
  • network_snapshot   – full interface list every SNAPSHOT_INTERVAL  (DEPRECATED — kept for compat)
  • network_update     – when active-connection count changes notably  (DEPRECATED — kept for compat)
  • domain_activity    – aggregated domain request counts every NETWORK_POLL_INTERVAL
"""

import asyncio
import logging
import platform
import socket
import time
from collections import defaultdict

import psutil

from .. import config

log = logging.getLogger("lab_guardian.monitor.network")

_prev_info: dict | None = None

# ---------------------------------------------------------------------------
# Domain aggregation state
# ---------------------------------------------------------------------------
_domain_counter: dict[str, int] = defaultdict(int)
_last_connections: set[tuple] = set()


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
# Domain extraction helpers
# ---------------------------------------------------------------------------

_SKIP_PRIVATE = {"127.0.0.1", "0.0.0.0", "::1", "::"}
_IP_CACHE: dict[str, str] = {}  # ip → domain cache


def _resolve_ip_to_domain(ip: str) -> str | None:
    """Best-effort reverse DNS lookup with an in-memory cache."""
    if ip in _SKIP_PRIVATE or not ip:
        return None
    if ip in _IP_CACHE:
        return _IP_CACHE[ip]
    try:
        host, _, _ = socket.gethostbyaddr(ip)
        # Extract root domain (last two segments)
        parts = host.split(".")
        if len(parts) >= 2:
            domain = ".".join(parts[-2:])
        else:
            domain = host
        _IP_CACHE[ip] = domain
        return domain
    except (socket.herror, socket.gaierror, OSError):
        _IP_CACHE[ip] = ip  # cache miss — use IP as-is
        return None


def _collect_domains() -> None:
    """Scan current ESTABLISHED TCP connections and aggregate domain counts.

    For each NEW connection seen since the previous poll cycle the remote IP
    is resolved (best-effort) and the domain counter is incremented.
    """
    global _last_connections
    try:
        conns = psutil.net_connections(kind="tcp")
    except (psutil.AccessDenied, OSError):
        return

    current: set[tuple] = set()
    for c in conns:
        if c.status != "ESTABLISHED":
            continue
        raddr = c.raddr
        if not raddr:
            continue
        remote_ip = raddr.ip
        remote_port = raddr.port
        conn_key = (remote_ip, remote_port, c.pid)
        current.add(conn_key)

        # Only count truly new connections (not seen in previous poll)
        if conn_key not in _last_connections:
            domain = _resolve_ip_to_domain(remote_ip)
            if domain:
                _domain_counter[domain] += 1

    _last_connections = current


def _flush_domain_counter() -> list[dict]:
    """Return the accumulated domain counts and reset the counter."""
    global _domain_counter
    if not _domain_counter:
        return []
    result = [
        {"domain": domain, "count": count}
        for domain, count in sorted(_domain_counter.items(), key=lambda x: -x[1])
    ]
    _domain_counter = defaultdict(int)
    return result


# ---------------------------------------------------------------------------
# Risk classification for domains
# ---------------------------------------------------------------------------

_HIGH_RISK_DOMAINS = {
    "chatgpt.com", "openai.com", "chegg.com", "coursehero.com",
    "brainly.com", "quizlet.com", "bartleby.com",
}


def _classify_domain(domain: str) -> str:
    """Return risk level for a domain."""
    if domain.lower() in _HIGH_RISK_DOMAINS:
        return "high"
    return "normal"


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
        loop = asyncio.get_event_loop()

        # Collect legacy network info + domain aggregation in executor
        info = await loop.run_in_executor(None, _collect)
        await loop.run_in_executor(None, _collect_domains)

        # ── Legacy network_snapshot (DEPRECATED — kept for backward compat) ──
        if now - last_snapshot_ts >= config.SNAPSHOT_INTERVAL or _prev_info is None:
            await send_fn({
                "type": "network_snapshot",
                "data": info,
                "ts": time.time(),
                "meta": {
                    "risk_level": "low",
                    "category": "network",
                    "message": "Network snapshot (legacy)",
                },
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
                    "meta": {
                        "risk_level": "low",
                        "category": "network",
                        "message": "Network connections changed",
                    },
                })

        # ── New domain_activity event ──
        domain_data = _flush_domain_counter()
        if domain_data:
            # Enrich with risk classification
            for entry in domain_data:
                entry["risk_level"] = _classify_domain(entry["domain"])

            has_high_risk = any(d["risk_level"] == "high" for d in domain_data)
            await send_fn({
                "type": "domain_activity",
                "data": domain_data,
                "ts": time.time(),
                "meta": {
                    "risk_level": "high" if has_high_risk else "normal",
                    "category": "network",
                    "message": f"{len(domain_data)} domain(s) accessed",
                },
            })

        _prev_info = info
        await asyncio.sleep(config.NETWORK_POLL_INTERVAL)
