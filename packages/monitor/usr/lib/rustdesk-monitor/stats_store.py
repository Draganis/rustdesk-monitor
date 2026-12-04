"""Persistent, bounded sampling. Unknown is never counted as offline."""
import csv, io, json, sqlite3, time
from pathlib import Path
from datetime import datetime, timezone
from config import STATE, CFG
DB=STATE/"history.sqlite3"
RETENTION=max(1,min(365,int(CFG.get("history_retention_days",90))))
GAP=150
RANGES={"1h":3600,"24h":86400,"7d":604800,"30d":2592000}
SCHEMA="""
CREATE TABLE IF NOT EXISTS server_samples(
 server_id TEXT NOT NULL, ts INTEGER NOT NULL, name TEXT NOT NULL,
 known_clients INTEGER, online_clients INTEGER, active_relays INTEGER,
 relay_kbps INTEGER, PRIMARY KEY(server_id,ts));
CREATE INDEX IF NOT EXISTS server_samples_ts ON server_samples(ts);
CREATE TABLE IF NOT EXISTS client_samples(
 server_id TEXT NOT NULL, client_id TEXT NOT NULL, ts INTEGER NOT NULL,
 name TEXT NOT NULL, online INTEGER CHECK(online IN(0,1)),
 PRIMARY KEY(server_id,client_id,ts));
CREATE INDEX IF NOT EXISTS client_samples_ts ON client_samples(ts);
CREATE TABLE IF NOT EXISTS relay_sessions(
 server_id TEXT NOT NULL, session_id TEXT NOT NULL, started INTEGER NOT NULL,
 ended INTEGER NOT NULL, server_name TEXT NOT NULL, endpoint_a TEXT, endpoint_b TEXT,
 PRIMARY KEY(server_id,session_id,started));
CREATE INDEX IF NOT EXISTS relay_sessions_ended ON relay_sessions(ended);
"""
def connect():
    c=sqlite3.connect(DB,timeout=10)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA busy_timeout=10000")
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    c.executescript(SCHEMA)
    return c
def epoch(v):
    try:
        # RustDesk uses ISO timestamps with a space before UTC offset.
        return int(datetime.fromisoformat(v.strip().replace("Z","+00:00")).timestamp())
    except (ValueError,TypeError,AttributeError): return None
def ep(v):
    return json.dumps(v,ensure_ascii=False) if v is not None else None
def record(d,ts=None):
    ts=int(time.time()) if ts is None else int(ts)
    cutoff=ts-RETENTION*86400
    with connect() as c:
        enabled={s["id"]:s for s in d["servers"] if s["enabled"]}
        for sid,s in enabled.items():
            c.execute("INSERT OR REPLACE INTO server_samples VALUES(?,?,?,?,?,?,?)",(sid,ts,s["name"],s.get("known_clients"),s.get("online_clients"),s.get("active_relays"),s.get("relay_kbps")))
        for x in d["clients"]:
            sid=x["server_id"]
            if sid not in enabled: continue
            v=x.get("online")
            c.execute("INSERT OR REPLACE INTO client_samples VALUES(?,?,?,?,?)",(sid,x["id"],ts,x.get("name",x["id"]),int(v) if isinstance(v,bool) else None))
        for x in d["relay_history"]:
            sid=x["server_id"]; start=epoch(x.get("started")); end=epoch(x.get("ended"))
            if start is None or end is None or start>end or end<cutoff or end>ts+60: continue
            c.execute("INSERT OR IGNORE INTO relay_sessions VALUES(?,?,?,?,?,?,?)",(sid,x["session"],start,end,x["server_name"],ep(x.get("a")),ep(x.get("b"))))
        for table,col in (("server_samples","ts"),("client_samples","ts"),("relay_sessions","ended")):
            c.execute("DELETE FROM "+table+" WHERE "+col+"<?",(cutoff,))
    c.close()
def iso(ts):
    return datetime.fromtimestamp(ts,timezone.utc).isoformat()
