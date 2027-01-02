#!/usr/bin/env python3
"""Private Viro web app. Loopback, optionally behind owner-only Tailscale Serve."""

import argparse
import hmac
import json
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

import store
from ai import OwnAI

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
STRAVA_TOKEN_URL = "https://www.strava.com/api/v3/oauth/token"
STRAVA_STATE = re.compile(r"[a-z0-9]{8,40}")
STRAVA_CODE = re.compile(r"[A-Za-z0-9_-]{10,200}")
STRAVA_SCOPE = "read,activity:write,activity:read_all"
STRAVA_WORD = re.compile(r"[^A-Za-z0-9 _:.,'()/-]+")


def strava_keys(section):
    """The Strava API app from the private config's "strava" section, or None."""
    if not isinstance(section, dict):
        return None
    client_id, secret = str(section.get("client_id", "")).strip(), section.get("client_secret")
    if not re.fullmatch(r"[0-9]{1,12}", client_id) or not isinstance(secret, str):
        return None
    if not re.fullmatch(r"[A-Za-z0-9]{20,100}", secret.strip()):
        return None
    return {"client_id": client_id, "client_secret": secret.strip()}


def strava_exchange(form):
    """POST the token form to Strava. Returns (status, JSON object); raises OSError when unreachable."""
    request = urllib.request.Request(
        STRAVA_TOKEN_URL,
        data=urlencode(form).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return response.status, json.loads(response.read(65536))
    except urllib.error.HTTPError as error:
        return error.code, {}


class Strava:
    """Only what needs the app's secret: say whether Strava is set up, send the rider to Strava's
    sign-in, and swap a sign-in code or refresh token for a fresh key. The rider's keys go back to
    their browser and are never kept here; the browser uploads the ride to Strava itself."""

    def __init__(self, keys, exchange=strava_exchange):
        self.keys, self.exchange = keys, exchange

    def authorize_url(self, state, back, again=False):
        # activity:write is the one Viro needs. activity:read_all lets it mark a private ("Only You")
        # upload as a Virtual Ride; read is the public profile Strava always shows as required.
        return "https://www.strava.com/oauth/authorize?" + urlencode(
            dict(
                client_id=self.keys["client_id"],
                response_type="code",
                approval_prompt="force" if again else "auto",
                scope=STRAVA_SCOPE,
                redirect_uri=back,
                state=state,
            ),
            quote_via=quote,
        )

    def token(self, data):
        if not self.keys:
            return {"ok": False, "error": "not_set_up"}
        code, refresh = str(data.get("code") or ""), str(data.get("refresh") or "")
        if not STRAVA_CODE.fullmatch(code or refresh):
            return {"ok": False, "error": "bad_request"}
        form = dict(client_id=self.keys["client_id"], client_secret=self.keys["client_secret"])
        if code:
            form.update(grant_type="authorization_code", code=code)
        else:
            form.update(grant_type="refresh_token", refresh_token=refresh)
        try:
            status, j = self.exchange(form)
        except (OSError, ValueError):
            return {"ok": False, "error": "unreachable"}
        if status != 200 or not isinstance(j, dict) or not j.get("access_token"):
            return {"ok": False, "error": "refused"}
        athlete = j.get("athlete") if isinstance(j.get("athlete"), dict) else {}
        return {
            "ok": True,
            "access": j["access_token"],
            "refresh": j.get("refresh_token"),
            "until": j.get("expires_at"),
            "name": str(athlete.get("firstname") or "")[:60],
            "scope": STRAVA_WORD.sub("", str(j.get("scope") or ""))[:120],
        }

    @staticmethod
    def report(data):
        """One log line when Strava refuses something, in Strava's words. No keys or ride data come here."""
        word = lambda x, n=80: STRAVA_WORD.sub("", str(x or ""))[:n]
        status = data.get("status")
        errors = data.get("errors") if isinstance(data.get("errors"), list) else []
        parts = [
            "/".join(word(e.get(k), 40) for k in ("resource", "field", "code"))
            for e in errors[:3]
            if isinstance(e, dict)
        ]
        line = "Strava refused {}: status {} message '{}' errors [{}]".format(
            word(data.get("stage"), 20),
            status if type(status) is int and 0 <= status < 1000 else "?",
            word(data.get("message"), 160),
            "; ".join(parts),
        )
        print(line, flush=True)
        return {"ok": True}


class Live:
    """The one screen a phone follows, per owner: a ride, or the home screen before one. No telemetry or button
    presses persisted here."""

    # What a phone may ask for in each phase. The rider's screen decides: it knows if the trainer is safe.
    PRESSES = {
        "home": {"start", "workout", "course", "mode"},
        "active": {"up", "down", "ease", "erg", "skip", "pause", "finish", "camera", "focus", "audio"},
        "waiting": {"finish", "camera", "focus", "audio"},
        "paused": {"resume", "finish"},
    }
    # These come with the id of what was picked.
    PICKS = {"workout", "course", "mode"}
    PICK = re.compile(r"[A-Za-z0-9_-]{1,80}")

    def __init__(self):
        self.lock = threading.Lock()
        self.last = 0
        self.value = None
        self.commands = []
        self.key = None
        self.counter = 0

    def expired(self):
        return not self.value or time.monotonic() - self.last > 9

    @staticmethod
    def rank(value):
        """Who gets the phone: a trainer ride, then a preview, then a home screen with a trainer, then one without."""
        if value["phase"] == "home":
            return 1 if value.get("ready") is True else 0
        return 2 if value["demo"] else 3

    def read(self, home=False):
        """The ride or preview that is open, or None. Only the phone asks for the home screen as well: everything
        else takes an answer here to mean that somebody is riding."""
        with self.lock:
            if self.expired() or (self.value["phase"] == "home" and not home):
                return None
            return self.value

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
                isinstance(value, dict)
                and len(json.dumps(value, allow_nan=False)) < (7000 if value.get("phase") == "home" else 2800),
                "Invalid live screen",
            )
            store.require(
                isinstance(value.get("id"), str) and store.ID.fullmatch(value["id"]),
                "Invalid live ride ID",
            )
            store.require(type(value.get("demo")) is bool, "Missing demo flag")
            store.require(value.get("phase") in self.PRESSES, "Invalid ride phase")
            ack = store.num(data.get("ack", 0), 0, 10**12)
            taken = not self.expired()
            if not taken or data.get("key") != self.key or self.value["id"] != value["id"]:
                if taken and self.rank(value) <= self.rank(self.value):
                    # A preview in a second tab must not hijack an ongoing trainer ride.
                    return {"busy": True, "commands": []}
                self.key = secrets.token_urlsafe(24)
                self.commands.clear()
            self.last = time.monotonic()
            self.value = value
            self.commands = [c for c in self.commands if c["n"] > ack and self.last - c["time"] < 4]
            return dict(key=self.key, commands=self.commands)

    def press(self, data):
        with self.lock:
            store.require(not self.expired() and data.get("id") == self.value["id"], "Ride ended")
            command = dict(action=data["action"])
            store.require(command["action"] in self.PRESSES[self.value["phase"]], "Not possible right now")
            if command["action"] in self.PICKS:
                command["pick"] = data["pick"]
                store.require(self.PICK.fullmatch(command["pick"]), "Invalid choice")
            # These end whatever came before them. A shift must not follow a pause.
            if command["action"] in ("pause", "resume", "finish"):
                self.commands.clear()
            else:
                store.require(len(self.commands) < 4, "Wait for the rider screen")
            self.counter += 1
            self.commands.append(dict(command, n=self.counter, time=time.monotonic()))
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
            "default-src 'self'; connect-src 'self' https://www.strava.com; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)

    def here(self):
        """Whether the page is open on this computer, not on another one over Tailscale."""
        return self.headers.get("Host", "").lower() != self.server.domain

    def redirect(self, location):
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()

    def decoded(self):
        return unquote(urlsplit(self.path).path)

    def no_log(self, error):
        """The ride log cannot be read or written. The page keeps a ride that was not saved and sends it again."""
        name = getattr(error, "sqlite_errorname", "")
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} Ride log unavailable: {error} {name}".rstrip(), flush=True)
        return self.send_data(
            503, {"error": "Viro cannot open its ride log. Check that this computer has free disk space."}
        )

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self.answer()
        except sqlite3.Error as error:
            self.no_log(error)

    def answer(self):
        if not self.allowed():
            return self.send_data(
                403, {"error": "Open Viro from the owner's device on Tailscale or localhost."}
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
        if path == "/api/screen":
            return self.send_data(200, self.server.live.read(home=True))
        if path.startswith("/api/ride/"):
            ride = store.get_ride(path[10:])
            if ride:
                return self.send_data(200, ride)
        if path == "/api/health":
            return self.send_data(200, {"app": "Viro", "ok": True})
        if path == "/api/ai":
            return self.send_data(200, self.server.ai.status(self.here()))
        if path == "/api/strava/config":
            return self.send_data(200, {"ready": bool(self.server.strava.keys)})
        if path == "/api/strava/start":
            query = parse_qs(urlsplit(self.path).query)
            state = query.get("state", [""])[0]
            if not self.server.strava.keys or not STRAVA_STATE.fullmatch(state):
                return self.redirect("/strava.html?error=not_set_up")
            # Strava sends the rider back to this same address. allowed() has checked the Host.
            host = self.headers["Host"].lower()
            scheme = "https" if self.server.domain and host == self.server.domain else "http"
            return self.redirect(
                self.server.strava.authorize_url(
                    state, f"{scheme}://{host}/strava.html", again=query.get("again") == ["1"]
                )
            )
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
            if not 0 < n <= {"/api/ride": MAX_BODY, "/api/ai/ask": 32768}.get(self.path, 8192):
                return self.send_data(413, {"error": "Invalid body length"})
            data = json.loads(self.rfile.read(n))
            store.require(isinstance(data, dict), "Expected JSON object")
            if self.path == "/api/ride":
                result = store.save_ride(data)
                self.server.live.recorded(result["id"])
            elif self.path == "/api/ride/delete":
                result = store.delete_ride(data["id"])
            elif self.path == "/api/feedback":
                result = store.annotate(data["id"], data)
            elif self.path == "/api/live":
                result = self.server.live.pulse(data)
            elif self.path == "/api/press":
                result = self.server.live.press(data)
            elif self.path == "/api/ai/key":
                self.server.ai.use_key(data)
                result = self.server.ai.status(self.here())
            elif self.path == "/api/ai/signin":
                store.require(self.here(), "Sign in on the computer that runs Viro, or use an API key.")
                self.server.ai.sign_in()
                result = self.server.ai.status(True)
            elif self.path == "/api/ai/stop":
                self.server.ai.stop()
                result = self.server.ai.status(self.here())
            elif self.path == "/api/ai/forget":
                told = self.server.ai.forget()
                result = {**self.server.ai.status(self.here()), "told": told}
            elif self.path == "/api/ai/ask":
                result = self.server.ai.ask(data)
            elif self.path == "/api/strava/token":
                result = self.server.strava.token(data)
            elif self.path == "/api/strava/report":
                result = self.server.strava.report(data)
            else:
                return self.send_data(404, {"error": "Not found"})
        except (TypeError, KeyError, AttributeError, OverflowError, RecursionError, UnicodeError):
            return self.send_data(400, {"error": "Malformed ride"})
        except ValueError as error:
            return self.send_data(400, {"error": str(error)[:120]})
        except sqlite3.Error as error:
            return self.no_log(error)
        return self.send_data(200, result)


class Server(ThreadingHTTPServer):
    # A landscape asks for dozens of files at once. With the default of 5 waiting connections some were dropped,
    # and one missing file is enough to fall back to the drawn scenery.
    request_queue_size = 128


def make_server(port, domain="", owner="", linked=False, defaults=None, strava=None):
    if bool(domain) != bool(owner):
        raise ValueError("Both tailnet hostname with port and owner login are required.")
    store.initialize()
    server = Server(("127.0.0.1", port), Handler)
    server.domain, server.owner, server.linked = domain.lower(), owner, linked
    server.defaults = {
        k: v for k, v in (defaults or {}).items() if k in ("ftp", "kg") and type(v) in (int, float)
    }
    server.live = Live()
    server.strava = Strava(strava_keys(strava))
    server.ai = OwnAI()
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument(
        "--config", type=Path, help="Private JSON containing domain, owner, linked, defaults, strava"
    )
    args = parser.parse_args()
    config = json.loads(args.config.expanduser().read_text()) if args.config else {}
    with make_server(args.port, **config) as server:
        print(f"Viro at http://localhost:{server.server_port}", flush=True)
        if server.strava.keys:
            print("Strava uploads are set up.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
