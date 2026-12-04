"""TLS certificate management. One atomic PEM bundle, readable only by the service user."""
import argparse, datetime, ipaddress, json, os, re, socket, ssl, subprocess, tempfile
from pathlib import Path
from threading import RLock
from config import STATE, WEB_BIND, WEB_PORT
DIR=STATE/"tls"
BUNDLE=DIR/"server.pem"
LOCK=RLock()
MAX_PEM=100000
def openssl(*args):
    p=subprocess.run(["/usr/bin/openssl",*args],capture_output=True,text=True,timeout=15)
    if p.returncode: raise ValueError("OpenSSL: Zertifikat oder Schlüssel ungültig")
    return p.stdout
def context(path=BUNDLE):
    c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.minimum_version=ssl.TLSVersion.TLSv1_2
    c.load_cert_chain(str(path),password=lambda:b"")
    return c
def safe_names(values):
    if not isinstance(values,list) or not 1<=len(values)<=12: raise ValueError("1 bis 12 DNS-Namen/IP-Adressen erforderlich")
    out=[]
    for name in values:
        if not isinstance(name,str): raise ValueError("Ungültiger SAN")
        name=name.strip()
        try: item="IP:"+str(ipaddress.ip_address(name))
        except ValueError:
            if len(name)>253 or not all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?",x) for x in name.split(".")): raise ValueError("DNS-Name ungültig: "+name)
            item="DNS:"+name
        if item not in out: out.append(item)
    return out
def defaults():
    names=["localhost","127.0.0.1"]
    if WEB_BIND not in ("0.0.0.0","127.0.0.1"): names.append(WEB_BIND)
    host=socket.gethostname()
    try: safe_names([host]); names.append(host)
    except ValueError: pass
    return list(dict.fromkeys(names))
def pem_blocks(text,kind):
    if not isinstance(text,str) or len(text)>MAX_PEM: raise ValueError("PEM-Datei ungültig oder zu groß")
    patterns={"cert":r"-----BEGIN CERTIFICATE-----[\s\S]+?-----END CERTIFICATE-----",
              "key":r"-----BEGIN ((?:RSA |EC )?PRIVATE KEY)-----[\s\S]+?-----END \1-----"}
    matches=list(re.finditer(patterns[kind],text))
    if not matches or (kind=="key" and len(matches)!=1): raise ValueError("PEM-Format erwartet; Schlüssel darf nicht verschlüsselt sein")
    rest=re.sub(patterns[kind],"",text)
    if rest.strip(): raise ValueError("Unerwartete PEM-Inhalte")
    return "\n".join(x.group() for x in matches)+"\n"
def install(cert,key):
    cert=pem_blocks(cert,"cert"); key=pem_blocks(key,"key")
    with LOCK:
        DIR.mkdir(mode=0o700,parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(dir=DIR,prefix=".cert-")
        path=Path(tmp)
        try:
            with os.fdopen(fd,"w") as f: f.write(cert+key); f.flush(); os.fsync(f.fileno())
            context(path)
            openssl("x509","-in",str(path),"-noout","-checkend","0")
            start=openssl("x509","-in",str(path),"-noout","-startdate").strip().split("=",1)[1]
            dt=datetime.datetime.strptime(start,"%b %d %H:%M:%S %Y %Z").replace(tzinfo=datetime.timezone.utc)
            if dt>datetime.datetime.now(datetime.timezone.utc): raise ValueError("Zertifikat ist noch nicht gültig")
            os.replace(path,BUNDLE)
        finally:
            path.unlink(missing_ok=True)
def generate(names=None):
    sans=safe_names(names or defaults())
    with tempfile.TemporaryDirectory() as td:
        p=Path(td); cert=p/"cert.pem"; key=p/"key.pem"
        openssl("req","-x509","-newkey","rsa:3072","-nodes","-sha256","-days","365","-subj","/CN=RustDesk Monitor","-addext","subjectAltName="+",".join(sans),"-addext","basicConstraints=critical,CA:FALSE","-addext","keyUsage=critical,digitalSignature,keyEncipherment","-addext","extendedKeyUsage=serverAuth","-keyout",str(key),"-out",str(cert))
        install(cert.read_text(),key.read_text())
def status():
    with LOCK:
        text=openssl("x509","-in",str(BUNDLE),"-noout","-subject","-issuer","-dates","-fingerprint","-sha256","-ext","subjectAltName")
        return {"certificate":text,"default_names":defaults(),"minimum_tls":"1.2","port":WEB_PORT}
def public_cert():
    with LOCK:
        return openssl("x509","-in",str(BUNDLE),"-outform","PEM")
class ContextCache:
    def __init__(self):
        self.lock=RLock(); self.stamp=None; self.ctx=None
        self.get()
    def get(self):
        with self.lock:
            st=BUNDLE.stat(); stamp=(st.st_ino,st.st_mtime_ns,st.st_size)
            if self.stamp!=stamp:
                self.ctx=context(); self.stamp=stamp
            return self.ctx
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["initialize","generate","import","status"])
    p.add_argument("--name",action="append")
    p.add_argument("--cert"); p.add_argument("--key")
    args=p.parse_args()
    if args.action=="initialize":
        if not BUNDLE.exists(): generate()
    elif args.action=="generate": generate(args.name)
    elif args.action=="import":
        if not args.cert or not args.key: p.error("--cert and --key required")
        install(Path(args.cert).read_text(),Path(args.key).read_text())
    print(json.dumps(status(),ensure_ascii=False))
