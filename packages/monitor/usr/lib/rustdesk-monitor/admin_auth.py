import hashlib, hmac, json, os, secrets, tempfile, getpass, sys
from pathlib import Path
from threading import RLock
AUTH=Path("/var/lib/rustdesk-monitor/admin-auth.json")
LOCK=RLock()
ROUNDS=600000
def make_record(password):
    salt=secrets.token_bytes(32)
    return {"version":1,"algorithm":"pbkdf2_sha256","rounds":ROUNDS,"salt":salt.hex(),"hash":hashlib.pbkdf2_hmac("sha256",password.encode(),salt,ROUNDS).hex()}
def verify(password):
    if not isinstance(password,str) or len(password)>256: return False
    with LOCK:
        data=json.loads(AUTH.read_text())
        if data.get("algorithm")!="pbkdf2_sha256" or data.get("rounds")!=ROUNDS: return False
        computed=hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(data["salt"]),ROUNDS)
        return hmac.compare_digest(computed,bytes.fromhex(data["hash"]))
def set_password(password):
    if not isinstance(password,str) or not 12<=len(password)<=256 or any(ord(x)<32 or ord(x)==127 for x in password):
        raise ValueError("Kennwort: 12 bis 256 Zeichen, keine Steuerzeichen")
    with LOCK:
        fd,name=tempfile.mkstemp(dir=AUTH.parent,prefix=".admin-auth.")
        try:
            with os.fdopen(fd,"w") as f:
                json.dump(make_record(password),f); f.flush(); os.fsync(f.fileno())
            if os.geteuid()==0:
                import pwd
                u=pwd.getpwnam("rustdesk-monitor")
                os.chown(name,u.pw_uid,u.pw_gid)
            os.replace(name,AUTH)
        finally:
            if os.path.exists(name): os.unlink(name)
if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--initialize":
        if AUTH.exists(): raise SystemExit("Admin already initialized")
        p=secrets.token_urlsafe(24)
        set_password(p)
        with os.fdopen(os.open("/root/rustdesk-monitor-initial-password",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as f: f.write(p+"\n")
        print("Initial admin password created in root-only file.")
    else:
        p=getpass.getpass("Neues Admin-Kennwort: ")
        if p!=getpass.getpass("Kennwort wiederholen: "): raise SystemExit("Kennwörter stimmen nicht überein")
        set_password(p)
        print("Admin-Kennwort aktualisiert.")
