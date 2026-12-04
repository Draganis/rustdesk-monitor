"""Validated source registry. Server IDs never depend on hostnames or RustDesk IDs."""
import json,re,secrets,os,tempfile
from config import STATE
import remote
FILE=STATE/"servers.json"
MAX=8
def defaults():
    old=remote.read_cfg()
    if old["enabled"]:
        return [{"id":"legacy","name":"Bisheriger Remote-Server","mode":"ssh",**old}]
    return [{"id":"local","name":"Lokaler RustDesk","mode":"local","enabled":True}]
def all_sources():
    return json.loads(FILE.read_text()) if FILE.exists() else defaults()
def aliases(sid):
    if sid in ("local","legacy"):
        return STATE/"clients.json"
    if not re.fullmatch(r"[a-f0-9]{16}",sid): raise ValueError("Server-ID ungültig")
    return STATE/("clients-"+sid+".json")
def read_aliases(sid):
    p=aliases(sid)
    return json.loads(p.read_text()) if p.exists() else {}
def validate(d,old=None):
    if not isinstance(d.get("enabled"),bool): raise ValueError("Aktivierung ungültig")
    name=d.get("name")
    if not isinstance(name,str) or not 1<=len(name.strip())<=80 or any(not x.isprintable() for x in name): raise ValueError("Servername ungültig")
    mode=d.get("mode")
    if mode not in ("local","ssh"): raise ValueError("Modus ungültig")
    if old and mode!=old["mode"]: raise ValueError("Betriebsart eines Servers kann nicht geändert werden; neuen Server hinzufügen")
    sid=old["id"] if old else ("local" if mode=="local" else secrets.token_hex(8))
    result={"id":sid,"name":name.strip(),"mode":mode,"enabled":d["enabled"]}
    if mode=="ssh":
        result.update(remote.validate(d))
        if not result["host"]: raise ValueError("SSH-Hostname erforderlich, auch bei deaktiviertem Server")
        if old and (old.get("host"),old.get("port"),old.get("username"))!=(result["host"],result["port"],result["username"]):
            raise ValueError("SSH-Ziel ist an die Server-ID gebunden; bitte neuen Server anlegen")
    return result
def save(d):
    rows=all_sources()
    action=d.get("action")
    if action=="add":
        if len(rows)>=MAX: raise ValueError("Maximal 8 Server")
        item=validate(d)
        if any(x["id"]==item["id"] for x in rows): raise ValueError("Lokaler Server bereits vorhanden")
        # A legacy remote retains its original alias file; avoid sharing it with local.
        if item["id"]=="local" and any(x["id"]=="legacy" for x in rows):
            raise ValueError("Legacy-Remote-Konfiguration zuerst gemäß Migrationsanleitung migrieren")
        rows.append(item)
    elif action=="update":
        old=next((x for x in rows if x["id"]==d.get("id")),None)
        if old is None: raise ValueError("Server nicht gefunden")
        item=validate(d,old); rows=[item if x["id"]==item["id"] else x for x in rows]
    else: raise ValueError("Aktion ungültig")
    fd,path=tempfile.mkstemp(dir=STATE,prefix=".servers.")
    try:
        with os.fdopen(fd,"w") as f: json.dump(rows,f,ensure_ascii=False)
        os.replace(path,FILE)
    finally:
        if os.path.exists(path): os.unlink(path)
    return item
