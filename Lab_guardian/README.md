# Lab Guardian — Student Agent

A lightweight Python agent that runs on student lab machines and reports
**processes, connected devices, and network information** to the
[Lab Insight](../backend/README.md) backend in real time over WebSocket.

---

## Requirements

- Python ≥ 3.9
- Linux recommended (pyudev for USB event detection); works on macOS/Windows with polling fallback

## Quick Start

```bash
# 1. Install
cd lab_guardian
pip install -e .

# 2. Join a live session (interactive prompts for roll number / session ID)
lab_guardian join

# Or pass everything on the command line:
lab_guardian join \
  --roll-no CS2021001 \
  --session-id <UUID> \
  --password optional-password \
  --api-url http://10.0.0.5:8000 \
  --ws-url ws://10.0.0.5:8001 \
  -vv
```

## What It Does

1. **HTTP join** → `POST /api/students/join-session` with `rollNo` + `sessionId`  
   Receives a short-lived JWT (1 h) containing `studentId`, `sessionId`, `role: "student"`.

2. **WebSocket connect** → `ws://<host>:8001/ws/agents/sessions/<sessionId>/students/<studentId>?token=<jwt>`  
   Server replies with an `ack` event containing recommended intervals.

3. **Monitors** run concurrently:

| Monitor   | What it reports                                | Snapshot interval | Delta interval |
|-----------|------------------------------------------------|:-----------------:|:--------------:|
| Process   | PIDs, names, CPU %, memory, status             | 30 s              | 3 s            |
| Device    | Mounted partitions / USB devices               | 30 s              | 2 s (poll)     |
| Network   | Interfaces, IPs, gateway, DNS, TCP connections | 30 s              | 5 s            |

4. **Heartbeat** sent every 5 s (configurable). Server marks agent offline after 15 s of silence.

5. **Reconnect** with exponential backoff (1 s → 60 s max) + jitter.

## Event Types Sent

| `type`                | Description                                |
|-----------------------|--------------------------------------------|
| `processes_snapshot`  | Full process list                          |
| `process_new`         | New PID appeared                           |
| `process_update`      | CPU/mem changed beyond threshold           |
| `process_end`         | PID disappeared                            |
| `devices_snapshot`    | Full disk/partition list                   |
| `device_connected`    | New device detected                        |
| `device_disconnected` | Device removed                             |
| `network_snapshot`    | Full network state                         |
| `network_update`      | Connection count changed significantly     |
| `heartbeat`           | Keep-alive (every 5 s)                     |

## Configuration

All knobs can be set via **environment variables** or overridden by the server's `ack` payload:

| Env variable              | Default | Description                     |
|---------------------------|---------|---------------------------------|
| `LAB_GUARDIAN_API_URL`    | `http://localhost:8000` | Backend HTTP base URL |
| `LAB_GUARDIAN_WS_URL`     | `ws://localhost:8001`   | Backend WS base URL   |
| `LG_SNAPSHOT_INTERVAL`    | `30`    | Full snapshot interval (sec)    |
| `LG_DELTA_INTERVAL`       | `3`     | Process delta interval (sec)    |
| `LG_DEVICE_POLL_INTERVAL` | `2`     | Device poll interval (sec)      |
| `LG_NETWORK_POLL_INTERVAL`| `5`     | Network poll interval (sec)     |
| `LG_HEARTBEAT_INTERVAL`   | `5`     | Heartbeat send interval (sec)   |

## systemd Service

```bash
sudo cp systemd/lab_guardian.service /etc/systemd/system/
sudo mkdir -p /etc/lab_guardian
echo "ROLL_NO=CS2021001\nSESSION_ID=<uuid>" | sudo tee /etc/lab_guardian/env
sudo systemctl enable --now lab_guardian
```

## Debian Package

Build with `dpkg-deb`:

```bash
dpkg-deb --build lab_guardian lab-guardian_1.0.0_all.deb
```

Install:

```bash
sudo dpkg -i lab-guardian_1.0.0_all.deb
sudo apt-get install -f   # resolve deps
```

## Package Structure

```
lab_guardian/
├── setup.py
├── requirements.txt
├── lab_guardian/
│   ├── __init__.py         # __version__
│   ├── cli.py              # argparse entry point
│   ├── config.py           # env-based defaults
│   ├── api.py              # HTTP join-session client
│   ├── ws_client.py        # WebSocket + reconnect + heartbeat
│   ├── dispatcher.py       # orchestrates monitors → ws_client
│   └── monitor/
│       ├── __init__.py
│       ├── process_monitor.py
│       ├── device_monitor.py
│       └── network_monitor.py
├── systemd/
│   └── lab_guardian.service
└── debian/
    ├── control
    ├── postinst
    └── prerm
```

## License

MIT
