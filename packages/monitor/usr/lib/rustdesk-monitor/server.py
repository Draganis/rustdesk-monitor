import json, socket, sqlite3, re, ipaddress, subprocess, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from collections import deque

from config import *
BASE=DATA
LOG=RELAY_LOG
NAMES=STATE/"clients.json"
DISCOVERY=STATE/"discovery.json"

def varint(n):
    b=bytearray()
    while n>=128: b.append((n&127)|128); n>>=7
    b.append(n); return bytes(b)
def field(n,b): return varint(n*8+2)+varint(len(b))+b
def readvar(b,i):
    v=0
    for shift in range(0,70,7):
        x=b[i]; i+=1; v|=(x&127)<<shift
        if not x&128: return v,i
    raise ValueError("invalid varint")
def unpack(b,n):
    i=0
    while i<len(b):
        tag,i=readvar(b,i)
        if tag&7 != 2: raise ValueError("unexpected protobuf field")
        size,i=readvar(b,i)
        if i+size>len(b): raise ValueError("short protobuf")
        if tag>>3==n: return b[i:i+size]
        i+=size
    raise ValueError("missing field")
def exact(s,n):
    b=b""
    while len(b)<n:
        x=s.recv(n-len(b))
        if not x: raise EOFError("short RustDesk response")
        b+=x
    return b
