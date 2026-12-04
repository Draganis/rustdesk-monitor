# Docker backend (0.4.0 preview)

Supported: official separate hbbs/hbbr Linux containers using
network_mode: host, with a persistent data volume mounted at /root.
The monitor or the SSH collector runs on the Docker HOST, not inside
the RustDesk image. No docker group membership or Docker socket is given
to either unprivileged monitoring account.

1. Install rustdesk-monitor_0.4.0_all.deb locally, or install
   rustdesk-monitor-collector_0.4.0_all.deb on the Docker host and use SSH.
2. Edit /etc/rustdesk-monitor/config.json (local) or
   /etc/rustdesk-monitor-collector/config.json (SSH):
   "backend": "docker-host",
   "rustdesk_data_dir": "/absolute/host/path/to/rustdesk/data",
   "hbbr_log": "/var/lib/rustdesk-monitor-docker/hbbr.log"
   Set hbbs_host to a non-loopback local address and adjust ports if needed.
   For a Docker named volume find its mountpoint via docker volume inspect.
   The DB, WAL and SHM must be readable by the monitoring account, not writable.
   Check the private key id_ed25519: official images may create it mode 0644.
   Protect the private key (typically chmod 600, owner matching RustDesk).
   Do not grant the monitoring account Docker access or key access.
3. For relay history and pairing, install the optional root-managed
   rustdesk-monitor-docker-logs_0.4.0_all.deb on the Docker host.
   Set "container" in /etc/rustdesk-monitor-docker/config.json to the
   actual HBBR container name. Default "hbbr".
   Add ONLY the monitoring user to the dedicated log readers group:
     sudo adduser rustdesk-monitor rustdesk-log-readers
   or for a remote collector:
     sudo adduser rustdesk-collector rustdesk-log-readers
   For local monitor restart rustdesk-monitor and rustdesk-mqtt after
   updating config/group membership. New SSH sessions see the new group.
     sudo systemctl enable --now rustdesk-monitor-docker-logs.timer
     sudo systemctl start rustdesk-monitor-docker-logs.service
   This separate root-managed job calls docker logs for the configured
   HBBR container only, every 15 seconds, atomically writes a bounded
   log snapshot, group-readable. It is not enabled at package installation.
   Root must manage its configuration; the monitor cannot invoke Docker.
   The Docker socket remains private. Logs older than 90 seconds
   are rejected; history/active sessions are then unknown, not zero.
   The job needs a docker logs-compatible log driver.
4. For bridge networking choose "backend": "docker-bridge", specify a
   reachable HBBS non-loopback host and published NAT port, and the host
   DB path. Inventory and HBBS online are supported in principle.
   Relay socket inspection and loopback HBBR usage are explicitly unknown,
   as they live in a different network namespace. No false zero counts.
   Bridge mode is not a full relay-monitoring implementation.
   The combined s6 container, Docker Desktop, Podman, and running the
   monitor itself as a Docker container are not covered by this preview.

A root-managed exporter is intentionally separate from the monitor.
Historical log coverage is bounded; P2P sessions are not visible.
