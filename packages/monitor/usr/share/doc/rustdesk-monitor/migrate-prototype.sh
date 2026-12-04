#!/bin/bash
# Migration of the original /opt/rustdesk-monitor prototype, deliberately opt-in.
set -Eeuo pipefail
umask 077
units=(rustdesk-monitor.service rustdesk-mqtt.service rustdesk-discovery.service rustdesk-discovery.timer)
state=/var/lib/rustdesk-monitor
conf=/etc/rustdesk-monitor/config.json
die(){ echo "$*" >&2; exit 1; }
[[ $EUID = 0 ]] || die "Run as root"
rollback(){
  local b="$1"
  [[ -d "$b/units" && -d "$b/state" && -f "$b/migration-marker" ]] || die "Invalid backup directory"
  [[ "$(stat -c %u "$b")" = 0 ]] || die "Backup must be root-owned"
  systemctl stop rustdesk-history.timer rustdesk-history.service rustdesk-discovery.timer rustdesk-discovery.service rustdesk-mqtt.service rustdesk-monitor.service 2>/dev/null || true
  if dpkg-query -W -f='${db:Status-Abbrev}' rustdesk-monitor 2>/dev/null | grep -q '^i'; then
    dpkg --remove rustdesk-monitor
  fi
  local archive
  archive=$(mktemp -d "$b/rollback-current.XXXXXX")
  if [[ -d "$state" ]]; then mv "$state" "$archive/state"; fi
  cp -a "$b/state" "$state"
  if [[ -f "$conf" ]]; then mv "$conf" "$archive/config.json"; fi
  for u in "${units[@]}"; do
    cp -a "$b/units/$u" "/etc/systemd/system/$u"
  done
  systemctl daemon-reload
  systemctl enable rustdesk-monitor.service rustdesk-mqtt.service rustdesk-discovery.timer
  systemctl start rustdesk-monitor.service rustdesk-mqtt.service rustdesk-discovery.timer
  systemctl is-active rustdesk-monitor.service rustdesk-mqtt.service rustdesk-discovery.timer
  python3 - "$b/bind-address" <<'PY'
import sys,time,urllib.request
from pathlib import Path
host=Path(sys.argv[1]).read_text().strip()
for _ in range(10):
    try:
        with urllib.request.urlopen("http://"+host+":8080/health",timeout=8) as r:
            assert r.status==200
        break
    except Exception: time.sleep(2)
else: raise SystemExit("Restored prototype health check failed")
PY
  echo "Prototype restored; HTTP is active again. New state archived in $archive"
}
if [[ ${1:-} = rollback ]]; then
  [[ $# = 2 ]] || die "Usage: $0 rollback BACKUP"
  rollback "$2"; exit
fi
[[ $# = 6 && $1 = migrate ]] || die "Usage: $0 migrate PACKAGE INSTANCE_ID BIND_IPV4 ALLOWED_CIDR MQTT_CLIENT_ID"
pkg=$(realpath "$2"); instance=$3; bind=$4; subnet=$5; mqttid=$6
[[ -f "$pkg" ]] || die "Package not found"
[[ "$(dpkg-deb -f "$pkg" Package)" = rustdesk-monitor && "$(dpkg-deb -f "$pkg" Version)" = 0.7.0 ]] || die "Expected monitor 0.7.0 package"
if dpkg-query -W -f='${db:Status-Abbrev}' rustdesk-monitor 2>/dev/null | grep -q '^i'; then die "Already installed as package"; fi
[[ ! -e "$conf" && ! -e "$state/instance-id" ]] || die "Existing package configuration; manual review required"
for f in clients.json mqtt.json admin-auth.json; do [[ -f "$state/$f" && ! -L "$state/$f" ]] || die "Missing or unexpected state: $f"; done
for u in "${units[@]}"; do
  [[ -f "/etc/systemd/system/$u" && ! -L "/etc/systemd/system/$u" ]] || die "Unexpected unit $u"
  [[ ! -d "/etc/systemd/system/$u.d" ]] || die "Custom drop-in for $u requires manual review"
done
for pair in 'rustdesk-monitor.service:web.py' 'rustdesk-mqtt.service:publisher.py' 'rustdesk-discovery.service:discovery.py'; do
  grep -Fxq "ExecStart=/usr/bin/python3 /opt/rustdesk-monitor/${pair#*:}" "/etc/systemd/system/${pair%:*}" || die "Unexpected prototype service"
done
systemctl is-active --quiet rustdesk-monitor
systemctl is-active --quiet rustdesk-mqtt
systemctl is-active --quiet rustdesk-discovery.timer
python3 - "$instance" "$bind" "$subnet" "$mqttid" <<'PY'
import sys,ipaddress,re,json
i,b,n,m=sys.argv[1:]
assert re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",i)
assert re.fullmatch(r"[a-zA-Z0-9_-]{1,128}",m)
assert ipaddress.IPv4Address(b) in ipaddress.IPv4Network(n)
assert b not in ("0.0.0.0","127.0.0.1")
PY
b=$(mktemp -d /root/rustdesk-monitor-migration.XXXXXX)
mkdir "$b/units"
printf "%s\n" "$bind" > "$b/bind-address"
touch "$b/migration-marker"
for u in "${units[@]}"; do cp -a "/etc/systemd/system/$u" "$b/units/$u"; done
cp -a /etc/rustdesk-monitor "$b/etc-before"
echo "Migration backup: $b"
# If stopping fails before backup, restore old services without changing state.
trap 'rc=$?; if ((rc)); then echo "Backup not completed; restarting prototype" >&2; systemctl start rustdesk-monitor.service rustdesk-mqtt.service rustdesk-discovery.timer || true; fi' EXIT
systemctl stop rustdesk-discovery.timer rustdesk-discovery.service rustdesk-mqtt.service rustdesk-monitor.service
cp -a "$state" "$b/state"
trap 'rc=$?; if ((rc)); then echo "Migration failed; attempting rollback to $b" >&2; "$0" rollback "$b" || echo "Manual rollback needed: $0 rollback $b" >&2; fi' EXIT
for u in "${units[@]}"; do mv "/etc/systemd/system/$u" "$b/units/$u.removed"; done
systemctl daemon-reload
# Install with the package's default conffile, then set the explicit identity before
# services run. Pre-seed instance and config as a dpkg local configuration.
printf '%s\n' "$instance" > "$state/instance-id"
chown rustdesk-monitor:rustdesk-monitor "$state/instance-id"
python3 - "$conf" "$bind" "$subnet" "$mqttid" <<'PY'
import json,sys
from pathlib import Path
p,b,n,m=sys.argv[1:]
Path(p).write_text(json.dumps({"bind_address":b,"web_port":8080,"allowed_networks":[n,"127.0.0.0/8"],"hbbs_host":b,"instance_id":"auto","mqtt_client_id":m},indent=2)+"\n")
PY
chmod 644 "$conf"
DEBIAN_FRONTEND=noninteractive apt-get -y -o Dpkg::Options::=--force-confold install "$pkg"
# Explicitly check loaded paths; no stale systemd overrides.
for u in rustdesk-monitor.service rustdesk-mqtt.service rustdesk-discovery.service; do
  [[ "$(systemctl show -p FragmentPath --value "$u")" = "/usr/lib/systemd/system/$u" || "$(systemctl show -p FragmentPath --value "$u")" = "/lib/systemd/system/$u" ]] || die "Unexpected unit path $u"
done
systemctl is-active rustdesk-monitor.service rustdesk-mqtt.service rustdesk-discovery.timer rustdesk-history.timer
for f in clients.json mqtt.json admin-auth.json; do cmp -s "$state/$f" "$b/state/$f" || die "State changed: $f"; done
# Health check via a verified public leaf, never send credentials.
python3 - "$bind" <<'PY'
import ssl,sys,time,urllib.request,subprocess
cert=subprocess.check_output(["openssl","x509","-in","/var/lib/rustdesk-monitor/tls/server.pem","-outform","PEM"],text=True)
ctx=ssl.create_default_context(cadata=cert)
for _ in range(12):
    try:
        with urllib.request.urlopen("https://"+sys.argv[1]+":8080/health",context=ctx,timeout=10) as r:
            assert r.status==200
        break
    except Exception: time.sleep(2)
else: raise SystemExit("HTTPS health failed")
PY
systemctl start rustdesk-history.service
trap - EXIT
echo "Migration successful. Rollback: $0 rollback $b"
