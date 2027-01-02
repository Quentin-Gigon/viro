"""The rider's own AI as a coach: Claude or ChatGPT, paid by the rider.

The page never sees a key or a sign-in. It sends a question, and this file adds the rider's credentials and asks the
provider. Credentials are in ai.json beside the ride log, readable by this user only.

Claude works with an API key: Anthropic does not let other apps offer a Claude sign-in
(https://code.claude.com/docs/en/legal-and-compliance). ChatGPT works with an API key, or with "Sign in with ChatGPT",
which uses the rider's own plan (https://developers.openai.com/siwc/token-sharing-open-source).
The Viro app does the same in ios/Ride/OwnAI.swift.
"""

import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import store

CLAUDE = "https://api.anthropic.com/v1"
CLAUDE_MODEL = "claude-opus-5-5"
OPENAI = "https://api.openai.com/v1"
OPENAI_MODEL = "gpt-6.1-sol"
AUTHORIZE = "https://auth.openai.com/api/accounts/authorize"
TOKEN = "https://auth.openai.com/api/accounts/oauth/token"
ISSUER = "https://auth.openai.com"
DISCOVERY = ISSUER + "/.well-known/openid-configuration"
PLAN = "chatgpt.tokens.use.direct"
SCOPE = "openid profile email offline_access resource.invoke " + PLAN
KEY = re.compile(r"[\x21-\x7e]{20,400}")
SIGN_IN_SECONDS = 300
ANSWER = 2_000_000


class Trouble(ValueError):
    """Something the rider can act on. Never contains a key or what the provider answered."""


def send(url, body=None, headers=None, form=False, timeout=90):
    """Returns (status, text). Raises Trouble when the provider cannot be reached."""
    data = None
    headers = {"Accept": "application/json", "User-Agent": "Viro", **(headers or {})}
    if body is not None:
        data = (urlencode(body) if form else json.dumps(body)).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    try:
        with urllib.request.urlopen(
            urllib.request.Request(url, data=data, headers=headers), timeout=timeout
        ) as reply:
            return reply.status, reply.read(ANSWER).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read(65536).decode("utf-8", "replace")
    except (OSError, ValueError) as error:
        raise Trouble("Your AI could not be reached. Check the internet connection.") from error


def parsed(text):
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def code_of(text):
    error = parsed(text).get("error")
    return str(error.get("code") or error.get("type") or "") if isinstance(error, dict) else str(error or "")


def refused(status, text, plan=False):
    code = code_of(text)
    if plan and code == "subscription_sharing_usage_limit_exceeded":
        return Trouble("Your ChatGPT plan has no usage left for Viro right now. See chatgpt.com/settings/usage.")
    if plan and code == "subscription_sharing_user_not_eligible":
        return Trouble("This ChatGPT plan cannot be used in other apps. You can use an API key instead.")
    if status in (401, 403):
        return Trouble(
            "ChatGPT did not accept the sign-in. Disconnect and sign in again."
            if plan
            else "Your AI did not accept the API key. Check it, or make a new one."
        )
    if status == 402 or "credit" in text[:2000].lower() or code == "insufficient_quota":
        return Trouble("Your AI account has no credit left. Add some on the provider’s website.")
    if status == 429:
        return Trouble("Your AI is getting too many requests. Wait a minute and try again.")
    if status >= 500:
        return Trouble("Your AI is not available right now. Try again in a few minutes.")
    return Trouble(f"Your AI refused the request (error {status or code or 'unknown'}).")


def claude_body(ask):
    return {
        "model": CLAUDE_MODEL,
        "max_tokens": 16000,
        "fallbacks": "default",
        "system": ask["instructions"],
        "messages": [{"role": "user", "content": ask["input"]}],
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": ask["schema"]}},
    }


