import json, time, signal, hashlib, re
from pathlib import Path
import paho.mqtt.client as mqtt
from server import collect
from config import DEVICE_ID, WEB_URL, CFG as INSTALL_CONFIG
from threading import Event

DIR=Path("/var/lib/rustdesk-monitor")
CFG=DIR/"mqtt.json"
STOP=Event()
def stop(*args): STOP.set()
signal.signal(signal.SIGTERM,stop)
signal.signal(signal.SIGINT,stop)
def write_status(**data):
    tmp=DIR/"publisher-status.tmp"
    tmp.write_text(json.dumps(data,ensure_ascii=False))
    tmp.replace(DIR/"publisher-status.json")
def publish(c,t,p):
    msg=c.publish(t,p,qos=1,retain=True)
    msg.wait_for_publish(timeout=5)
    if not msg.is_published(): raise RuntimeError("MQTT publish timeout")
def run_config(cfg,raw):
    base=cfg["topic"].strip("/")
    prefix=cfg["discovery_prefix"].strip("/")
    availability=base+"/availability"
    ready=Event(); reason=[None]
    c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id=INSTALL_CONFIG.get("mqtt_client_id","rdm-"+DEVICE_ID))
    if cfg.get("username"): c.username_pw_set(cfg["username"],cfg.get("password",""))
    if cfg.get("tls"): c.tls_set()
    c.will_set(availability,"offline",qos=1,retain=True)
    def connected(client,userdata,flags,rc,properties):
        reason[0]=str(rc)
        if not rc.is_failure: ready.set()
    def disconnected(client,userdata,flags,rc,properties):
        ready.clear()
    c.on_connect=connected; c.on_disconnect=disconnected
    c.reconnect_delay_set(1,20)
    announced={}
    started=False
    try:
        c.connect(cfg["host"],int(cfg["port"]),keepalive=20)
        c.loop_start(); started=True
        if not ready.wait(8): raise RuntimeError("Broker: "+str(reason[0] or "keine Antwort"))
        device={"identifiers":[DEVICE_ID],"name":"RustDesk Monitor","manufacturer":"RustDesk Monitor","model":"OSS local","configuration_url":WEB_URL}
        def entity(domain,key,name,value,attrs=None,icon=None,device_class=None,source=None):
            entity_device=device if source is None or source["id"] in ("local","legacy") else {"identifiers":[DEVICE_ID+"_"+source["id"]],"name":"RustDesk · "+source["name"],"manufacturer":"RustDesk Monitor","model":"SSH collector","via_device":DEVICE_ID,"configuration_url":WEB_URL}
            topic=base+"/entities/"+key
            conf={"name":name,"unique_id":DEVICE_ID+"_"+key,"default_entity_id":domain+".rustdesk_"+key,"state_topic":topic+"/state","availability":[{"topic":availability},{"topic":topic+"/availability"}],"availability_mode":"all","device":entity_device,"expire_after":max(45,cfg["interval"]*3)}
            if attrs is not None: conf["json_attributes_topic"]=topic+"/attributes"
            if icon: conf["icon"]=icon
            if device_class: conf["device_class"]=device_class
            if domain=="binary_sensor": conf.update(payload_on="ON",payload_off="OFF")
            payload=json.dumps(conf,ensure_ascii=False,sort_keys=True)
            dt=prefix+"/"+domain+"/"+DEVICE_ID+"/"+key+"/config"
            if cfg.get("discovery",True) and announced.get(dt)!=payload:
                publish(c,dt,payload); announced[dt]=payload
            if attrs is not None: publish(c,topic+"/attributes",json.dumps(attrs,ensure_ascii=False))
            if value is not None: publish(c,topic+"/state",str(value))
            publish(c,topic+"/availability","online" if value is not None else "offline")
        previous_keys=set()
        while not STOP.is_set() and CFG.read_bytes()==raw:
            if not ready.is_set():
                announced.clear()
                if not ready.wait(10): raise RuntimeError("MQTT disconnected")
            d=collect(); errors=d["errors"]; clients=d["clients"]; relays=d["relay_sessions"]
            valid=not any("database" in e or "hbbs" in e for e in errors.values())
            current_keys=set()
            # Discovery metadata is self-reported. Limit retained personal metadata.
            for x in clients:
                if x.get("discovery"):
                    x["discovery"]={k:v for k,v in x["discovery"].items() if k not in ("username","mac")}
            publish(c,base+"/status",json.dumps(d,ensure_ascii=False))
            entity("sensor","known_clients","Bekannte Clients",len(clients) if not any("database" in e for e in errors.values()) else None,icon="mdi:devices")
            entity("sensor","online_clients","Erreichbare Clients",sum(x["online"] is True for x in clients) if valid else None,icon="mdi:lan-connect")
            entity("sensor","active_relays","Aktive Relay-Sitzungen",len(relays) if d["relay_count_complete"] else None,icon="mdi:swap-horizontal")
            entity("binary_sensor","relay_active","Relay aktiv","ON" if relays else "OFF" if d["relay_count_complete"] else None,device_class="connectivity")
            entity("binary_sensor","monitor_ok","Monitor Datenquellen", "OFF" if errors else "ON",device_class="connectivity")
            by_id={s["id"]:s for s in d["servers"]}
            for src in d["servers"]:
                sid=src["id"]
                prefixkey="server_"+sid+"_"
                for suffix,label in (("known_clients","Bekannte Clients"),("online_clients","Erreichbare Clients"),("active_relays","Aktive Relays")):
                    key=prefixkey+suffix; current_keys.add(key)
                    entity("sensor",key,src["name"]+" · "+label,src.get(suffix) if src["enabled"] else None,source=src)
            for x in clients:
                sid=x["server_id"]
                # Preserve the existing identity for the legacy single-server installation.
                key=("client_" if sid in ("local","legacy") else "server_"+sid+"_client_")+hashlib.sha256(x["id"].encode()).hexdigest()[:12]
                current_keys.add(key); state=x["online"]
                entity("binary_sensor",key,x["name"]+" erreichbar",("ON" if state else "OFF") if state is not None else None,attrs=x,device_class="connectivity",source=by_id[sid])
            for key in previous_keys-current_keys:
                publish(c,base+"/entities/"+key+"/availability","offline")
            previous_keys=current_keys
            publish(c,availability,"online")
            write_status(state="connected",detail="Daten gesendet",updated=d["updated"],errors=errors)
            STOP.wait(cfg["interval"])
    finally:
        if started:
            if ready.is_set():
                try: publish(c,availability,"offline")
                except Exception: pass
            c.disconnect(); c.loop_stop()
while not STOP.is_set():
    try:
        raw=CFG.read_bytes(); cfg=json.loads(raw)
        if not cfg.get("enabled"):
            write_status(state="disabled",detail="MQTT deaktiviert")
            STOP.wait(2); continue
        write_status(state="connecting",detail="Verbindung wird aufgebaut")
        run_config(cfg,raw)
    except Exception as e:
        write_status(state="error",detail=type(e).__name__+": "+str(e))
        STOP.wait(5)
