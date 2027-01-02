"""The rider's own AI, against a pretend provider. Nothing here goes to the internet and no real key is used."""

import base64
import json
import stat
import sys
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bridge"))
import ai
import server
import store

KEY = "sk-test-" + "k" * 30
ASK = {"instructions": "Coach.", "input": "45 minutes", "schema": {"type": "object"}}


def stream(*events):
    return "".join("event: x\ndata: " + json.dumps(e) + "\n\n" for e in events)


class Provider:
    """Answers like Anthropic and OpenAI, and notes what it was asked."""

    def __init__(self):
        self.asked, self.answers, self.nonce = [], {}, ""
        self.scope, self.expires, self.turn = ai.SCOPE, 3600, 0

    def __call__(self, url, body=None, headers=None, form=False, timeout=90):
        self.asked.append((url, body, headers or {}))
        for end, answer in self.answers.items():
            if url.endswith(end):
                return answer
        if url.endswith("/models"):
            return 200, json.dumps({"models": [{"slug": "hidden", "visibility": "hide"}, {"slug": "gpt-plan", "visibility": "list"}]})
        if url.endswith("/messages"):
            return 200, json.dumps({"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "{}"}]})
        if url.endswith("/responses"):
            return 200, stream(
                {"type": "response.output_text.delta", "delta": '{"a":'},
                {"type": "response.output_text.delta", "delta": "1}"},
                {"type": "response.completed"},
            )
        if url == ai.DISCOVERY:
            return 200, json.dumps({"revocation_endpoint": ai.ISSUER + "/revoke"})
        if url == ai.ISSUER + "/revoke":
            return 200, ""
        if url == ai.TOKEN:
            self.turn += 1
            who = {"iss": ai.ISSUER, "aud": "oaiapp_1", "exp": time.time() + 600, "sub": "u1", "nonce": self.nonce, "email": "rider@example.org"}
            token = "x." + base64.urlsafe_b64encode(json.dumps(who).encode()).decode().rstrip("=") + ".x"
            return 200, json.dumps(
                {"access_token": f"access-{self.turn}", "refresh_token": f"refresh-{self.turn}", "id_token": token, "scope": self.scope, "expires_in": self.expires}
            )
        raise AssertionError("Unexpected address " + url)


class AITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.patches = patch.multiple(store, ROOT=self.home, DB=self.home / "rides.sqlite")
        self.patches.start()
        self.provider, self.opened = Provider(), []
        self.ai = ai.OwnAI(send=self.provider, browser=self.opened.append)

    def tearDown(self):
        self.ai.stop()
        self.patches.stop()
        self.temp.cleanup()

    def come_back(self, **changes):
        """What the browser does after the rider has signed in."""
        sent = {k: v[0] for k, v in parse_qs(urlsplit(self.opened[-1]).query).items()}
        self.provider.nonce = changes.pop("nonce", sent["nonce"])
        query = {"code": "c1", "state": sent["state"], "client_id": "oaiapp_1", **changes}
        with urlopen(sent["redirect_uri"] + "?" + ai.urlencode(query), timeout=5) as page:
            return sent, page.read().decode()

    def test_a_key_is_checked_kept_private_and_never_shown(self):
        for provider, header in (("claude", "x-api-key"), ("openai", "Authorization")):
            self.ai.use_key({"provider": provider, "key": f"  {KEY}\n"})
            self.assertIn(KEY, self.provider.asked[-1][2][header])
            self.assertEqual(stat.S_IMODE((self.home / "ai.json").stat().st_mode), 0o600)
            status = self.ai.status(True)
            self.assertEqual((status["provider"], status["via"]), (provider, "key"))
            self.assertNotIn(KEY, json.dumps(status))
        self.provider.answers["/models"] = (401, '{"error":{"type":"authentication_error"}}')
        with self.assertRaisesRegex(ValueError, "did not accept the API key"):
            self.ai.use_key({"provider": "claude", "key": "x" * 40})
        self.assertEqual(self.ai.status(True)["provider"], "openai", "a wrong key must not replace a good one")
        for bad in ({"provider": "other", "key": KEY}, {"provider": "claude", "key": "short"}, {"provider": "claude", "key": "a b" * 20}):
            with self.assertRaises(ValueError):
                self.ai.use_key(bad)
        self.assertTrue(self.ai.forget())
        self.assertIsNone(self.ai.status(True)["provider"])
        self.assertNotIn(KEY, (self.home / "ai.json").read_text())

    def test_asking_claude(self):
        self.ai.use_key({"provider": "claude", "key": KEY})
        self.assertEqual(self.ai.ask(ASK), {"text": "{}"})
        url, body, _ = self.provider.asked[-1]
        self.assertEqual(url, "https://api.anthropic.com/v1/messages")
        self.assertEqual(body["output_config"]["format"]["schema"], ASK["schema"])
        for answer, says in (
            ((200, json.dumps({"stop_reason": "refusal", "content": []})), "did not want"),
            ((200, json.dumps({"stop_reason": "max_tokens", "content": [{"type": "text", "text": "{"}]})), "no complete answer"),
            ((400, '{"error":{"message":"Your credit balance is too low"}}'), "no credit"),
            ((429, "{}"), "too many"),
            ((529, "{}"), "not available"),
        ):
            self.provider.answers["/messages"] = answer
            with self.assertRaisesRegex(ai.Trouble, says):
                self.ai.ask(ASK)

    def test_signing_in_with_chatgpt(self):
        self.ai.sign_in()
        self.assertTrue(self.ai.status(True)["waiting"])
        sent, page = self.come_back()
        self.assertIn("connected to ChatGPT", page)
        self.assertEqual((sent["client_id"], sent["agent_name_hint"]), ("dynamic_agent_client", "Viro"))
        self.assertRegex(sent["redirect_uri"], r"^http://127\.0\.0\.1:\d+/auth/callback$")
        status = self.ai.status(True)
        self.assertEqual((status["provider"], status["via"], status["account"]), ("openai", "plan", "rider@example.org"))
        for secret in ("access-1", "refresh-1"):
            self.assertNotIn(secret, json.dumps(status))
        self.assertEqual(self.ai.ask(ASK), {"text": '{"a":1}'})
        _, body, headers = self.provider.asked[-1]
        self.assertEqual((body["model"], body["store"], headers["Authorization"]), ("gpt-plan", False, "Bearer access-1"))
        # Signing out tells OpenAI, and the next sign-in uses the same registration.
        self.assertTrue(self.ai.forget())
        self.assertEqual(self.provider.asked[-1][1]["token"], "refresh-1")
        self.ai.sign_in()
        again, _ = self.come_back()
        self.assertEqual((again["client_id"], again["ext_agent_host_id"]), ("oaiapp_1", sent["ext_agent_host_id"]))
        self.assertNotIn("agent_name_hint", again)

    def test_a_sign_in_that_cannot_be_trusted(self):
        self.ai.sign_in()
        with self.assertRaises(HTTPError):
            self.come_back(state="forged")
        self.assertTrue(self.ai.status(True)["waiting"], "a forged answer must not end the sign-in")
        for changes, scope, says in (
            ({"error": "access_denied"}, ai.SCOPE, "not allowed"),
            ({"nonce": "other"}, ai.SCOPE, "could not be checked"),
            ({"client_id": "oaiapp_2"}, ai.SCOPE, "could not be checked"),
            ({}, "openid profile", "not allowed to use"),
        ):
            self.provider.scope = scope
            self.ai.sign_in()
            self.come_back(**changes)
            self.assertIn(says, self.ai.status(True)["problem"])
            self.assertIsNone(self.ai.status(True)["provider"])
        self.ai.sign_in()
        self.ai.stop()
        self.assertFalse(self.ai.status(True)["waiting"])

    def test_chatgpt_tokens_are_renewed_once_and_end(self):
        self.provider.expires = 60
        self.ai.sign_in()
        self.come_back()
        self.provider.expires = 3600
        threads = [threading.Thread(target=self.ai.ask, args=(ASK,)) for _ in range(5)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        renewals = [b for u, b, _ in self.provider.asked if u == ai.TOKEN and b["grant_type"] == "refresh_token"]
        self.assertEqual([b["refresh_token"] for b in renewals], ["refresh-1"])
        kept = self.ai.load()
        self.assertEqual(kept["refresh"], "refresh-2")
        self.ai.save({**kept, "expires": 0})
        self.provider.answers["/oauth/token"] = (503, "")
        with self.assertRaisesRegex(ai.Trouble, "not available"):
            self.ai.ask(ASK)
        self.assertEqual(self.ai.status(True)["provider"], "openai", "trouble at OpenAI must not sign the rider out")
        self.provider.answers["/oauth/token"] = (400, '{"error":"invalid_grant"}')
        with self.assertRaisesRegex(ai.Trouble, "sign-in has ended"):
            self.ai.ask(ASK)
        self.assertIsNone(self.ai.status(True)["provider"])

    def test_chatgpt_answers_that_do_not_count(self):
        self.ai.sign_in()
        self.come_back()
        delta = {"type": "response.output_text.delta", "delta": "{}"}
        limit = {"code": "subscription_sharing_usage_limit_exceeded"}
        for answer, says in (
            ((200, stream(delta)), "no complete answer"),
            ((200, stream(delta, {"type": "response.incomplete"})), "no complete answer"),
            ((200, stream({"type": "response.failed", "response": {"error": limit}})), "settings/usage"),
            ((429, json.dumps({"error": limit})), "settings/usage"),
            ((403, '{"error":{"code":"subscription_sharing_user_not_eligible"}}'), "API key instead"),
            ((403, '{"detail":"no"}'), "did not accept the sign-in"),
        ):
            self.provider.answers["/responses"] = answer
            with self.assertRaisesRegex(ai.Trouble, says) as raised:
                self.ai.ask(ASK)
            self.assertLessEqual(len(str(raised.exception)), 120, "the server cuts a longer message")

    def test_over_http(self):
        with patch.object(server, "OwnAI", lambda: self.ai):
            web = server.make_server(0, "viro.test:9443", "owner@example.org")
        threading.Thread(target=web.serve_forever, daemon=True).start()
        port = web.server_port
        local, tailnet = f"127.0.0.1:{port}", "viro.test:9443"

        def call(path, body=None, host=local, origin=None):
            connection = HTTPConnection("127.0.0.1", port, timeout=5)
            headers = {"Host": host} | ({} if host == local else {"Tailscale-User-Login": "owner@example.org"})
            if body is not None:
                headers |= {"Content-Type": "application/json", "Origin": origin or ("http://" if host == local else "https://") + host}
            connection.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), headers)
            reply = connection.getresponse()
            value = reply.status, json.loads(reply.read())
            connection.close()
            return value

        try:
            self.assertEqual(call("/api/ai")[1]["signIn"], True)
            self.assertEqual(call("/api/ai", host=tailnet)[1]["signIn"], False)
            self.assertEqual(call("/api/ai/signin", {}, tailnet)[0], 400)
            self.assertEqual(self.opened, [])
            self.assertEqual(call("/api/ai/ask", ASK), (400, {"error": "Connect your AI first."}))
            self.assertEqual(call("/api/ai/key", {"provider": "claude", "key": KEY}, origin="http://evil.test")[0], 403)
            self.assertEqual(call("/api/ai/key", {"provider": "claude", "key": KEY})[1]["provider"], "claude")
            self.assertEqual(call("/api/ai/ask", {**ASK, "input": "x" * 20000}), (200, {"text": "{}"}))
            self.assertEqual(call("/api/ai/ask", {**ASK, "input": "x" * 40000})[0], 413)
            self.assertEqual(call("/api/ai/forget", {})[1]["provider"], None)
        finally:
            web.shutdown()
            web.server_close()


if __name__ == "__main__":
    unittest.main()
