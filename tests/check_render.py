"""Verify a deployed WaterLink URL. Only run against your own demo instance."""
import argparse
import datetime
import getpass
import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Your own Render HTTPS URL")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    parts = urlsplit(base)
    if parts.scheme != "https" or parts.path or parts.query or parts.fragment or parts.username or not parts.hostname:
        parser.error("Use the HTTPS origin only, e.g. https://your-service.onrender.com")
    def req(path, method="GET", data=None, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        query = urllib.request.Request(base+path, method=method, headers=headers,
            data=json.dumps(data).encode() if data is not None else None)
        try:
            with urllib.request.urlopen(query, timeout=90) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, None
    code, health = req("/api/health")
    assert code == 200 and health["mode"] == "cloud" and health["storage"] == "PostgreSQL", "Cloud database health check failed"
    print("PASS: PostgreSQL health")
    code, initial = req("/api/points")
    assert code == 200
    print("PASS: public records", initial["count"])
    record = {"name":"Render deployment test", "area":"Gaza", "location":"Illustrative test zone",
              "date":datetime.date.today().isoformat(), "time":"09:00", "kind":"Water truck",
              "status":"Scheduled", "litres":6000, "notes":"Synthetic test only."}
    assert req("/api/points", "POST", record)[0] == 401
    print("PASS: unauthorized writes blocked")
    password = getpass.getpass("Admin password: ")
    code, login = req("/api/login", "POST", {"password":password})
    del password
    assert code == 200, "Login failed"
    token = login["token"]
    item_id = None
    try:
        code, created = req("/api/points", "POST", record, token)
        assert code == 201, "Create failed"
        item_id = created["id"]
        path = "/api/points/"+item_id
        assert req(path)[0] == 200
        record.update(status="Available", litres=4500)
        assert req(path, "PUT", record, token)[0] == 200
        assert req(path)[1]["litres"] == 4500
        print("PASS: cloud create, read, update")
    finally:
        if item_id:
            code, _ = req("/api/points/"+item_id, "DELETE", token=token)
            if code != 200:
                print("WARNING: remove test record manually:", item_id)
    assert item_id and req("/api/points/"+item_id)[0] == 404, "Delete failed"
    print("PASS: cloud delete")
    print("Cloud smoke test passed. Verify mobile, offline, and persistence across redeploy separately.")

if __name__ == "__main__":
    main()
