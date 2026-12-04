"""Read-only remote snapshot transport, with pinned SSH host key."""
import json,re,subprocess
from pathlib import Path
from config import STATE
CFG=STATE/"remote.json"
DEFAULT={"enabled":False,"host":"","port":22,"username":"rustdesk-collector"}
def read_cfg():
    return DEFAULT | (json.loads(CFG.read_text()) if CFG.exists() else {})
def validate(d):
    if not isinstance(d.get("enabled"),bool): raise ValueError("enabled")
    host=str(d.get("host","")).strip()
    user=str(d.get("username","")).strip()
    port=int(d.get("port",22))
    if not 1<=port<=65535: raise ValueError("SSH-Port ungültig")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]{0,63}",user): raise ValueError("SSH-Benutzer ungültig")
    if (host or d["enabled"]) and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}",host): raise ValueError("SSH-Hostname ungültig (IPv4 oder DNS)")
    return {"enabled":d["enabled"],"host":host,"port":port,"username":user}
def snapshot(cfg,ids):
    sid=cfg.get("id","legacy")
    cfg=validate(cfg)
    if sid!="legacy" and not re.fullmatch(r"[a-f0-9]{16}",sid): raise ValueError("Server-ID ungültig")
    sshdir=STATE/"ssh" if sid=="legacy" else STATE/("ssh-"+sid)
    identity=sshdir/"id_ed25519"; hosts=sshdir/"known_hosts"
    if not identity.is_file() or not hosts.is_file(): raise RuntimeError("SSH-Schlüssel oder geprüfter known_hosts-Eintrag fehlt")
    args=["/usr/bin/ssh","-F","/dev/null","-T","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes","-o","GlobalKnownHostsFile=/dev/null","-o","UserKnownHostsFile="+str(hosts),"-o","IdentitiesOnly=yes","-o","IdentityAgent=none","-o","ForwardAgent=no","-o","ClearAllForwardings=yes","-o","ConnectTimeout=5","-i",str(identity),"-p",str(cfg["port"]),cfg["username"]+"@"+cfg["host"],"/usr/bin/rustdesk-monitor-snapshot"]
    r=subprocess.run(args,input=json.dumps({"ids":ids[:512]}),capture_output=True,text=True,timeout=18)
    if r.returncode: raise RuntimeError("SSH-Collector: "+(r.stderr.strip().splitlines()[-1][:250] if r.stderr.strip() else "Exit "+str(r.returncode)))
    if len(r.stdout)>2_000_000: raise ValueError("Snapshot zu groß")
    d=json.loads(r.stdout)
    if d.get("schema")!=1 or not isinstance(d.get("clients"),list) or not isinstance(d.get("errors"),dict): raise ValueError("Ungültiges Collector-Protokoll")
    for x in d["clients"]:
        if not isinstance(x,dict) or not isinstance(x.get("id"),str): raise ValueError("Ungültige Client-Daten")
    return d
