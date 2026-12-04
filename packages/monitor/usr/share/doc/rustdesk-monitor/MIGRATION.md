# Upgrade and migration (0.7.0 preview)
For an already packaged installation use apt install ./rustdesk-monitor_0.7.0_all.deb.
State, aliases, certificate and instance ID stay under /var/lib/rustdesk-monitor.
This is not an automatic migration of arbitrary manually installed software.
The migration helper is specific to the original /opt/rustdesk-monitor prototype.
It requires the original systemd units and a working local HBBS/HBBR.
Extract the helper from the DEB before installing:
  dpkg-deb -x rustdesk-monitor_0.7.0_all.deb /tmp/rdm-extract
  sudo install -m 700 /tmp/rdm-extract/usr/share/doc/rustdesk-monitor/migrate-prototype.sh /root/migrate-prototype.sh
  sudo /root/migrate-prototype.sh migrate /absolute/path/to/package.deb INSTANCE_ID BIND_IPV4 ALLOWED_CIDR MQTT_CLIENT_ID
Use the existing MQTT device identity minus rustdesk_ as INSTANCE_ID.
Preserve existing MQTT client ID as the final argument.
A root-only backup is created before modifying persistent state; old program
files are not removed. Only monitor services are stopped, not HBBS/HBBR.
HTTPS replaces HTTP on port 8080. Verify the initial certificate fingerprint.
Rollback (explicit, not an ordinary downgrade):
  sudo /root/migrate-prototype.sh rollback /root/rustdesk-monitor-migration.XXXXXX
Rollback stops packaged units, removes the monitor package, restores original
state/unit files and starts the original HTTP monitor. New history and TLS
state are archived rather than deleted. Old MQTT topics remain; additional
0.7.0 per-server discovery entries may need manual cleanup in HA on rollback.
Backups contain private credentials, do not distribute them.
Optional package downloads can be stored in a root-owned directory at
/usr/local/share/rustdesk-monitor/downloads, served behind HTTPS admin auth.
