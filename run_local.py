"""Launch the local demonstration with Python's standard library."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit
import os, sys
sys.path.insert(0,os.path.join(os.path.dirname(__file__),"src"))
from app import store,safe_route,CLOUD
if CLOUD: raise SystemExit("Unset DATABASE_URL and WATERLINK_ENV for local mode.")
store.seed()
class Handler(BaseHTTPRequestHandler):
    def handle_request(self):
        size=int(self.headers.get("Content-Length",0))
        if size>8192:
            self.send_error(413); return
        body=self.rfile.read(size).decode("utf-8",errors="replace") if size else ""
        code,headers,output=safe_route(self.command,urlsplit(self.path).path,dict(self.headers.items()),body)
        b=output.encode("utf-8")
        self.send_response(code)
        for k,v in headers.items(): self.send_header(k,v)
        self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
    do_GET=do_POST=do_PUT=do_DELETE=handle_request
if __name__=="__main__":
    port=int(os.getenv("PORT","8000"))
    print(f"WaterLink local demonstration: http://127.0.0.1:{port}",flush=True)
    ThreadingHTTPServer(("127.0.0.1",port),Handler).serve_forever()