def claude_text(text):
    answer = parsed(text)
    if answer.get("stop_reason") == "refusal":
        raise Trouble("Your AI did not want to answer that. Try to say it another way.")
    found = "".join(b.get("text", "") for b in answer.get("content") or [] if b.get("type") == "text")
    if answer.get("stop_reason") != "end_turn" or not found:
        raise Trouble("Your AI sent no complete answer. Try again.")
    return found


def openai_body(ask, model):
    return {
        "model": model,
        "instructions": ask["instructions"],
        "input": [{"role": "user", "content": ask["input"]}],
        "text": {"format": {"type": "json_schema", "name": "ride", "strict": True, "schema": ask["schema"]}},
        "store": False,
        "stream": True,
    }


def openai_text(text, plan):
    """Puts the streamed answer together. It only counts once response.completed has come."""
    found, done = [], False
    for line in text.splitlines():
        if not line.startswith("data:"):
            continue
        event = parsed(line[5:])
        kind = event.get("type")
        if kind == "response.output_text.delta":
            found.append(str(event.get("delta", "")))
        elif kind == "response.completed":
            done = True
        elif kind == "response.failed":
            raise refused(0, json.dumps({"error": (event.get("response") or {}).get("error")}), plan)
    if not done or not found:
        raise Trouble("Your AI sent no complete answer. Try again.")
    return "".join(found)


def claims(token):
    """What an ID token says. It comes straight from OpenAI over TLS, which OpenID Connect accepts in place of a
    signature check (Core 3.1.3.7, point 6)."""
    try:
        part = token.split(".")[1]
        return parsed(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)).decode())
    except (IndexError, ValueError, AttributeError):
        return {}


