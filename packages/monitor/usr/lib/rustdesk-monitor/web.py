import json, secrets, hmac, re, os, tempfile, ipaddress
from pathlib import Path
from http.server import ThreadingHTTPServer
import server
from config import APP, BASE_TOPIC, WEB_BIND, WEB_PORT
import admin_auth
import tls_manager
import stats_store
from urllib.parse import urlsplit, parse_qs
import ssl, socket
import remote
import base64, binascii, time
from threading import Lock
CLIENT_LOCK=Lock()
import sources
SOURCE_LOCK=Lock()
DIR=Path("/var/lib/rustdesk-monitor")
CFG=DIR/"mqtt.json"

DEFAULT={"enabled":False,"host":"127.0.0.1","port":1883,"username":"","password":"","tls":False,"topic":BASE_TOPIC,"discovery":True,"discovery_prefix":"homeassistant","interval":5}
def read_cfg():
    return DEFAULT | (json.loads(CFG.read_text()) if CFG.exists() else {})
def atomic(p,data):
    with tempfile.NamedTemporaryFile(dir=DIR,mode="w",delete=False) as f:
        f.write(json.dumps(data,ensure_ascii=False)); name=f.name
    os.replace(name,p)
class Handler(server.Handler):
    def allowed(self):
        return server.allowed(self.client_address[0])
    def reply(self,code,body,kind="application/json"):
        if isinstance(body,dict): body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type",kind)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def challenge(self):
        self.send_response(401)
        self.send_header("WWW-Authenticate",'Basic realm="RustDesk Monitor", charset="UTF-8"')
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length","0")
        self.end_headers()
    def authenticate(self):
        if not self.allowed(): self.send_error(403); return False
        value=self.headers.get("Authorization","")
        if not value.startswith("Basic ") or len(value)>4096:
            self.challenge(); return False
        try:
            decoded=base64.b64decode(value[6:],validate=True).decode("utf-8")
            user,sep,password=decoded.partition(":")
            if sep and hmac.compare_digest(user.encode(),b"admin") and admin_auth.verify(password):
                return True
        except (ValueError,UnicodeError,binascii.Error): pass
        except Exception:
            self.send_error(503); return False
        time.sleep(0.5)
        self.challenge(); return False
    def do_GET(self):
        if not self.allowed(): self.send_error(403); return
        # Health is deliberately minimal and remains available to monitoring.
        if self.path=="/health": return super().do_GET()
        if not self.authenticate(): return
        path=urlsplit(self.path)
        if path.path=="/statistics":
            self.reply(200,(APP/"statistics.html").read_bytes(),"text/html; charset=utf-8"); return
        if path.path in ("/api/statistics","/api/statistics.csv"):
            try:
                q=parse_qs(path.query)
                d=stats_store.query(q.get("window",["24h"])[0],q.get("server",[""])[0])
                if path.path.endswith(".csv"):
                    kind=q.get("kind",["clients"])[0]
                    self.reply(200,stats_store.csv_bytes(d,kind),"text/csv; charset=utf-8")
                else: self.reply(200,d)
            except ValueError as e: self.reply(400,{"error":str(e)})
            except Exception: self.reply(503,{"error":"Statistikdatenbank nicht verfügbar"})
            return
        if path.path=="/downloads":
            root=Path("/usr/local/share/rustdesk-monitor/downloads")
            names=sorted(p.name for p in root.glob("*.deb") if p.is_file() and not p.is_symlink() and re.fullmatch(r"rustdesk-monitor(?:-collector|-docker-logs)?_[0-9]+[.][0-9]+[.][0-9]+_all[.]deb",p.name))
            import html
            body=("<!doctype html><meta charset=utf-8><title>RustDesk Downloads</title><a href='/'>Live-Status</a><h1>DEB-Pakete</h1>"+ "".join("<p><a download href='/download/"+html.escape(n)+"'>"+html.escape(n)+"</a></p>" for n in names)).encode()
            self.reply(200,body,"text/html; charset=utf-8"); return
        if path.path.startswith("/download/"):
            name=path.path.removeprefix("/download/")
            if not re.fullmatch(r"rustdesk-monitor(?:-collector|-docker-logs)?_[0-9]+[.][0-9]+[.][0-9]+_all[.]deb",name):
                self.send_error(404); return
            file=Path("/usr/local/share/rustdesk-monitor/downloads")/name
            if not file.is_file() or file.is_symlink(): self.send_error(404); return
            self.reply(200,file.read_bytes(),"application/vnd.debian.binary-package"); return
        if self.path=="/tls":
            self.reply(200,(APP/"tls.html").read_bytes(),"text/html; charset=utf-8"); return
        if self.path=="/api/tls":
            self.reply(200,tls_manager.status()); return
        if self.path=="/tls/certificate.pem":
            self.reply(200,tls_manager.public_cert().encode(),"application/x-pem-file"); return
        if self.path=="/remote":
            self.reply(200,(APP/"remote.html").read_bytes(),"text/html; charset=utf-8"); return
        if self.path=="/api/remote":
            self.reply(200,{"servers":sources.all_sources(),"max_servers":sources.MAX}); return
        if self.path=="/account":
            self.reply(200,(APP/"account.html").read_bytes(),"text/html; charset=utf-8"); return
        if self.path=="/settings":
            self.reply(200,(APP/"settings.html").read_bytes(),"text/html; charset=utf-8"); return
        if self.path=="/api/mqtt":
            cfg=read_cfg(); cfg["password_set"]=bool(cfg.pop("password",""))
            try: status=json.loads((DIR/"publisher-status.json").read_text())
            except Exception: status={"state":"unknown"}
            self.reply(200,{"config":cfg,"status":status}); return
        super().do_GET()
    def do_POST(self):
        if not self.authenticate(): return
        if self.path not in ("/api/mqtt","/api/clients/name","/api/account/password","/api/remote","/api/tls"): self.send_error(404); return
        if self.headers.get("Content-Type","").split(";")[0]!="application/json": self.send_error(415); return
        origin=self.headers.get("Origin")
        if origin and origin!="https://"+self.headers.get("Host",""): self.send_error(403); return
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=(220000 if self.path=="/api/tls" else 16384): raise ValueError("Ungültige Anfrage")
            d=json.loads(self.rfile.read(n))
            if self.path=="/api/tls":
                if d.get("action")=="generate": tls_manager.generate(d.get("names"))
                elif d.get("action")=="import": tls_manager.install(d.get("certificate"),d.get("key"))
                else: raise ValueError("Aktion ungültig")
                self.reply(200,{"ok":True,"status":tls_manager.status()})
                return
            if self.path=="/api/remote":
                with SOURCE_LOCK: item=sources.save(d)
                self.reply(200,{"ok":True,"server":item})
                return
            if self.path=="/api/account/password":
                old=d.get("current_password")
                new=d.get("new_password")
                if new!=d.get("confirm_password"): raise ValueError("Kennwörter stimmen nicht überein")
                with admin_auth.LOCK:
                    if not admin_auth.verify(old):
                        self.reply(403,{"error":"Aktuelles Kennwort falsch"}); return
                    admin_auth.set_password(new)
                self.reply(200,{"ok":True})
                return
            if self.path=="/api/clients/name":
                sid=d.get("server_id","local")
                if not any(x["id"]==sid for x in sources.all_sources()): raise ValueError("Server unbekannt")
                client_id=d.get("id")
                name=d.get("name")
                if not isinstance(client_id,str) or not 1<=len(client_id)<=100 or not isinstance(name,str):
                    raise ValueError("ID oder Name ungültig")
                name=name.strip()
                if len(name)>100 or any(ord(c)<32 or ord(c)==127 for c in name):
                    raise ValueError("Anzeigename ungültig")
                with CLIENT_LOCK:
                    clients=sources.read_aliases(sid)
                    if client_id not in clients:
                        if not any(x["id"]==client_id and x["server_id"]==sid for x in server.collect()["clients"]):
                            self.reply(404,{"error":"Client nicht bekannt"}); return
                    entry=clients.setdefault(client_id,{})
                    if name: entry["name"]=name
                    else: entry.pop("name",None)
                    atomic(sources.aliases(sid),clients)
                self.reply(200,{"ok":True,"id":client_id,"manual_name":name or None})
                return
            old=read_cfg()
            cfg={k:d.get(k,DEFAULT[k]) for k in DEFAULT if k!="password"}
            for k in ("enabled","tls","discovery"):
                if not isinstance(cfg[k],bool): raise ValueError(k)
            cfg["port"]=int(cfg["port"]); cfg["interval"]=int(cfg["interval"])
            if not 1<=cfg["port"]<=65535 or not 5<=cfg["interval"]<=300: raise ValueError("Port oder Intervall ungültig")
            cfg["host"]=str(cfg["host"]).strip()
            if not re.fullmatch(r"[A-Za-z0-9._:-]{1,253}",cfg["host"]): raise ValueError("Broker-Hostname ungültig")
            cfg["username"]=str(cfg["username"])[:256]
            for k in ("topic","discovery_prefix"):
                cfg[k]=str(cfg[k]).strip("/")
                if not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*",cfg[k]) or len(cfg[k])>150: raise ValueError("Topic ungültig")
            same=all(cfg[k]==old[k] for k in ("host","port","username","tls"))
            cfg["password"]="" if d.get("clear_password") else str(d.get("password") or (old["password"] if same else ""))
            if len(cfg["password"])>4096: raise ValueError("Passwort zu lang")
            atomic(CFG,cfg)
            self.reply(200,{"ok":True})
        except ssl.SSLError:
            self.reply(400,{"error":"Zertifikat und privater Schlüssel passen nicht zusammen oder sind ungültig"})
        except (ValueError,TypeError,KeyError) as e: self.reply(400,{"error":"Eingaben prüfen: "+str(e)})
        except Exception: self.reply(500,{"error":"Konfiguration konnte nicht gespeichert werden"})
class TLSHTTPServer(ThreadingHTTPServer):
    def __init__(self,addr,handler):
        self.tls=tls_manager.ContextCache()
        super().__init__(addr,handler)
    def process_request_thread(self,request,client_address):
        try:
            if not server.allowed(client_address[0]): return
            request.settimeout(8)
            wrapped=self.tls.get().wrap_socket(request,server_side=True)
        except (OSError,ValueError): return
        else:
            wrapped.settimeout(25)
            super().process_request_thread(wrapped,client_address)
        finally:
            request.close()
if __name__=="__main__":
    TLSHTTPServer((WEB_BIND,WEB_PORT),Handler).serve_forever()
