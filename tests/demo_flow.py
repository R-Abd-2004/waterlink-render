"""Run a complete real HTTP demonstration against an isolated local server."""
import json, os, pathlib, subprocess, sys, tempfile, time, urllib.request, urllib.error
ROOT=pathlib.Path(__file__).resolve().parents[1]
PORT="8766";URL="http://127.0.0.1:"+PORT
def req(path, method="GET", data=None, token=None):
    h={"Content-Type":"application/json"}
    if token:h["Authorization"]="Bearer "+token
    r=urllib.request.Request(URL+path, method=method,headers=h,data=json.dumps(data).encode() if data is not None else None)
    try:
        with urllib.request.urlopen(r,timeout=5) as f:
            raw=f.read();return f.status, json.loads(raw) if f.headers["Content-Type"].startswith("application/json") else raw
    except urllib.error.HTTPError as e:return e.code,json.load(e)
def main():
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        env={**os.environ,"WATERLINK_DB":str(pathlib.Path(temp)/"demo.sqlite3"),"PORT":PORT,"WATERLINK_DEMO_PASSWORD":"WaterLink-demo-2026"}
        [env.pop(k, None) for k in ("DATABASE_URL","WATERLINK_ENV","SESSION_SECRET","ADMIN_PASSWORD")]
        proc=subprocess.Popen([sys.executable,str(ROOT/"run_local.py")],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                try:req("/api/health");break
                except Exception:time.sleep(.1)
            else:raise RuntimeError("Local server unavailable")
            steps=[]
            def add(label,path,method="GET",data=None,token=None):
                status,body=req(path,method,data,token)
                safe=body
                if "token" in body:safe={"token":"[redacted]","expiresIn":body["expiresIn"]}
                if "items" in body:safe={"count":body["count"],"firstItems":body["items"][:2],"sample":body["sample"]}
                steps.append({"step":label,"request":method+" "+path,"status":status,"response":safe})
                print(f"{label}: {method} {path} → {status} {json.dumps(safe,ensure_ascii=False)}")
                return status,body
            _,initial=add("Read list","/api/points")
            record={"name":"Demo review point","area":"Gaza","location":"Illustrative demo zone X","date":"2026-12-22","time":"11:00","kind":"Water truck","litres":7000,"status":"Scheduled","notes":"Synthetic demonstration only."}
            add("Reject anonymous create","/api/points","POST",record)
            _,login=add("Sign in","/api/login","POST",{"password":"WaterLink-demo-2026"})
            token=login["token"]
            _,created=add("Create","/api/points","POST",record,token)
            id=created["id"]
            add("Read created record","/api/points/"+id)
            record.update(status="Available",litres=6500)
            add("Update","/api/points/"+id,"PUT",record,token)
            add("Read updated record","/api/points/"+id)
            add("Delete","/api/points/"+id,"DELETE",token=token)
            add("Confirm deleted","/api/points/"+id)
            _,last=add("Read final list","/api/points")
            assert initial["count"]==last["count"]==60
            with urllib.request.urlopen(URL+"/api/points") as f:list_bytes=len(f.read())
            shell_bytes=sum(len(req(x)[1]) for x in ("/","/app.js","/style.css","/sw.js"))
            report={"mode":"Local HTTP + SQLite","steps":steps,"list_payload_bytes":list_bytes,"shell_bytes":shell_bytes,"initial_data":initial["items"]}
            out=ROOT/"evidence"
            (out/"demo-results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
            print("Payload:",list_bytes,"bytes. Shell:",shell_bytes,"bytes.")
        finally:proc.terminate();proc.wait()
if __name__=="__main__":main()
