"""Read-only RustDesk native LAN discovery (PeerDiscovery ping/pong)."""
import ipaddress, json, os, re, socket, tempfile, time
from datetime import datetime, timezone
from pathlib import Path
from server import field, readvar
from config import DISCOVERY_IP as IP, DISCOVERY_NET as NET, DISCOVERY_ENABLED

CACHE=Path("/var/lib/rustdesk-monitor/discovery.json")
PORT=21119
INTERVAL=60
RETENTION=86400
MAX_PEERS=512

def fields(buf):
    i=0
    while i<len(buf):
        tag,i=readvar(buf,i)
        if tag==0: raise ValueError("invalid tag")
        wire=tag&7
        if wire==2:
            n,i=readvar(buf,i)
            if n>len(buf)-i: raise ValueError("truncated")
            yield tag>>3,buf[i:i+n]
            i+=n
        elif wire==0: _,i=readvar(buf,i)
        elif wire in (1,5):
            i+=8 if wire==1 else 4
            if i>len(buf): raise ValueError("truncated")
        else: raise ValueError("unsupported wire type")

def parse(packet,addr):
    outer=dict(fields(packet))
    if 22 not in outer: return None
    inner=dict(fields(outer[22]))
    if inner.get(1)!=b"pong": return None
    def val(n):
        s=inner.get(n,b"").decode("utf-8")
        return "".join(x for x in s if x.isprintable()).strip()[:256]
    rid=val(3)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}",rid): return None
    return {"id":rid,"hostname":val(5),"username":val(4),"platform":val(6),"mac":val(2),"ip":addr[0]}

def discover():
    peers={}
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
        s.bind((IP,0)); s.settimeout(.3)
        query=field(22,field(1,b"ping"))
        s.sendto(query,("255.255.255.255",PORT))
        deadline=time.monotonic()+3
        while time.monotonic()<deadline and len(peers)<MAX_PEERS:
            try: packet,addr=s.recvfrom(2048)
            except socket.timeout: continue
            if addr[1]!=PORT or ipaddress.ip_address(addr[0]) not in NET or addr[0]==IP: continue
            try: p=parse(packet,addr)
            except (ValueError,IndexError,UnicodeError): continue
            if p is None: continue
            peers.setdefault(p["id"],{})[addr[0]]=p
    return peers

def write_cache(data):
    fd,name=tempfile.mkstemp(dir=CACHE.parent,prefix=".discovery.")
    try:
        with os.fdopen(fd,"w") as f: json.dump(data,f,ensure_ascii=False)
        os.replace(name,CACHE)
    finally:
        if os.path.exists(name): os.unlink(name)

def main():
    import sources
    if not any(x["enabled"] and x["mode"]=="local" for x in sources.all_sources()): return
    if not DISCOVERY_ENABLED:
        print("LAN Discovery disabled or no private IPv4 interface")
        return
    now=time.time()
    try: old=json.loads(CACHE.read_text()).get("peers",{})
    except (OSError,ValueError): old={}
    old={i:p for i,p in old.items() if now-p.get("last_seen_epoch",0)<RETENTION}
    try:
        peers=discover()
        for rid,by_ip in peers.items():
            responses=list(by_ip.values())
            old[rid]={"responses":responses,"last_seen_epoch":now,
                "last_seen":datetime.fromtimestamp(now,timezone.utc).isoformat(),
                "ambiguous":len(responses)>1}
        # Keep last observations for one day, but never mark a missed scan as current.
        for rid,p in old.items(): p["responded"]=rid in peers
        write_cache({"last_scan":datetime.now(timezone.utc).isoformat(),"scan_epoch":now,"error":None,"peers":old})
        print("LAN Discovery: %d IDs answered"%len(peers),flush=True)
    except OSError as e:
        for p in old.values(): p["responded"]=False
        write_cache({"last_scan":datetime.now(timezone.utc).isoformat(),"scan_epoch":now,"error":str(e),"peers":old})
        raise

if __name__=="__main__": main()
