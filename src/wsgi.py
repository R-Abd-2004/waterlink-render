"""WSGI entry point for Gunicorn on Render, also testable without dependencies."""
from http import HTTPStatus
from .app import store, safe_route, response

# Fail the deployment if database setup fails; never fall back to SQLite in cloud.
store.seed()

def application(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "/")
    headers = {key[5:].replace("_", "-").lower(): value
               for key, value in environ.items() if key.startswith("HTTP_")}
    try:
        size = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        size = -1
    if not 0 <= size <= 8192:
        code, out_headers, body = response(413 if size > 8192 else 400,
                                          {"error": "Invalid request size."})
    else:
        try:
            raw = environ["wsgi.input"].read(size).decode("utf-8") if size else ""
        except UnicodeError:
            code, out_headers, body = response(400, {"error": "Invalid UTF-8."})
        else:
            code, out_headers, body = safe_route(method, path, headers, raw)
    output = body.encode("utf-8")
    out_headers["Content-Length"] = str(len(output))
    start_response(f"{code} {HTTPStatus(code).phrase}", list(out_headers.items()))
    return [output]
