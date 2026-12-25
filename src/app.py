"""WaterLink: shared local/Render REST handler. Python 3.11+, original project code."""
import datetime as dt, hashlib, hmac, json, os, re, secrets, sqlite3, time, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
AREAS = ["North Gaza", "Gaza", "Deir al-Balah", "Khan Younis", "Rafah"]
STATUSES = ["Scheduled", "Available", "Delayed", "Completed", "Cancelled"]
KINDS = ["Water truck", "Water tank"]
FIELDS = ("name","area","location","date","time","kind","litres","status","notes")
DATABASE_URL = os.getenv("DATABASE_URL", "")
CLOUD = os.getenv("WATERLINK_ENV") == "render" or bool(DATABASE_URL)
DB = os.getenv("WATERLINK_DB", str(HERE.parent / "waterlink.sqlite3"))
if CLOUD:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is required for cloud mode.")
    password = os.getenv("ADMIN_PASSWORD", "")
    SECRET = os.getenv("SESSION_SECRET", "")
    if not 16 <= len(password) <= 200 or len(SECRET) < 32:
        raise RuntimeError("Set ADMIN_PASSWORD (16–200 chars) and SESSION_SECRET (32+ chars).")
else:
    password = os.getenv("WATERLINK_DEMO_PASSWORD", "WaterLink-demo-2026")
    SECRET = os.getenv("SESSION_SECRET") or secrets.token_hex(32)
salt = secrets.token_hex(16)
ADMIN_HASH = salt + ":" + hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 240000).hex()
del password