class OwnAI:
    def __init__(self, send=send, browser=webbrowser.open, now=time.time):
        self.send, self.browser, self.now = send, browser, now
        self.lock = threading.RLock()
        self.pending, self.problem = None, ""

    # What is kept

    @property
    def path(self):
        return store.ROOT / "ai.json"

    def load(self):
        try:
            return parsed(self.path.read_text())
        except OSError:
            return {}

    def save(self, data):
        new = self.path.with_name("ai.json.new")
        new.unlink(missing_ok=True)
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump(data, f)
        os.replace(new, self.path)

    def status(self, here):
        """`here`: the page is open on this computer, so the browser that signs in can come back to it."""
        with self.lock:
            kept = self.load()
            return {
                "provider": kept.get("provider"),
                "via": kept.get("via"),
                "account": kept.get("email", ""),
                "signIn": here,
                "waiting": self.pending is not None,
                "problem": self.problem,
            }

    # Connecting

    def use_key(self, data):
        provider, key = data.get("provider"), str(data.get("key") or "").strip()
        store.require(provider in ("claude", "openai"), "Choose Claude or ChatGPT.")
        store.require(KEY.fullmatch(key), "That does not look like an API key. Copy the whole key.")
        headers = self.claude_headers(key) if provider == "claude" else {"Authorization": "Bearer " + key}
        status, text = self.send((CLAUDE if provider == "claude" else OPENAI) + "/models", None, headers, timeout=20)
        if status != 200:
            raise refused(status, text)
        with self.lock:
            self.forget()
            self.save({**self.host(), "provider": provider, "via": "key", "key": key})

    def host(self):
        """What outlives a disconnect: OpenAI wants one lasting id for each computer and each registered account."""
        kept = self.load()
        return {
            "host": kept.get("host") or "urn:uuid:" + str(uuid.uuid4()),
            **({"client": kept["client"], "subject": kept.get("subject")} if kept.get("client") else {}),
        }

    def sign_in(self):
        with self.lock:
            self.stop()
            self.problem = ""
            kept = self.host()
            self.save({**self.load(), **kept})
            attempt = {
                "state": secrets.token_urlsafe(24),
                "nonce": secrets.token_urlsafe(24),
                "verifier": secrets.token_urlsafe(48),
                "client": kept.get("client"),
                "until": self.now() + SIGN_IN_SECONDS,
            }
            listener = Callback(("127.0.0.1", 0), self, attempt)
            attempt["back"] = f"http://127.0.0.1:{listener.server_port}/auth/callback"
            challenge = base64.urlsafe_b64encode(hashlib.sha256(attempt["verifier"].encode()).digest())
            query = {
                "client_id": attempt["client"] or "dynamic_agent_client",
                "ext_agent_host_id": kept["host"],
                "response_type": "code",
                "redirect_uri": attempt["back"],
                "scope": SCOPE,
                "resource": OPENAI,
                "state": attempt["state"],
                "nonce": attempt["nonce"],
                "code_challenge": challenge.rstrip(b"=").decode(),
                "code_challenge_method": "S256",
            }
            if not attempt["client"]:
                query["agent_name_hint"] = "Viro"
            self.pending = listener
        threading.Thread(target=listener.wait, daemon=True).start()
        self.browser(AUTHORIZE + "?" + urlencode(query))

    def stop(self):
        with self.lock:
            if self.pending:
                self.pending.attempt["until"] = 0
                self.pending = None

    def came_back(self, attempt, query):
        """The browser is back from OpenAI. Returns what to tell the rider there."""

        def value(name):
            return query.get(name, [""])[0]

        try:
            if value("error"):
                raise Trouble("ChatGPT was not connected, because the sign-in was not allowed.")
            client = value("client_id") or attempt["client"]
            store.require(client and client != "dynamic_agent_client", "ChatGPT did not finish the sign-in. Try again.")
            store.require(attempt["client"] in (None, client), "ChatGPT answered for another account. Try again.")
            status, text = self.send(
                TOKEN,
                {
                    "grant_type": "authorization_code",
                    "client_id": client,
                    "code": value("code"),
                    "code_verifier": attempt["verifier"],
                    "redirect_uri": attempt["back"],
                    "resource": OPENAI,
                },
                form=True,
                timeout=20,
            )
            store.require(status == 200, "ChatGPT did not finish the sign-in. Try again.")
            answer = parsed(text)
            who = claims(answer.get("id_token", ""))
            audience = who.get("aud") if isinstance(who.get("aud"), list) else [who.get("aud")]
            store.require(
                who.get("iss") == ISSUER
                and client in audience
                and who.get("nonce") == attempt["nonce"]
                and (who.get("exp") or 0) > self.now()
                and who.get("sub")
                and answer.get("access_token"),
                "ChatGPT’s answer could not be checked. Try again.",
            )
            store.require(
                PLAN in str(answer.get("scope", "")).split(),
                "Viro was not allowed to use your ChatGPT plan. Sign in again and allow it, or use an API key.",
            )
            status, text = self.send(
                OPENAI + "/models", None, {"Authorization": "Bearer " + answer["access_token"]}, timeout=20
            )
            listed = [m for m in parsed(text).get("models") or [] if m.get("visibility") == "list" and m.get("slug")]
            with self.lock:
                if self.pending is None or self.pending.attempt is not attempt:
                    raise Trouble("This sign-in was replaced by a newer one.")
                self.save(
                    {
                        "host": self.host()["host"],
                        "client": client,
                        "subject": who["sub"],
                        "provider": "openai",
                        "via": "plan",
                        "email": str(who.get("email") or "")[:200],
                        "model": listed[0]["slug"] if listed else OPENAI_MODEL,
                        **self.tokens(answer),
                    }
                )
            return "Viro is connected to ChatGPT. You can close this page and go back to Viro."
        except ValueError as error:
            self.problem = str(error)
            return self.problem

    def tokens(self, answer):
        kept = {"access": answer["access_token"], "expires": self.now() + float(answer.get("expires_in") or 3600)}
        if answer.get("refresh_token"):
            kept["refresh"] = answer["refresh_token"]
        return kept

    def forget(self):
        """Returns False if OpenAI could not be told that the sign-in is over."""
        with self.lock:
            self.stop()
            self.problem = ""
            kept, told = self.load(), True
            if kept.get("refresh"):
                try:
                    end = parsed(self.send(DISCOVERY, timeout=10)[1]).get("revocation_endpoint", "")
                    told = end.startswith(ISSUER + "/") and 200 == self.send(
                        end,
                        {"token": kept["refresh"], "token_type_hint": "refresh_token", "client_id": kept["client"]},
                        form=True,
                        timeout=10,
                    )[0]
                except Trouble:
                    told = False
            if kept:
                self.save(self.host())
            return told

    # Asking

    @staticmethod
    def claude_headers(key):
        return {
            "x-api-key": key,
            "anthropic-version": "2026-10-21",
            "anthropic-beta": "server-side-fallback-2026-07-01",
        }

    def access(self):
        """A ChatGPT token that is still good. One at a time: every refresh makes the one before it useless."""
        with self.lock:
            kept = self.load()
            if kept.get("expires", 0) - self.now() > 120:
                return kept["access"]
            status, text = self.send(
                TOKEN,
                {
                    "grant_type": "refresh_token",
                    "client_id": kept.get("client", ""),
                    "refresh_token": kept.get("refresh", ""),
                    "resource": OPENAI,
                },
                form=True,
                timeout=20,
            )
            answer = parsed(text)
            if status != 200 or not answer.get("access_token"):
                if 400 <= status < 500 and status != 429:
                    self.save(self.host())
                    raise Trouble("Your ChatGPT sign-in has ended. Connect ChatGPT again.")
                raise refused(status, text, True)
            self.save({**kept, **self.tokens(answer)})
            return answer["access_token"]

    def ask(self, data):
        ask = {k: data.get(k) for k in ("instructions", "input", "schema")}
        store.require(
            isinstance(ask["instructions"], str)
            and isinstance(ask["input"], str)
            and isinstance(ask["schema"], dict)
            and ask["input"].strip(),
            "Nothing to ask.",
        )
        kept = self.load()
        if kept.get("provider") == "claude":
            status, text = self.send(CLAUDE + "/messages", claude_body(ask), self.claude_headers(kept["key"]))
            if status != 200:
                raise refused(status, text)
            return {"text": claude_text(text)}
        if kept.get("provider") == "openai":
            plan = kept["via"] == "plan"
            token = self.access() if plan else kept["key"]
            body = openai_body(ask, kept.get("model") or OPENAI_MODEL)
            status, text = self.send(OPENAI + "/responses", body, {"Authorization": "Bearer " + token})
            if status != 200:
                raise refused(status, text, plan)
            return {"text": openai_text(text, plan)}
        raise Trouble("Connect your AI first.")


class Callback(HTTPServer):
    """Waits on this computer, and nowhere else, for the browser to come back from OpenAI. Once."""

    timeout = 1

    def __init__(self, address, owner, attempt):
        self.owner, self.attempt = owner, attempt
        super().__init__(address, Landing)

    def wait(self):
        with self:
            while self.owner.now() < self.attempt["until"]:
                self.handle_request()
        with self.owner.lock:
            if self.owner.pending is self:
                self.owner.pending = None


class Landing(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass  # The address holds the sign-in code.

    def do_GET(self):
        address, attempt = urlsplit(self.path), self.server.attempt
        query = parse_qs(address.query)
        status, text = 404, "Not found"
        if address.path == "/auth/callback" and secrets.compare_digest(
            query.get("state", [""])[0].encode(), attempt["state"].encode()
        ):
            status, text = 200, self.server.owner.came_back(attempt, query)
            attempt["until"] = 0
        page = f'<!doctype html><meta charset="utf-8"><title>Viro</title><body style="font:18px system-ui;margin:15vh auto;max-width:30em;padding:0 1em"><h1>Viro</h1><p>{text}'
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page.encode())))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(page.encode())
