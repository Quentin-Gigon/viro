#!/usr/bin/env python3
"""Private Sihl Ride web app. Loopback, optionally behind owner-only Tailscale Serve."""

import argparse
import hmac
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import store

PUBLIC = Path(__file__).resolve().parents[1] / "studio"
TYPES = {
    ".html": "text/html",
    ".mjs": "text/javascript",
    ".js": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".webmanifest": "application/manifest+json",
    ".woff2": "font/woff2",
    ".json": "application/json",
    ".md": "text/plain",
    ".txt": "text/plain",
    ".webp": "image/webp",
    ".bin": "application/octet-stream",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".LICENSE": "text/plain",
}
MAX_BODY = 12_000_000


class Live:
    """One foreground ride per owner. No telemetry or button presses persisted here."""

    def __init__(self):
        self.lock = threading.Lock()
        self.last = 0
        self.value = None
        self.commands = []
        self.key = None
        self.counter = 0

    def expired(self):
        return not self.value or time.monotonic() - self.last > 9

    def read(self):
        with self.lock:
            return None if self.expired() else self.value

    def recorded(self, ride_id):
        # Finish may have been offline when the rider sent the close packet.
        with self.lock:
            if self.value and self.value["id"] == ride_id:
                self.value = self.key = None
                self.commands.clear()

    def pulse(self, data):
        with self.lock:
            if data.get("close"):
                if data.get("key") == self.key:
                    self.value = self.key = None
                    self.commands.clear()
                return {}
            value = data["value"]
            store.require(
                isinstance(value, dict) and len(json.dumps(value, allow_nan=False)) < 2800,
                "Invalid live screen",
            )
            store.require(
                isinstance(value.get("id"), str) and store.ID.fullmatch(value["id"]),
                "Invalid live ride ID",
            )
            store.require(type(value.get("demo")) is bool, "Missing demo flag")
            store.require(value.get("phase") in ("active", "waiting", "paused"), "Invalid ride phase")
            ack = store.num(data.get("ack", 0), 0, 10**12)
            if self.expired() or (self.value.get("demo") and not value["demo"]):
                self.key = secrets.token_urlsafe(24)
                self.commands.clear()
            elif data.get("key") != self.key or self.value["id"] != value["id"]:
                # A preview in a second tab must not hijack an ongoing trainer ride.
                return {"busy": True, "commands": []}
            self.last = time.monotonic()
            self.value = value
            self.commands = [c for c in self.commands if c["n"] > ack and self.last - c["time"] < 4]
            return dict(key=self.key, commands=self.commands)

    def press(self, data):
        with self.lock:
            store.require(not self.expired() and data.get("id") == self.value["id"], "Ride ended")
            store.require(data["action"] in ("up", "down", "pause", "ease"), "Invalid button")
            store.require(self.value["phase"] == "active", "Ride not active")
            if data["action"] == "pause":
                self.commands.clear()
            else:
                store.require(len(self.commands) < 4, "Wait for the rider screen")
            self.counter += 1
            self.commands.append(dict(n=self.counter, action=data["action"], time=time.monotonic()))
            return {"ok": True}