def now(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
def sample_records():
    # Synthetic zones and point codes; no addresses or real distribution schedules.
    day = dt.date.today()
    rows = []
    for i in range(60):
        area = AREAS[i % 5]
        n = i // 5 + 1
        status = STATUSES[[0,1,0,2,1,3,0,1,4,0,2,3][i//5]]
        rows.append(dict(id=f"WL-{i+1:03}", name=f"Demo Point {area.split()[0]} {n:02}",
            area=area, location=f"Illustrative zone {chr(65+i%5)}-{n:02}",
            date=(day+dt.timedelta(days=(i//5)%4)).isoformat(), time=f"{8+(i//5)%7:02}:{'30' if i%2 else '00'}",
            kind=KINDS[i%2], litres=3000 + (i*750)%9000, status=status,
            notes="Synthetic schedule — confirm with operator." if status in ("Scheduled","Delayed") else "Demonstration record only.", updatedAt=now()))
    return rows

class SQLite:
    def conn(self):
        c=sqlite3.connect(DB, timeout=10)
        c.execute("CREATE TABLE IF NOT EXISTS points (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        c.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY)")
        return c
    def seed(self):
        with self.conn() as c:
            if not c.execute("SELECT 1 FROM metadata WHERE key='seeded'").fetchone():
                c.executemany("INSERT OR IGNORE INTO points VALUES (?,?)", [(r['id'],json.dumps(r)) for r in sample_records()])
                c.execute("INSERT OR IGNORE INTO metadata VALUES ('seeded')")
    def health(self):
        with self.conn() as c: c.execute("SELECT 1 FROM points LIMIT 1")
    def list(self):
        with self.conn() as c: return [json.loads(x[0]) for x in c.execute("SELECT data FROM points")]
    def get(self,id):
        with self.conn() as c:
            r=c.execute("SELECT data FROM points WHERE id=?", (id,)).fetchone()
            return json.loads(r[0]) if r else None
    def put(self,r,create=False):
        with self.conn() as c:
            if create:
                try: c.execute("INSERT INTO points VALUES (?,?)",(r['id'],json.dumps(r))); return True
                except sqlite3.IntegrityError: return False
            return c.execute("UPDATE points SET data=? WHERE id=?",(json.dumps(r),r['id'])).rowcount==1
    def delete(self,id):
        with self.conn() as c: return c.execute("DELETE FROM points WHERE id=?",(id,)).rowcount==1

class Postgres:
    """Managed database adapter; each operation has its own transaction."""
    def __init__(self):
        import psycopg
        from psycopg.types.json import Jsonb
        self.connect = psycopg.connect
        self.jsonb = Jsonb

    def conn(self):
        return self.connect(DATABASE_URL, connect_timeout=5)

    def seed(self):
        # Serialize first startup across concurrent workers. One transaction
        # creates the schema, seeds it and writes the marker (or rolls back).
        with self.conn() as c:
            c.execute("SELECT pg_advisory_xact_lock(618873203)")
            c.execute("CREATE TABLE IF NOT EXISTS points (id TEXT PRIMARY KEY, data JSONB NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY)")
            if not c.execute("SELECT 1 FROM metadata WHERE key='seeded'").fetchone():
                if not c.execute("SELECT 1 FROM points LIMIT 1").fetchone():
                    with c.cursor() as cur:
                        cur.executemany("INSERT INTO points (id, data) VALUES (%s, %s)", [(r["id"], self.jsonb(r)) for r in sample_records()])
                c.execute("INSERT INTO metadata (key) VALUES ('seeded')")

    def health(self):
        with self.conn() as c:
            c.execute("SELECT 1 FROM points LIMIT 1")

    def list(self):
        with self.conn() as c:
            return [row[0] for row in c.execute("SELECT data FROM points")]

    def get(self, id):
        with self.conn() as c:
            row = c.execute("SELECT data FROM points WHERE id=%s", (id,)).fetchone()
            return row[0] if row else None

    def put(self, r, create=False):
        with self.conn() as c:
            if create:
                return c.execute("INSERT INTO points (id, data) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING", (r["id"], self.jsonb(r))).rowcount == 1
            return c.execute("UPDATE points SET data=%s WHERE id=%s", (self.jsonb(r), r["id"])).rowcount == 1

    def delete(self, id):
        with self.conn() as c:
            return c.execute("DELETE FROM points WHERE id=%s", (id,)).rowcount == 1

store = Postgres() if CLOUD else SQLite()
def auth(password):
    if not isinstance(password,str) or len(password)>200: return False
    salt,digest=ADMIN_HASH.split(":")
    actual=hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),240000).hex()
    return hmac.compare_digest(actual,digest)
def sign(payload): return hmac.new(SECRET.encode(),payload.encode(),hashlib.sha256).hexdigest()
def issue():
    payload=f"{int(time.time())+3600}.{secrets.token_hex(12)}"
    return payload+"."+sign(payload)
def authorized(headers):
    try:
        scheme, token = headers.get("authorization","").split(" ",1)
        payload, signature=token.rsplit(".",1)
        expires=int(payload.split(".")[0])
        return scheme=="Bearer" and time.time()<expires and hmac.compare_digest(sign(payload),signature)
    except (ValueError, TypeError): return False

def validate(data):
    if not isinstance(data,dict): raise ValueError("Expected a JSON object.")
    r={}
    for f in ("name","location","notes"):
        s=data.get(f,"")
        if not isinstance(s,str) or len(s.strip())> (180 if f=="notes" else 80) or (f!="notes" and not s.strip()):
            raise ValueError(f"Invalid {f}.")
        r[f]=s.strip()
    for f,opts in (("area",AREAS),("kind",KINDS),("status",STATUSES)):
        if data.get(f) not in opts: raise ValueError(f"Invalid {f}.")
        r[f]=data[f]
    try:
        if not isinstance(data["date"],str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",data["date"]): raise ValueError()
        dt.date.fromisoformat(data["date"])
        if not isinstance(data["time"],str) or not re.fullmatch(r"\d{2}:\d{2}",data["time"]): raise ValueError()
        dt.time.fromisoformat(data["time"])
        r.update(date=data["date"],time=data["time"])
        if type(data["litres"]) is not int or not 1<=data["litres"]<=100000: raise ValueError()
        r["litres"]=data["litres"]
    except (ValueError,KeyError,TypeError): raise ValueError("Use a valid date, HH:MM time and capacity (1–100,000 L).")
    return r

SECURITY={"X-Content-Type-Options":"nosniff","X-Frame-Options":"DENY","Referrer-Policy":"no-referrer",
    "Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "Permissions-Policy":"geolocation=(), camera=(), microphone=()"}
def response(code,body,ctype="application/json; charset=utf-8",cache="no-store"):
    headers={**SECURITY,"Content-Type":ctype,"Cache-Control":cache}
    if CLOUD: headers["Strict-Transport-Security"]="max-age=31536000"
    if ctype.startswith("application/json"): body=json.dumps(body,ensure_ascii=False,separators=(",",":"))
    return code,headers,body

def route(method,path,headers,raw):
    headers={k.lower():v for k,v in headers.items()}
    static={"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","application/javascript; charset=utf-8"),"/style.css":("style.css","text/css; charset=utf-8"),"/sw.js":("sw.js","application/javascript; charset=utf-8")}
    if method=="GET" and path in static:
        f,typ=static[path]
        return response(200,(HERE/"static"/f).read_text(encoding="utf-8"),typ,"no-cache")
    if path=="/api/health" and method=="GET":
        store.health()
        return response(200,{"status":"ok","storage":"PostgreSQL" if CLOUD else "SQLite","mode":"cloud" if CLOUD else "local"})
    if len(raw)>8192: return response(413,{"error":"Request too large."})
    if path=="/api/login" and method=="POST":
        try: data=json.loads(raw)
        except (ValueError,TypeError): return response(400,{"error":"Malformed JSON."})
        if not isinstance(data,dict) or not auth(data.get("password")): return response(401,{"error":"Invalid credentials."})
        return response(200,{"token":issue(),"expiresIn":3600})
    m=re.fullmatch(r"/api/points(?:/([A-Za-z0-9-]{1,64}))?",path)
    if not m: return response(404,{"error":"Not found."})
    id=m.group(1)
    if method=="GET":
        if id:
            r=store.get(id)
            return response(200,r) if r else response(404,{"error":"Point not found."})
        rows=sorted(store.list(),key=lambda r:(r["date"],r["time"],r["id"]))
        return response(200,{"count":len(rows),"items":rows,"retrievedAt":now(),"sample":True})
    if (method=="POST" and id is None) or (method in ("PUT","DELETE") and id):
        if not authorized(headers): return response(401,{"error":"Administrator sign-in required."})
        if method=="DELETE":
            return response(200,{"deleted":id}) if store.delete(id) else response(404,{"error":"Point not found."})
        try: r=validate(json.loads(raw))
        except (ValueError,TypeError) as e: return response(400,{"error":str(e)})
        r.update(id=id or "WL-"+uuid.uuid4().hex[:12].upper(),updatedAt=now())
        if store.put(r,create=(method=="POST")): return response(201 if method=="POST" else 200,r)
        return response(409 if method=="POST" else 404,{"error":"Conflict or missing point."})
    return response(405,{"error":"Method not allowed."})

def safe_route(method,path,headers,body):
    try: return route(method,path,headers,body)
    except Exception as e:
        print(json.dumps({"errorType":type(e).__name__,"method":method})) # never log payloads or tokens
        return response(500,{"error":"Service unavailable. Try again."})