def query(window="24h",sid="",now=None):
    if window not in RANGES: raise ValueError("Zeitraum ungültig")
    now=int(time.time()) if now is None else int(now)
    start=now-RANGES[window]
    width={"1h":60,"24h":300,"7d":1800,"30d":7200}[window]
    with connect() as c:
        servers=[dict(r) for r in c.execute("SELECT server_id,name FROM server_samples s WHERE ts=(SELECT max(ts) FROM server_samples WHERE server_id=s.server_id) ORDER BY server_id")]
        if not sid and servers: sid=servers[0]["server_id"]
        buckets=[dict(r) for r in c.execute("""SELECT (ts / ?) * ? AS ts, count(*) AS samples,
        avg(known_clients) AS known_clients, avg(online_clients) AS online_clients,
        avg(active_relays) AS active_relays, avg(relay_kbps) AS relay_kbps,
        max(relay_kbps) AS peak_kbps, count(online_clients) AS online_samples,
        count(active_relays) AS relay_samples,count(relay_kbps) AS bandwidth_samples
        FROM server_samples WHERE server_id=? AND ts>=? AND ts<=? GROUP BY 1 ORDER BY 1""",(width,width,sid,start,now))]
        # Count only intervals bounded by two equal, known observations.
        # Missing samples, transitions, downtime and out-of-window time stay unknown.
        clients=[dict(r) for r in c.execute("""WITH ordered AS (
          SELECT client_id,name,ts,online,lead(ts) OVER w AS nxt,lead(online) OVER w AS next_state,
          row_number() OVER(PARTITION BY client_id ORDER BY ts DESC) AS lastrow
          FROM client_samples WHERE server_id=? AND ts>=? AND ts<=?
          WINDOW w AS (PARTITION BY client_id ORDER BY ts)
        ), spans AS (
          SELECT *,CASE WHEN nxt-ts BETWEEN 1 AND ? AND online=next_state
           THEN max(0,min(nxt,?)-max(ts,?)) ELSE 0 END AS duration FROM ordered
        )
        SELECT client_id,max(CASE WHEN lastrow=1 THEN name END) AS name,
          sum(CASE WHEN online=1 THEN duration ELSE 0 END) AS online_seconds,
          sum(CASE WHEN online=0 THEN duration ELSE 0 END) AS offline_seconds,
          count(*) AS samples,max(ts) AS last_seen
        FROM spans GROUP BY client_id HAVING max(ts)>=? ORDER BY name,client_id""",(sid,start-GAP,now,GAP,now,start,start))]
        for x in clients:
            known=x["online_seconds"]+x["offline_seconds"]
            x["unknown_seconds"]=max(0,now-start-known)
            x["availability_pct"]=round(100*x["online_seconds"]/known,2) if known else None
            x["coverage_pct"]=round(100*known/(now-start),2)
        session_count=c.execute("SELECT count(*) FROM relay_sessions WHERE server_id=? AND ended>=? AND ended<=?",(sid,start,now)).fetchone()[0]
        sessions=[dict(r) for r in c.execute("SELECT session_id,started,ended,ended-started AS duration_seconds,endpoint_a,endpoint_b FROM relay_sessions WHERE server_id=? AND ended>=? AND ended<=? ORDER BY ended DESC LIMIT 10000",(sid,start,now))]
    c.close()
    return {"server_id":sid,"servers":servers,"window":window,"from":start,"to":now,"bucket_seconds":width,"retention_days":RETENTION,"buckets":buckets,"clients":clients,"sessions":sessions,"session_count":session_count,"session_limit":10000}
def csv_bytes(d,kind):
    fields={
      "clients":["client_id","name","online_seconds","offline_seconds","unknown_seconds","availability_pct","coverage_pct","samples","last_seen"],
      "sessions":["session_id","started","ended","duration_seconds","endpoint_a","endpoint_b"],
      "buckets":["ts","samples","known_clients","online_clients","active_relays","relay_kbps","peak_kbps","online_samples","relay_samples","bandwidth_samples"]}
    if kind not in fields: raise ValueError("Exporttyp ungültig")
    out=io.StringIO(newline="")
    writer=csv.writer(out); writer.writerow(["server_id"]+fields[kind])
    def safe(v):
        if isinstance(v,str) and (v.lstrip().startswith(("=","+","-","@")) or v.startswith(("\t","\r","\n"))): return "'"+v
        return v
    for row in d[kind]:
        writer.writerow([safe(d["server_id"])]+[safe(iso(row[k])) if k in ("ts","started","ended","last_seen") and row[k] is not None else safe(row[k]) for k in fields[kind]])
    return out.getvalue().encode("utf-8-sig")
if __name__=="__main__":
    import sys
    if len(sys.argv)>1 and sys.argv[1]=="initialize":
        connect().close()
    else:
        import server
        d=server.collect(history_full=True); record(d)
        print("History: %d servers, %d clients, %d observed closed sessions"%(len(d["servers"]),len(d["clients"]),len(d["relay_history"])),flush=True)