class Handler(BaseHTTPRequestHandler):
    timeout = 12

    def log_message(self, fmt, *args):
        if args and str(args[0]).startswith("code "):
            super().log_message(fmt, *args)

    def allowed(self, post=False):
        host = self.headers.get("Host", "").lower()
        local = host in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")
        remote = self.server.domain and host == self.server.domain
        if not local and not remote:
            return False
        if remote and not hmac.compare_digest(
            self.headers.get("Tailscale-User-Login", "").encode(), self.server.owner.encode()
        ):
            return False
        if local and (self.headers.get("X-Forwarded-For") or self.headers.get("Tailscale-User-Login")):
            return False
        site = self.headers.get("Sec-Fetch-Site")
        if self.decoded().startswith("/api/") and site not in ("same-origin", "none", None):
            return False
        if post:
            origin = ("https://" if remote else "http://") + host
            if (
                self.headers.get("Origin") != origin
                or self.headers.get("Content-Type", "").split(";")[0] != "application/json"
            ):
                return False
        return True

    def send_data(self, status, body, mime="application/json"):
        content = (
            body
            if isinstance(body, bytes)
            else json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        )
        self.send_response(status)
        self.send_header(
            "Content-Type",
            mime + ("; charset=utf-8" if mime.startswith("text/") or mime == "application/json" else ""),
        )
        self.send_header("Content-Length", str(len(content)))
        self.send_header(
            "Cache-Control",
            "no-store" if self.decoded().startswith("/api/") or status != 200 else "no-cache",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Permissions-Policy", "bluetooth=(self), camera=(), microphone=(), geolocation=()"
        )
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)

    def decoded(self):
        return unquote(urlsplit(self.path).path)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.allowed():
            return self.send_data(
                403, {"error": "Open Sihl from the owner's device on Tailscale or localhost."}
            )
        path = self.decoded()
        if path == "/api/agenda":
            return self.send_data(
                200,
                {
                    **store.agenda(),
                    "linked": self.server.linked,
                    "defaults": self.server.defaults,
                    "remoteBase": "https://" + self.server.domain if self.server.domain else None,
                },
            )
        if path == "/api/live":
            return self.send_data(200, self.server.live.read())
        if path.startswith("/api/ride/"):
            ride = store.get_ride(path[10:])
            if ride:
                return self.send_data(200, ride)
        if path == "/api/health":
            return self.send_data(200, {"app": "Sihl Ride", "ok": True})
        if path in ("/", "/remote", "/ride"):
            path = "/index.html"
        if (
            "\x00" in path
            or ".." in path
            or "\\" in path
            or any(x.startswith(".") for x in path.split("/"))
        ):
            return self.send_data(404, {"error": "Not found"})
        file = (PUBLIC / path.lstrip("/")).resolve()
        if PUBLIC in file.parents and file.is_file() and file.suffix in TYPES:
            return self.send_data(200, file.read_bytes(), TYPES[file.suffix])
        return self.send_data(404, {"error": "Not found"})

    def do_POST(self):
        if not self.allowed(post=True):
            return self.send_data(403, {"error": "Same-origin JSON required"})
        try:
            n = int(self.headers.get("Content-Length", -1))
            if not 0 < n <= (MAX_BODY if self.path == "/api/ride" else 8192):
                return self.send_data(413, {"error": "Invalid body length"})
            data = json.loads(self.rfile.read(n))
            store.require(isinstance(data, dict), "Expected JSON object")
            if self.path == "/api/ride":
                result = store.save_ride(data)
                self.server.live.recorded(result["id"])
            elif self.path == "/api/feedback":
                result = store.annotate(data["id"], data)
            elif self.path == "/api/live":
                result = self.server.live.pulse(data)
            elif self.path == "/api/press":
                result = self.server.live.press(data)
            else:
                return self.send_data(404, {"error": "Not found"})
        except (TypeError, KeyError, AttributeError, OverflowError, RecursionError, UnicodeError):
            return self.send_data(400, {"error": "Malformed ride"})
        except ValueError as error:
            return self.send_data(400, {"error": str(error)[:120]})
        return self.send_data(200, result)


def make_server(port, domain="", owner="", linked=False, defaults=None):
    if bool(domain) != bool(owner):
        raise ValueError("Both tailnet hostname with port and owner login are required.")
    store.initialize()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.domain, server.owner, server.linked = domain.lower(), owner, linked
    server.defaults = {
        k: v for k, v in (defaults or {}).items() if k in ("ftp", "kg") and type(v) in (int, float)
    }
    server.live = Live()
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--config", type=Path, help="Private JSON containing domain, owner, linked")
    args = parser.parse_args()
    config = json.loads(args.config.expanduser().read_text()) if args.config else {}
    with make_server(args.port, **config) as server:
        print(f"Sihl Ride at http://localhost:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
