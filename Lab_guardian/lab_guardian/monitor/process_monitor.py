"""process_monitor.py — Track running processes via psutil.

Emits three event types:
  • processes_snapshot  – full list every SNAPSHOT_INTERVAL seconds
  • process_new         – when a new PID appears between deltas
  • process_update      – when CPU% or mem changes beyond threshold
  • process_end         – when a previously-seen PID disappears
"""

import asyncio
import logging
import time

import psutil

from .. import config

log = logging.getLogger("lab_guardian.monitor.process")

# Internal state — keyed by PID
_prev_snapshot: dict[int, dict] = {}


def _take_snapshot() -> dict[int, dict]:
    """Return dict of {pid: info} for all running user processes."""
    procs: dict[int, dict] = {}
    for proc in psutil.process_iter(["pid", "name", "username", "cpu_percent", "memory_info", "status", "create_time"]):
        try:
            info = proc.info
            procs[info["pid"]] = {
                "pid": info["pid"],
                "name": info["name"] or "unknown",
                "user": info["username"] or "",
                "cpu": round(info["cpu_percent"] or 0.0, 2),
                "memory": round((info["memory_info"].rss if info["memory_info"] else 0) / (1024 * 1024), 2),
                "status": info["status"] or "unknown",
                "started_at": info["create_time"],
            }
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return procs


def _diff(prev: dict[int, dict], curr: dict[int, dict]) -> list[dict]:
    """Compute delta events between two snapshots."""
    events: list[dict] = []

    new_pids = set(curr) - set(prev)
    gone_pids = set(prev) - set(curr)

    for pid in new_pids:
        events.append({"type": "process_new", "data": curr[pid]})

    for pid in gone_pids:
        events.append({"type": "process_end", "data": {"pid": pid, "name": prev[pid].get("name", "")}})

    for pid in set(curr) & set(prev):
        c, p = curr[pid], prev[pid]
        cpu_delta = abs(c["cpu"] - p["cpu"])
        mem_delta = abs(c["memory"] - p["memory"])
        if cpu_delta >= config.CPU_CHANGE_THRESHOLD or mem_delta >= config.MEM_CHANGE_THRESHOLD:
            events.append({"type": "process_update", "data": c})

    return events


async def run(send_fn):
    """Long-running coroutine that monitors processes.

    *send_fn* is an ``async def send(event: dict)`` callback used to
    dispatch events to the WebSocket layer.
    """
    global _prev_snapshot

    log.info("Process monitor started")
    last_snapshot_ts = 0.0

    while True:
        now = time.monotonic()
        curr = _take_snapshot()

        # Full snapshot on first run or every SNAPSHOT_INTERVAL
        if now - last_snapshot_ts >= config.SNAPSHOT_INTERVAL or not _prev_snapshot:
            await send_fn({
                "type": "process_snapshot",
                "data": list(curr.values()),
                "ts": time.time(),
            })
            last_snapshot_ts = now
        else:
            # Delta events
            deltas = _diff(_prev_snapshot, curr)
            for evt in deltas:
                evt["ts"] = time.time()
                await send_fn(evt)

        _prev_snapshot = curr
        await asyncio.sleep(config.DELTA_INTERVAL)
