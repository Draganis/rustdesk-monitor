"""Portable local-mode configuration. No installation-specific data in package."""
import ipaddress, json, os, re, subprocess
from pathlib import Path
DEFAULTS={"bind_address":"auto","web_port":8080,"allowed_networks":[],"hbbs_host":"auto","hbbs_nat_port":21115,"hbbr_host":"127.0.0.1","hbbr_port":21117,"hbbr_ws_port":21119,"rustdesk_data_dir":"/var/lib/rustdesk-server","hbbr_log":"/var/log/rustdesk-server/hbbr.log","lan_discovery":True,"discovery_address":"auto","instance_id":"auto"}
DEFAULTS["backend"]="native"
CFG=DEFAULTS|json.loads(Path("/etc/rustdesk-monitor/config.json").read_text())
BACKEND=CFG["backend"]
if BACKEND not in ("native","docker-host","docker-bridge"): raise ValueError("invalid backend")

def private(ip):
    a=ipaddress.ip_address(ip)
    return any(a in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
def local_ipv4():
    rows=json.loads(subprocess.check_output(["ip","-j","-4","addr","show","scope","global"],text=True,timeout=4))
    result=[]
    for row in rows:
        if "UP" not in row.get("flags",[]): continue
        for a in row.get("addr_info",[]):
            if a.get("family")=="inet": result.append(ipaddress.ip_interface(a["local"]+"/"+str(a["prefixlen"])))
    try:
        routes=json.loads(subprocess.check_output(["ip","-j","-4","route","show","default"],text=True,timeout=4))
        preferred={r.get("dev") for r in routes}
        candidates=[ipaddress.ip_interface(a["local"]+"/"+str(a["prefixlen"])) for r in rows if r.get("ifname") in preferred and "UP" in r.get("flags",[]) for a in r.get("addr_info",[]) if a.get("family")=="inet"]
        if candidates: result=candidates+[a for a in result if a not in candidates]
    except (OSError,ValueError,subprocess.SubprocessError): pass
    return result
ADDRS=local_ipv4()
PRIMARY=ADDRS[0] if ADDRS else None
LAN=next((x for x in ADDRS if private(x.ip)),None)
WEB_BIND=str(LAN.ip) if LAN and CFG["bind_address"]=="auto" else "127.0.0.1" if CFG["bind_address"]=="auto" else str(ipaddress.IPv4Address(CFG["bind_address"]))
WEB_PORT=int(CFG["web_port"])
HBBS_HOST=str(PRIMARY.ip) if PRIMARY and CFG["hbbs_host"]=="auto" else "127.0.0.1" if CFG["hbbs_host"]=="auto" else CFG["hbbs_host"]
HBBS_PORT=int(CFG["hbbs_nat_port"])
HBBR_HOST=CFG["hbbr_host"]; HBBR_PORT=int(CFG["hbbr_port"]); HBBR_WS_PORT=int(CFG["hbbr_ws_port"])
if CFG["discovery_address"]!="auto":
    LAN=next((x for x in ADDRS if str(x.ip)==CFG["discovery_address"]),None)
DISCOVERY_ENABLED=bool(CFG["lan_discovery"] and LAN and private(LAN.ip))
DISCOVERY_IP=str(LAN.ip) if LAN else "127.0.0.1"
DISCOVERY_NET=LAN.network if LAN else ipaddress.ip_network("127.0.0.0/8")
NETS=[ipaddress.ip_network(x) for x in CFG["allowed_networks"]]
if not NETS:
    NETS=[ipaddress.ip_network("127.0.0.0/8")]
    if LAN and private(LAN.ip): NETS.append(LAN.network)
def allowed(address):
    ip=ipaddress.ip_address(address)
    return any(ip in n for n in NETS)
STATE=Path("/var/lib/rustdesk-monitor")
APP=Path("/usr/lib/rustdesk-monitor")
DATA=Path(CFG["rustdesk_data_dir"])
RELAY_LOG=Path(CFG["hbbr_log"])
INSTANCE=CFG["instance_id"] if CFG["instance_id"]!="auto" else (STATE/"instance-id").read_text().strip()
if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",INSTANCE): raise ValueError("invalid instance_id")
BASE_TOPIC="rustdesk/"+INSTANCE
DEVICE_ID="rustdesk_"+INSTANCE
WEB_URL="https://"+WEB_BIND+":"+str(WEB_PORT)+"/"
