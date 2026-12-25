"""Integration tests against actual local HTTP API. Run: python -m unittest discover -s tests -v"""
import copy, json, os, pathlib, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request
ROOT=pathlib.Path(__file__).resolve().parents[1]
PORT="8765"; URL="http://127.0.0.1:"+PORT
class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        env={**os.environ,"PORT":PORT,"WATERLINK_DB":str(pathlib.Path(cls.temp.name)/"test.sqlite3"),"WATERLINK_DEMO_PASSWORD":"test-only-strong-password"}
        [env.pop(k, None) for k in ("DATABASE_URL","WATERLINK_ENV","SESSION_SECRET","ADMIN_PASSWORD")]
        cls.proc=subprocess.Popen([sys.executable,str(ROOT/"run_local.py")],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                urllib.request.urlopen(URL+"/api/health",timeout=1).close();break
            except Exception: time.sleep(.1)
        else: raise RuntimeError("Server did not start")
    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate();cls.proc.wait();cls.temp.cleanup()
    def req(self,path,method="GET",data=None,token=None):
        headers={"Content-Type":"application/json"}
        if token: headers["Authorization"]="Bearer "+token
        req=urllib.request.Request(URL+path,data=json.dumps(data).encode() if data is not None else None,headers=headers,method=method)
        try:
            with urllib.request.urlopen(req,timeout=5) as r: return r.status,json.load(r)
        except urllib.error.HTTPError as e: return e.code,json.load(e)
    def login(self):
        code,d=self.req("/api/login","POST",{"password":"test-only-strong-password"});self.assertEqual(code,200);return d["token"]
    def record(self):
        return {"name":"Integration demo","area":"Gaza","location":"Illustrative Z","date":"2026-12-22","time":"09:00","kind":"Water truck","litres":6000,"status":"Scheduled","notes":"Test only"}
    def test_01_read_sixty(self):
        code,d=self.req("/api/points");self.assertEqual(code,200);self.assertEqual(d["count"],60);self.assertEqual(len({r["id"] for r in d["items"]}),60)
        self.assertEqual(self.req("/api/points/WL-001")[0],200)
    def test_02_bad_password(self): self.assertEqual(self.req("/api/login","POST",{"password":"wrong"})[0],401)
    def test_03_public_write_denied(self):
        for method,path in [("POST","/api/points"),("PUT","/api/points/WL-001"),("DELETE","/api/points/WL-001")]:
            self.assertEqual(self.req(path,method,self.record())[0],401)
    def test_04_crud_lifecycle(self):
        t=self.login();code,r=self.req("/api/points","POST",self.record(),t);self.assertEqual(code,201);id=r["id"]
        self.assertEqual(self.req("/api/points/"+id)[1]["name"],"Integration demo")
        r["status"]="Available";r["litres"]=4500
        self.assertEqual(self.req("/api/points/"+id,"PUT",r,t)[0],200)
        self.assertEqual(self.req("/api/points/"+id)[1]["litres"],4500)
        self.assertEqual(self.req("/api/points/"+id,"DELETE",None,t)[0],200)
        self.assertEqual(self.req("/api/points/"+id)[0],404)
        self.assertEqual(self.req("/api/points")[1]["count"],60)
    def test_05_invalid_volume(self):
        r=self.record();r["litres"]=-1
        self.assertEqual(self.req("/api/points","POST",r,self.login())[0],400)
    def test_06_invalid_date(self):
        r=self.record();r["date"]="2026-02-30"
        self.assertEqual(self.req("/api/points","POST",r,self.login())[0],400)
    def test_07_tampered_token(self):
        token=self.login();token=token[:-1]+("0" if token[-1]!="0" else "1")
        self.assertEqual(self.req("/api/points","POST",self.record(),token)[0],401)
    def test_08_missing_record(self):
        t=self.login()
        self.assertEqual(self.req("/api/points/nonexistent")[0],404)
        self.assertEqual(self.req("/api/points/nonexistent","PUT",self.record(),t)[0],404)
        self.assertEqual(self.req("/api/points/nonexistent","DELETE",None,t)[0],404)
    def test_09_static_security(self):
        with urllib.request.urlopen(URL) as r:
            self.assertEqual(r.status,200);self.assertIn("default-src 'self'",r.headers["Content-Security-Policy"])
            self.assertIn("WaterLink",r.read().decode())
    def test_10_health(self): self.assertEqual(self.req("/api/health")[1]["storage"],"SQLite")
