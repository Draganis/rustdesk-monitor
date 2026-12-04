# RustDesk Monitor

**Development preview 0.7.0** · MIT license · Self-hosted · Unofficial, not affiliated with RustDesk.

A standalone read-only observer for RustDesk OSS HBBS/HBBR. Replaces the former HACS integration in this repository; the old code remains in Git history. No remote-control capability, screen recording, keystroke capture or cloud telemetry is implemented.

## Features
- HBBS registration inventory and live reachability via the native OnlineRequest protocol.
- HBBR paired relay sessions, sampled bandwidth and bounded log-derived history.
- Local LAN discovery, editable aliases, up to eight configured server sources.
- Optional restricted SSH collector and Docker host-network support. Docker bridge supports inventory and reachability only.
- HTTPS administration, optional MQTT/Home Assistant discovery, SQLite statistics and CSV export.

## Build and install
Debian 13 with native RustDesk OSS 1.1.16 is the tested baseline. Python 3, systemd and Paho MQTT 2.x are required.
```sh
git clone https://github.com/Draganis/rustdesk-monitor.git
cd rustdesk-monitor
./build.sh
sudo apt install ./dist/rustdesk-monitor_0.7.0_all.deb
```
Read the package installation scripts in `packages/monitor/DEBIAN` before installing. The installer creates a dedicated unprivileged user, initial admin password and self-signed TLS certificate, and enables monitor, MQTT, discovery and history units. MQTT starts disabled. No firewall rules or RustDesk services are changed. Open HTTPS on port 8080; verify the certificate fingerprint via a trusted shell before entering credentials. Initial login is admin; initial password is in the root-only file /root/rustdesk-monitor-initial-password. Change it in the UI and remove that file.

Config: /etc/rustdesk-monitor/config.json. Runtime state: /var/lib/rustdesk-monitor. Defaults bind a suitable private IPv4 interface or loopback. Grant read-only access to the RustDesk database and HBBR logs as needed; never grant access to the RustDesk private key.

## Documentation
- [Security and privacy](SECURITY.md)
- [Data flow and protocol notes](ARCHITECTURE.md)
- [SSH setup](packages/monitor/usr/share/doc/rustdesk-monitor/REMOTE.md)
- [Docker setup](packages/monitor/usr/share/doc/rustdesk-monitor/DOCKER.md)
- [HTTPS](packages/monitor/usr/share/doc/rustdesk-monitor/HTTPS.md)
- [Statistics](packages/monitor/usr/share/doc/rustdesk-monitor/STATISTICS.md)
- [Migration and rollback](packages/monitor/usr/share/doc/rustdesk-monitor/MIGRATION.md)
- [Test status](TESTING.md)

## Status
Source snapshot from development packages: monitor 0.7.0, collector and Docker log exporter 0.4.0. Not a stable or independently audited release. No automatic updates or installation from the Internet. The DEB build script packages the visible source tree directly; bit-for-bit reproducibility across environments has not yet been established.

MIT license applies to the new standalone code. RustDesk and third-party dependencies have their own licenses.