def online(ids):
    # An empty inventory still requires a live HBBS probe.
    empty=not ids
    if empty: ids=["0"]
    out={}
    for offset in range(0,len(ids),100):
        batch=ids[offset:offset+100]
        p=field(23,b"".join(field(2,i.encode()) for i in batch))
        h=next(h for h in range(1,5) if len(p)<1<<(8*h-2))
        with socket.create_connection((HBBS_HOST,HBBS_PORT),3) as s:
            s.sendall(((len(p)<<2)|(h-1)).to_bytes(h,"little")+p)
            b=exact(s,1); h=(b[0]&3)+1
            n=int.from_bytes(b+exact(s,h-1),"little")>>2
            if n>65536: raise ValueError("oversized response")
            states=unpack(unpack(exact(s,n),24),1)
            if len(states)!=(len(batch)+7)//8: raise ValueError("invalid online bitset")
            out.update({i:bool(states[j//8] & (128>>(j%8))) for j,i in enumerate(batch)})
    return {} if empty else out
def norm(ip):
    try:
        a=ipaddress.ip_address(ip)
        return str(getattr(a,"ipv4_mapped",None) or a)
    except ValueError: return ip
def endpoint(s):
    ip,port=s.rsplit(":",1)
    return norm(ip.strip("[]")),int(port)
def command(port,cmd):
    with socket.create_connection((HBBR_HOST,port),3) as s:
        s.sendall(cmd.encode())
        chunks=[]
        while True:
            x=s.recv(16384)
            if not x: break
            chunks.append(x)
            if sum(map(len,chunks))>262144: raise ValueError("oversized response")
        return b"".join(chunks).decode()
def log_sessions():
    if BACKEND=="docker-host" and time.time()-LOG.stat().st_mtime>90:
        raise RuntimeError("Docker HBBR log export stale (>90s)")
    pending={}; paired={}; history=[]
    # Only retain recent bounded log history; active state crosschecked against sockets.
    with LOG.open("rb") as f:
        f.seek(max(0,LOG.stat().st_size-2_000_000))
        if f.tell(): f.readline()
        for raw in f:
            line=raw.decode(errors="replace").strip()
            ts=line[1:line.index("]")] if line.startswith("[") and "]" in line else ""
            m=re.search(r"New relay request (\S+) from (\S+)",line)
            if m:
                pending[m[1]]=endpoint(m[2]); continue
            m=re.search(r"Relayrequest (\S+) from (\S+) got paired",line)
            if m:
                x={"session":m[1],"started":ts,"a":pending.pop(m[1],None),"b":endpoint(m[2])}
                paired[x["b"]]=x; continue
            m=re.search(r"Relay of (\S+) closed",line)
            if m:
                x=paired.pop(endpoint(m[1]),None)
                if x: history.append(dict(x,ended=ts))
    return list(paired.values()),history[-20:][::-1]
def sockets():
    result=subprocess.run(["/usr/bin/ss","-Htn","state","established",f"( sport = :{HBBR_PORT} or sport = :{HBBR_WS_PORT} )"],capture_output=True,text=True,check=True,timeout=3)
    return {endpoint(l.split()[-1]) for l in result.stdout.splitlines() if l.strip()}
def collect_local():
    errors={}
    names=json.loads(NAMES.read_text())
    devices={i:{"id":i,**v,"name":v.get("name") or i,"name_source":"manual" if v.get("name") else "id","ip_source":"manual" if v.get("ip") else None,"registered":False,"online":None} for i,v in names.items()}
    try:
        with sqlite3.connect("file:"+str(BASE/"db_v2.sqlite3")+"?mode=ro",uri=True,timeout=2) as c:
            for i,created,info in c.execute("select id,created_at,info from peer"):
                d=devices.setdefault(i,{"id":i,"name":i,"name_source":"id","online":None})
                d.update(registered=True,registered_at=created)
                d["ip"]=norm(json.loads(info).get("ip",""))
                d["ip_source"]="hbbs"
    except Exception as e: errors["database"]=str(e)
    discovery={"last_scan":None,"error":None,"fresh":False,"responded":0}
    try:
        cache=json.loads(DISCOVERY.read_text()) if DISCOVERY_ENABLED else {"scan_epoch":0,"last_scan":None,"peers":{}}
        fresh=time.time()-cache["scan_epoch"]<150
        discovery.update(last_scan=cache["last_scan"],error=cache.get("error"),fresh=fresh)
        for i,obs in cache.get("peers",{}).items():
            if time.time()-obs.get("last_seen_epoch",0)>86400: continue
            d=devices.setdefault(i,{"id":i,"name":i,"name_source":"id","registered":False,"online":None})
            current=bool(fresh and obs.get("responded") and not cache.get("error"))
            d["discovery"]={"last_seen":obs["last_seen"],"responded":current,"ambiguous":obs.get("ambiguous",False),"source":"lan_discovery"}
            if current: discovery["responded"]+=1
            if not obs.get("ambiguous") and len(obs.get("responses",[]))==1:
                info=obs["responses"][0]
                d["discovery"].update({k:info.get(k,"") for k in ("hostname","username","platform","mac","ip")})
                # Never override a configured alias or HBBS address.
                if not d.get("ip"):
                    d["ip"]=info.get("ip",""); d["ip_source"]="lan_discovery"
                if d.get("name_source")!="manual" and info.get("hostname"):
                    d["name"]=info["hostname"]; d["name_source"]="lan_discovery"
    except FileNotFoundError: pass
    except Exception as e: discovery["error"]=str(e)
    try:
        for i,v in online(list(devices)).items(): devices[i]["online"]=v
    except Exception as e: errors["hbbs"]=str(e)
    active=None; history=[]; usage=None; conns=None
    try:
        if BACKEND=="docker-bridge": raise RuntimeError("Docker bridge: relay sockets in container namespace unavailable")
        conns=sockets()
        pairs,history=log_sessions()
        active=[x for x in pairs if x["b"] in conns and (x["a"] is None or tuple(x["a"]) in conns)]
    except Exception as e: errors["relay_sessions"]=str(e)
    try:
        if BACKEND=="docker-bridge": raise RuntimeError("Docker bridge: loopback admin socket unavailable")
        if BACKEND=="docker-host" and HBBR_HOST not in ("127.0.0.1","::1"): raise RuntimeError("Docker HBBR admin requires local loopback")
        usage=command(HBBR_PORT,"u").splitlines()
    except Exception as e: errors["hbbr"]=str(e)
    return {"updated":datetime.now(timezone.utc).isoformat(),"clients":list(devices.values()),"relay_sessions":active,"relay_tcp_connections":sorted(conns) if conns is not None else None,"relay_usage":usage,"relay_history":history,"discovery":discovery,"backend":BACKEND,"errors":errors}

from concurrent.futures import ThreadPoolExecutor
from threading import Lock
import sources
_SNAPSHOT_LOCK=Lock()
_previous={}
def failed_snapshot(message):
    return {"updated":datetime.now(timezone.utc).isoformat(),"clients":[],"relay_sessions":None,"relay_tcp_connections":None,"relay_usage":None,"relay_history":[],"discovery":{"last_scan":None,"fresh":False,"responded":0,"error":None},"errors":{"remote":message,"database":"source unavailable","hbbs":"source unavailable"}}
def one_source(cfg):
    import remote
    sid=cfg["id"]; names=sources.read_aliases(sid)
    try:
        if cfg["mode"]=="local":
            d=collect_local()
        else:
            d=remote.snapshot(cfg,list(names))
        clients={x["id"]:dict(x) for x in d["clients"]}
    except Exception as e:
        d=failed_snapshot(str(e)); clients={}
    if d["errors"].get("database") or d["errors"].get("hbbs"):
        for i,x in _previous.get(sid,{}).items():
            clients.setdefault(i,dict(x,online=None,registered=None))
    for i,v in names.items():
        x=clients.setdefault(i,{"id":i,"name":i,"name_source":"id","registered":None,"online":None})
        if v.get("name"): x.update(name=v["name"],name_source="manual")
        if not x.get("ip") and v.get("ip"): x.update(ip=v["ip"],ip_source="manual")
    for x in clients.values():
        x["server_id"]=sid; x["server_name"]=cfg["name"]
        if d["errors"].get("hbbs"): x["online"]=None
        if d["errors"].get("database"): x["registered"]=None
    d["clients"]=list(clients.values())
    d["source"]={"id":sid,"name":cfg["name"],"mode":cfg["mode"],"backend":d.get("backend","unknown"),"enabled":True}
    if cfg["mode"]=="ssh": d["source"].update(host=cfg["host"],port=cfg["port"])
    return d
def relay_kbps(d):
    rows=d.get("relay_usage"); sessions=d.get("relay_sessions")
    if rows is None or sessions is None: return None
    # HBBR 1.1.16 prints highest, average, current kbit/s in that order.
    # Require all paired sessions to be represented, including just-opened ones.
    if len(rows)!=len(sessions): return None
    rates=[]
    for row in rows:
        m=re.fullmatch(r".+?:\s+\d+s\s+\d+(?:\.\d+)?MB\s+\d+kb/s\s+\d+kb/s\s+(\d+)kb/s",row.strip())
        if not m: return None
        rates.append(int(m[1]))
    return sum(rates)
def collect(history_full=False):
    with _SNAPSHOT_LOCK:
        cfgs=sources.all_sources()
        enabled=[x for x in cfgs if x["enabled"]]
        with ThreadPoolExecutor(max_workers=4) as pool:
            snapshots=list(pool.map(one_source,enabled))
        _previous.clear()
        _previous.update({d["source"]["id"]:{x["id"]:dict(x) for x in d["clients"]} for d in snapshots})
        clients=[]; sessions=[]; history=[]; usage=[]; conns=[]; errors={}; results=[]
        discovery={"last_scan":None,"fresh":False,"responded":0,"error":None}
        unknown_relay=False
        for d in snapshots:
            src=d["source"]; sid=src["id"]
            clients.extend(d["clients"])
            if d["relay_sessions"] is None: unknown_relay=True
            else: sessions.extend(dict(x,server_id=sid,server_name=src["name"]) for x in d["relay_sessions"])
            history.extend(dict(x,server_id=sid,server_name=src["name"]) for x in d["relay_history"])
            usage.extend(src["name"]+": "+x for x in (d["relay_usage"] or []))
            conns.extend({"server_id":sid,"endpoint":x} for x in (d["relay_tcp_connections"] or []))
            if d["errors"]: errors[sid]=d["errors"]
            if src["mode"]=="local": discovery=d["discovery"]
            results.append({**src,"errors":d["errors"],"updated":d["updated"],"known_clients":None if "database" in d["errors"] else len(d["clients"]),"online_clients":None if "hbbs" in d["errors"] or "database" in d["errors"] else sum(x["online"] is True for x in d["clients"]),"active_relays":None if d["relay_sessions"] is None else len(d["relay_sessions"]),"relay_kbps":relay_kbps(d)})
        results.extend({k:v for k,v in c.items() if k not in ("username",)} for c in cfgs if not c["enabled"])
        return {"updated":datetime.now(timezone.utc).isoformat(),"clients":clients,"servers":results,"source":{"mode":"multi"},"relay_sessions":sessions,"relay_count_complete":not unknown_relay,"relay_tcp_connections":conns,"relay_usage":usage,"relay_history":sorted(history,key=lambda x:x.get("started",""),reverse=True)[:(len(history) if history_full else 50)],"discovery":discovery,"errors":errors}

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if not allowed(self.client_address[0]):
            self.send_error(403); return
        if self.path=="/api/status":
            try: body=json.dumps(collect(),ensure_ascii=False).encode(); kind="application/json"
            except Exception: self.send_error(503); return
        elif self.path=="/":
            body=(APP/"index.html").read_bytes(); kind="text/html; charset=utf-8"
        elif self.path=="/health":
            try:
                d=collect()
                if d["errors"]: self.send_error(503); return
                body=b'{"ok":true}'; kind="application/json"
            except Exception: self.send_error(503); return
        else: self.send_error(404); return
        self.send_response(200); self.send_header("Content-Type",kind); self.send_header("Cache-Control","no-store"); self.send_header("X-Content-Type-Options","nosniff"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self,*args): pass
if __name__=="__main__":
    ThreadingHTTPServer((WEB_BIND,WEB_PORT),Handler).serve_forever()
