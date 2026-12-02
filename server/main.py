"""Serve the local dashboard and the JSON API used by both clients."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import argparse
import hmac
import json
import mimetypes
import os

from .workspace import RequestError, Workspace

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}


def handler_for(workspace, token="", *, local_only=False):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, body, kind):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def json(self, status, value):
            self.respond(status, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def read_body(self):
            if self.headers.get_content_type() != "application/json":
                raise RequestError(415, "Send a JSON request.")
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 4096:
                    raise ValueError()
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError()
                return body
            except ValueError as error:
                raise RequestError(400, "Send a valid JSON object.") from error

        def route(self, method):
            path = urlsplit(self.path).path
            try:
                if local_only:
                    port = self.server.server_port
                    host = self.headers.get("Host", "").lower()
                    if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                        raise RequestError(403, "Open Studio using its local address.")
                    origin = self.headers.get("Origin")
                    if (origin and origin != f"http://{host}") or self.headers.get("Sec-Fetch-Site") == "cross-site":
                        raise RequestError(403, "Open Studio directly to access local data.")
                if method == "GET" and path in ASSETS:
                    asset = ROOT / "web" / ASSETS[path]
                    self.respond(200, asset.read_bytes(), mimetypes.guess_type(str(asset))[0] or "text/plain")
                    return
                if path == "/api/health" and method == "GET":
                    self.json(200, {"mode": workspace.mode, "tokenRequired": bool(token)})
                    return
                credential = self.headers.get("Authorization", "").encode()
                if token and not hmac.compare_digest(credential, f"Bearer {token}".encode()):
                    raise RequestError(401, "Enter your workspace access token.")
                if method == "GET" and path == "/api/workspace":
                    self.json(200, {
                        "mode": workspace.mode,
                        "applications": workspace.applications(),
                        **workspace.dashboard(),
                    })
                elif method == "PATCH" and path.startswith("/api/applications/"):
                    body = self.read_body()
                    self.json(200, workspace.review(path.split("/")[-1], body.get("review")))
                elif method == "POST" and path == "/api/runs":
                    body = self.read_body()
                    self.json(202, workspace.start(
                        body.get("operation"), body.get("count", 50), body.get("confirmation"),
                        body.get("planId"), body.get("jobs"),
                    ))
                else:
                    raise RequestError(404, "This resource does not exist.")
            except RequestError as error:
                self.json(error.status, {"error": str(error)})

        def do_GET(self):
            self.route("GET")

        def do_POST(self):
            self.route("POST")

        def do_PATCH(self):
            self.route("PATCH")

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=int(os.environ.get("PORT", "8765")), type=int)
    options = parser.parse_args()
    token = os.environ.get("JOBSEARCH_STUDIO_TOKEN", "")
    jobsearch = os.environ.get("JOBSEARCH_ROOT")
    local_only = bool(jobsearch and not token)
    if local_only and options.host != "127.0.0.1":
        parser.error("Use 127.0.0.1 for a real workspace without a token.")
    workspace = Workspace(os.environ.get("JOBSEARCH_STUDIO_RUNTIME", ROOT / ".runtime"), jobsearch)
    handler = handler_for(workspace, token, local_only=local_only)
    with ThreadingHTTPServer((options.host, options.port), handler) as server:
        print(f"JobSearch Studio ({workspace.mode}) at http://{options.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
