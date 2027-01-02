"""No network services or personal files needed. All writes use a temporary home."""

import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from contextlib import contextmanager
from datetime import timedelta
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bridge"))
import coach_report
import server
import store


def plan(status="pending", **extra):
    p = dict(
        title="Example",
        date=str(store.today()),
        status=status,
        mode="guided",
        limited=True,
        cap=140,
        cadence=[75, 95],
        hrLimit=148,
        steps=[
            {"label": "Open", "seconds": 15, "from": 75, "to": 110},
            {"label": "Settle", "seconds": 45, "from": 120},
        ],
    )
    return {**p, **extra}


def workout(seconds=60):
    start = int(time.time() - seconds - 90) * 1000
    samples = [
        dict(t=i, at=start + i * 1000, distance=i * 6, watts=120, hr=124, rpm=88, target=120)
        for i in range(1, seconds + 1)
    ]
    samples[0]["block"] = "Start"
    return dict(
        id="test-session-01",
        title="Session",
        courseName="Example",
        workoutId="example",
        route="zurich",
        mode="guided",
        source="trainer",
        elapsed=seconds,
        startedAt=start,
        endedAt=start + seconds * 1000,
        distance=seconds * 6,
        ascent=12,
        samples=samples,
        planned=seconds,
    )


@contextmanager
def isolated():
    with tempfile.TemporaryDirectory() as name:
        root = Path(name)
        with patch.object(store, "ROOT", root), patch.object(store, "DB", root / "rides.sqlite"):
            store.initialize()
            yield root


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.home = isolated()
        self.root = self.home.__enter__()
        self.addCleanup(self.home.__exit__, None, None, None)
        self.assertEqual(store.DB.parent, self.root)

    def cli(self, *args, success=True):
        result = subprocess.run(
            [sys.executable, str(ROOT / "bridge" / "coach.py"), *args],
            text=True,
            capture_output=True,
            check=False,
            env={**os.environ, "SIHL_HOME": str(self.root)},
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return json.loads(result.stdout) if success else result.stderr

    def test_inbox_and_date_rollover(self):
        d = store.today()
        self.assertIsNone(store.agenda()["today"])
        p = self.cli(
            "ride",
            "tomorrow",
            "Easy ride",
            "300@90-110/Warm-up/Cue",
            "600@115/Steady",
            "--limited",
            "--cap",
            "130",
            "--cadence",
            "75-93",
            "--pending",
        )
        self.assertEqual(p["steps"][0]["to"], 110)
        self.assertEqual(p["date"], str(d + timedelta(days=1)))
        self.assertEqual(store.agenda()["upcoming"], [p])
        self.assertIsNone(store.agenda()["today"])
        self.cli("approve", "tomorrow", success=False)
        self.cli("ride", "today", "Today", "300@95/Spin", "--pending")
        approved = self.cli("approve", "today")
        self.assertEqual(approved["status"], "ready")
        self.cli("approve", "today", success=False)
        rest = self.cli("rest", "today", "Rest")
        self.assertNotIn("steps", rest)
        self.assertNotIn("mode", rest)
        self.assertNotIn("id", rest)
        other = self.cli("other", "today", "Pool")
        self.assertEqual(other["status"], "other")
        with patch.object(store, "today", return_value=d + timedelta(days=1)):
            self.assertEqual(store.agenda()["today"], p)
        with patch.object(store, "today", return_value=d + timedelta(days=2)):
            self.assertIsNone(store.agenda()["today"])

    def test_plan_change_requires_fresh_approval(self):
        a = store.publish(plan())
        b = store.publish(plan("rest"))
        self.assertGreater(b["updated"], a["updated"])
        with self.assertRaisesRegex(ValueError, "changed"):
            store.publish(dict(a, status="ready"), expected=a)
        self.assertEqual(store.get_plan(a["date"]), b)
        revised = store.publish(plan("ready", title="Different note"))
        self.assertEqual(revised["id"], a["id"])
        self.assertNotEqual(store.publish(plan("ready", slot=2))["id"], a["id"])

    def test_invalid_prescriptions_cannot_replace_valid(self):
        original = store.publish(plan())
        for case in (
            {"mode": "erg"},
            {"mode": "terrain"},
            {"cap": 81},
            {"slot": False},
            {"slot": 0},
            {"status": "old"},
            {"cap": True},
            {"steps": []},
            {"cap": float("nan")},
            {"steps": [{"label": "Spin", "seconds": 73000, "from": 90}]},
            {"route": "custom"},
            {"cadence": [99, 70]},
            {"limited": "false"},
        ):
            with self.subTest(case=case), self.assertRaises(ValueError):
                store.publish(plan(**case))
        self.assertEqual(store.get_plan(original["date"]), original)

    def test_simulated_and_empty_samples_never_count(self):
        for change in ("demo", "missing", "zero", "cadence", "timestamp", "repeat"):
            r = workout()
            if change == "demo":
                r["source"] = "demo"
            if change == "missing":
                r["samples"] = []
            if change == "zero":
                for x in r["samples"]:
                    x["watts"] = 0
            if change == "cadence":
                r["samples"][8]["rpm"] = 300
            if change == "timestamp":
                r["samples"][10]["at"] = r["startedAt"]
            if change == "repeat":
                r["samples"][2]["t"] = 2
            with self.subTest(change=change), self.assertRaises(ValueError):
                store.save_ride(r)
        self.assertEqual(store.agenda()["history"], [])

    def test_delivery_retries_preserve_feedback_and_strip_location(self):
        r = workout()
        r["private"] = "not saved"
        r["samples"][2]["latitude"] = 43.99
        original = store.save_ride(r)
        self.assertEqual(original["workKj"], 7.2)
        self.assertEqual(original["avgPower"], 120)
        self.assertEqual(original["np"], 120)
        self.assertEqual(original["onTarget"], 100)
        self.assertNotIn("private", original)
        saved = store.annotate(r["id"], dict(rpe=2, note="  Enjoyed\nit!"))
        self.assertEqual(store.save_ride(r), saved)
        self.assertEqual(len(store.agenda()["history"]), 1)
        self.assertEqual(store.get_ride(r["id"])["rpe"], 2)
        self.assertEqual(saved["note"], "Enjoyed it!")
        self.assertNotIn("latitude", store.get_ride(r["id"])["samples"][2])
        self.assertEqual(store.get_ride(r["id"])["samples"][0]["block"], "Start")
        with self.assertRaises(ValueError):
            store.annotate(r["id"], dict(rpe=12))
        with self.assertRaisesRegex(ValueError, "in use"):
            store.save_ride(dict(r, startedAt=r["startedAt"] - 1000))
        self.assertEqual(store.agenda()["history"], [saved])

    def test_delete_ride(self):
        r = workout()
        store.save_ride(r)
        self.assertEqual(store.delete_ride(r["id"]), dict(id=r["id"], deleted=True))
        self.assertEqual(store.agenda()["history"], [])
        self.assertIsNone(store.get_ride(r["id"]))
        for bad in (r["id"], "x", None, "../../etc"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                store.delete_ride(bad)

    def test_missing_sensors_and_pauses(self):
        r = workout(40)
        for i, x in enumerate(r["samples"]):
            x["hr"] = x["rpm"] = None
            if i >= 20:
                x["at"] += 15000
        r["endedAt"] += 15000
        r["samples"][0]["watts"] = 0
        s = store.save_ride(r)
        self.assertIsNone(s["np"])
        self.assertIsNone(s["avgHr"])
        self.assertEqual(s["avgPower"], 117)
        self.assertEqual(s["avgRpm"], None)
        self.assertEqual(s["peakPower"], 120)

    def test_apple_garmin_and_coach_count_one_session(self):
        r = workout()
        store.save_ride(dict(r, rpe=3, note="Nice ride"))
        start = r["startedAt"] / 1000
        watch = dict(
            start=start - 2,
            end=start + 62,
            src="Garmin",
            sport="indoor_cycling",
            hr=None,
            np=None,
            m=400,
            secs=60,
        )
        apple = dict(watch, src="Apple", hr=128, m=None, sport="cycling")
        merged = coach_report.merge_sihl(coach_report.merge_recorders([watch, apple]), store.DB)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["src"], "Garmin+Apple+Viro")
        self.assertEqual((merged[0]["hr"], merged[0]["np"], merged[0]["m"]), (128, 120, 400))
        for detail in ("effort 3/10", "100% on target", "Nice ride"):
            self.assertIn(detail, merged[0]["sihl"])
        separate = coach_report.merge_sihl([dict(watch, sport="running")], store.DB)
        self.assertEqual(len(separate), 2)
        self.assertEqual(separate[1]["hr"], 124)
        self.assertEqual(separate[1]["src"], "Viro")
        self.assertEqual(watch["hr"], None)

    def test_live_commands_expire_and_are_owned(self):
        live = server.Live()
        value = dict(id="session-000", demo=True, phase="active")
        with patch.object(server.time, "monotonic", return_value=100) as clock:
            preview = live.pulse(dict(value=value))
            real = dict(value, id="session-001", demo=False)
            key = live.pulse(dict(value=real))["key"]
            self.assertNotEqual(key, preview["key"])
            self.assertTrue(live.pulse(dict(value=value))["busy"])
            live.pulse(dict(close=True, key=preview["key"]))
            self.assertEqual(live.read(), real)
            for action in ("up", "down", "camera", "erg"):
                live.press(dict(id=real["id"], action=action))
            packet = lambda ack=0: live.pulse(dict(value=real, key=key, ack=ack))["commands"]
            self.assertEqual([x["n"] for x in packet()], [1, 2, 3, 4])
            self.assertEqual([x["action"] for x in packet(1)], ["down", "camera", "erg"])
            live.press(dict(id=real["id"], action="pause"))
            self.assertEqual([x["action"] for x in packet()], ["pause"])
            clock.return_value = 106
            self.assertEqual(packet(), [])
            clock.return_value = 116
            self.assertIsNone(live.read())
            with self.assertRaises(ValueError):
                live.press(dict(id=real["id"], action="up"))
            live.pulse(dict(value=real))
            live.recorded(value["id"])
            self.assertEqual(live.read(), real)
            live.recorded(real["id"])
            self.assertIsNone(live.read())

    def test_a_phone_may_press_what_fits_the_ride(self):
        everything = ("up", "down", "ease", "erg", "skip", "pause", "resume", "finish", "camera", "focus", "audio", "repair", "", None,
                      "start", "workout", "course", "mode")
        allowed = dict(
            home={"start", "workout", "course", "mode"},
            active={"up", "down", "ease", "erg", "skip", "pause", "finish", "camera", "focus", "audio"},
            waiting={"finish", "camera", "focus", "audio"},
            paused={"resume", "finish"},
        )
        for phase, expected in allowed.items():
            taken = set()
            for action in everything:
                live = server.Live()
                live.pulse(dict(value=dict(id="session-002", demo=False, phase=phase)))
                try:
                    live.press(dict(id="session-002", action=action, pick="open"))
                    taken.add(action)
                except ValueError:
                    pass
            self.assertEqual(taken, expected, phase)
        # Pause, resume and finish end what came before them: no shift may follow a pause.
        live = server.Live()
        value = dict(id="session-003", demo=False, phase="active")
        key = live.pulse(dict(value=value))["key"]
        for last in ("pause", "finish"):
            live.press(dict(id=value["id"], action="up"))
            live.press(dict(id=value["id"], action=last))
            sent = live.pulse(dict(value=value, key=key))["commands"]
            self.assertEqual([x["action"] for x in sent], [last])
            live.pulse(dict(value=value, key=key, ack=sent[-1]["n"]))
        # The app answers a phone by itself (ios/Ride/PhoneRemote.swift), by the same rule.
        swift = (ROOT / "ios/Ride/PhoneRemote.swift").read_text()
        rule = re.search(r"presses: \[String: Set<String>\] = \[(.*?)\n    \]", swift, re.S)[1]
        self.assertEqual(
            {phase: set(re.findall(r'"(\w+)"', actions)) for phase, actions in re.findall(r'"(\w+)": \[(.*?)\]', rule)},
            server.Live.PRESSES,
        )
        picks = re.search(r"picks: Set<String> = \[(.*?)\]", swift)[1]
        self.assertEqual(set(re.findall(r'"(\w+)"', picks)), server.Live.PICKS)
        self.assertIn(f"\\A{server.Live.PICK.pattern}\\z", swift)

    def test_the_home_screen_is_for_the_phone_only(self):
        live = server.Live()
        home = lambda ready=False, **extra: dict(dict(id="home-0001", demo=False, phase="home", ready=ready), **extra)
        with patch.object(server.time, "monotonic", return_value=100) as clock:
            key = live.pulse(dict(value=home()))["key"]
            # Everyone else, the start check and the update script included, takes an answer to mean somebody rides.
            self.assertIsNone(live.read())
            self.assertEqual(live.read(home=True), home())
            # A choice arrives with what was picked, in order, before the start.
            for action, pick in (("workout", "custom-1"), ("course", "zurich"), ("start", None)):
                live.press(dict(id="home-0001", action=action, pick=pick))
            sent = live.pulse(dict(value=home(), key=key))["commands"]
            self.assertEqual([(x["action"], x.get("pick")) for x in sent], [("workout", "custom-1"), ("course", "zurich"), ("start", None)])
            for pick in ("", "a b", "x" * 81, "zurich\n", "../etc", None, 7, ["zurich"]):
                with self.assertRaises((ValueError, TypeError)):
                    live.press(dict(id="home-0001", action="course", pick=pick))
            with self.assertRaises(KeyError):
                live.press(dict(id="home-0001", action="course"))
            # The same screen keeps its key and its presses when its trainer connects.
            again = live.pulse(dict(value=home(True), key=key))
            self.assertEqual((again["key"], len(again["commands"])), (key, 3))
            # Another home screen has to wait, unless it is the one with the trainer.
            other = lambda ready: live.pulse(dict(value=home(ready, id="home-0002")))
            self.assertTrue(other(True)["busy"])
            live.pulse(dict(value=home(False), key=key))
            self.assertTrue(other(False)["busy"])
            self.assertNotIn("busy", other(True))
            self.assertTrue(live.pulse(dict(value=home(), key=key))["busy"])
            # A preview, then a ride, takes the phone from any home screen, and nothing takes it back.
            preview = dict(id="session-004", demo=True, phase="waiting")
            self.assertEqual(live.pulse(dict(value=preview))["commands"], [])
            self.assertEqual(live.read(), preview)
            self.assertTrue(other(True)["busy"])
            ride = dict(id="session-005", demo=False, phase="waiting")
            ours = live.pulse(dict(value=ride))["key"]
            self.assertTrue(other(True)["busy"])
            self.assertTrue(live.pulse(dict(value=preview))["busy"])
            self.assertEqual(live.read(), ride)
            live.pulse(dict(key=ours, close=True))
            other(True)
            self.assertIsNone(live.read())
            clock.return_value = 110
            self.assertIsNone(live.read(home=True))
        # Room for the lists, but not for more than one request may carry.
        live.pulse(dict(value=home(workouts="x" * 6000)))
        for value in (home(workouts="x" * 7000), dict(id="session-006", demo=False, phase="active", title="x" * 2800)):
            with self.assertRaises(ValueError):
                live.pulse(dict(value=value))

    def test_owner_only_http(self):
        domain = "unit.example:9443"
        app = server.make_server(
            0,
            domain=domain,
            owner="owner@example.test",
            linked=True,
            defaults={"kg": 75, "ftp": 208, "secret": "hidden"},
        )
        self.addCleanup(app.server_close)
        threading.Thread(target=app.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(app.shutdown)

        def route(path, headers=None, post=False):
            conn = HTTPConnection("127.0.0.1", app.server_port, timeout=2)
            try:
                conn.request(
                    "POST" if post else "GET", path, b"{}" if post else None, headers=headers or {}
                )
                response = conn.getresponse()
                return response.status, response.read(), dict(response.getheaders())
            finally:
                conn.close()

        status, body, headers = route("/api/agenda")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["defaults"], {"kg": 75, "ftp": 208})
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn(b"owner@", body)
        self.assertEqual(route("/api/agenda", {"Host": "other.example"})[0], 403)
        for path in ("/api/live", "/api/screen"):
            self.assertEqual(route(path, {"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(route("/api/agenda", {"X-Forwarded-For": "127.0.0.1"})[0], 403)
        self.assertEqual(route("/api/agenda", {"Host": domain})[0], 403)
        remote = {"Host": domain, "Tailscale-User-Login": "owner@example.test"}
        self.assertEqual(route("/", remote)[0], 200)
        self.assertEqual(route("/api/agenda", remote)[0], 200)
        self.assertEqual(route("/api/ride", remote, True)[0], 403)
        self.assertEqual(route("/api/ride/delete", remote, True)[0], 403)
        headers = {**remote, "Origin": "https://" + domain, "Content-Type": "application/json"}
        self.assertEqual(route("/api/ride", headers, True)[0], 400)
        self.assertEqual(
            route("/api/ride", {**headers, "Origin": "https://other.example"}, True)[0], 403
        )
        for path in (
            "/private.json",
            "/bridge/coach.py",
            "/rides.sqlite",
            "/../.git/config",
            "/.env",
            "/%2e%2e/README.md",
            "/tests/fake-bluetooth.js",
        ):
            self.assertEqual(route(path)[0], 404, path)


    def test_ride_log_without_room(self):
        # A log from 0.2.0 or earlier becomes one that can be read without writing anything next to it.
        with store.connection() as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
        saved = store.save_ride(workout())
        with store.connection() as other:
            other.execute("SELECT * FROM rides").fetchall()
            store.initialize()  # Another program has it open: no error, and the rides are still there.
            self.assertEqual([r["id"] for r in store.agenda()["history"]], [saved["id"]])
        store.initialize()
        with store.connection() as db:
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone(), ("delete",))
        self.root.chmod(0o500)  # Nothing new can be made in the folder, as on a full disk.
        try:
            self.assertEqual([r["id"] for r in store.agenda()["history"]], [saved["id"]])
        finally:
            self.root.chmod(0o700)

        # If it cannot be opened at all, the page gets an answer it can show, and keeps the ride for later.
        app = server.make_server(0)
        self.addCleanup(app.server_close)
        threading.Thread(target=app.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(app.shutdown)
        local = f"127.0.0.1:{app.server_port}"

        def route(path, body=None):
            conn = HTTPConnection("127.0.0.1", app.server_port, timeout=2)
            try:
                headers = {} if body is None else {"Origin": "http://" + local, "Content-Type": "application/json"}
                conn.request("GET" if body is None else "POST", path, body and json.dumps(body).encode(), headers=headers)
                response = conn.getresponse()
                return response.status, json.loads(response.read())
            finally:
                conn.close()

        broken = mock.Mock(side_effect=sqlite3.OperationalError("disk I/O error"))
        with mock.patch.object(store, "connection", broken), mock.patch("builtins.print") as printed:
            for status, body in (route("/api/agenda"), route("/api/ride/test-session-01"), route("/api/ride", workout())):
                self.assertEqual(status, 503)
                self.assertIn("free disk space", body["error"])
            self.assertEqual(route("/api/health")[0], 200)
        self.assertEqual(printed.call_count, 3)
        self.assertRegex(printed.call_args[0][0], r"^20\d\d-\d\d-\d\d .*disk I/O error")
        self.assertEqual(route("/api/agenda")[0], 200)

    def test_strava_routes(self):
        secret = "s3cr3t" * 7
        calls = []

        def exchange(form):
            calls.append(form)
            if form.get("code") == "unreachable-code":
                raise OSError("down")
            if form.get("refresh_token") == "refused-token":
                return 400, {"message": "Bad Request"}
            return 200, {"access_token": "acc", "refresh_token": "ref", "expires_at": 99, "athlete": {"firstname": "Q"},
                         "scope": "read,activity:write"}

        self.assertIsNone(server.strava_keys(None))
        self.assertIsNone(server.strava_keys({"client_id": "12345"}))
        self.assertIsNone(server.strava_keys({"client_id": "abc", "client_secret": secret}))
        self.assertEqual(server.strava_keys({"client_id": 12345, "client_secret": secret})["client_id"], "12345")

        domain = "unit.example:9443"
        remote = {"Host": domain, "Tailscale-User-Login": "owner@example.test"}
        for keys in (None, {"client_id": "12345", "client_secret": secret}):
            app = server.make_server(0, domain=domain, owner="owner@example.test", strava=keys)
            app.strava.exchange = exchange
            self.addCleanup(app.server_close)
            threading.Thread(target=app.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
            self.addCleanup(app.shutdown)
            local = f"127.0.0.1:{app.server_port}"

            def route(path, headers=None, body=None):
                conn = HTTPConnection("127.0.0.1", app.server_port, timeout=2)
                try:
                    if body is not None:
                        headers = {"Origin": "http://" + local, "Content-Type": "application/json", **(headers or {})}
                    conn.request("POST" if body is not None else "GET", path,
                                 None if body is None else json.dumps(body).encode(), headers=headers or {})
                    response = conn.getresponse()
                    return response.status, response.read(), dict(response.getheaders())
                finally:
                    conn.close()

            status, body, headers = route("/api/strava/config")
            self.assertEqual((status, json.loads(body)), (200, {"ready": bool(keys)}))
            self.assertIn("connect-src 'self' https://www.strava.com;", headers["Content-Security-Policy"])
            status, _, headers = route("/api/strava/start?state=abcdefgh12")
            self.assertEqual(status, 302)
            token = route("/api/strava/token", body={"code": "abcdef0123456789"})
            if not keys:
                self.assertEqual(headers["Location"], "/strava.html?error=not_set_up")
                self.assertEqual(json.loads(token[1]), {"ok": False, "error": "not_set_up"})
                self.assertEqual(route("/strava.html")[0], 200)
                continue
            location = headers["Location"]
            self.assertTrue(location.startswith("https://www.strava.com/oauth/authorize?client_id=12345&"))
            self.assertIn("scope=read%2Cactivity%3Awrite%2Cactivity%3Aread_all&", location)
            self.assertIn("approval_prompt=auto", location)
            again = route("/api/strava/start?state=abcdefgh12&again=1")[2]["Location"]
            self.assertIn("approval_prompt=force", again)
            self.assertIn("redirect_uri=http%3A%2F%2F" + local.replace(":", "%3A") + "%2Fstrava.html", location)
            self.assertIn("state=abcdefgh12", location)
            self.assertNotIn(secret, location)
            location = route("/api/strava/start?state=abcdefgh12", remote)[2]["Location"]
            self.assertIn("redirect_uri=https%3A%2F%2Funit.example%3A9443%2Fstrava.html", location)
            self.assertEqual(route("/api/strava/start?state=BAD!")[2]["Location"], "/strava.html?error=not_set_up")
            self.assertEqual(route("/api/strava/start?state=abcdefgh12", {"Host": "evil.example"})[0], 403)
            self.assertEqual(route("/api/strava/start?state=abcdefgh12", {"Sec-Fetch-Site": "cross-site"})[0], 403)
            self.assertEqual(json.loads(token[1]), {"ok": True, "access": "acc", "refresh": "ref", "until": 99, "name": "Q",
                                                   "scope": "read,activity:write"})
            self.assertEqual(calls[-1], {"client_id": "12345", "client_secret": secret,
                                         "grant_type": "authorization_code", "code": "abcdef0123456789"})
            self.assertEqual(json.loads(route("/api/strava/token", body={"refresh": "abcdef0123456789"})[1])["ok"], True)
            self.assertEqual(calls[-1]["grant_type"], "refresh_token")
            for payload, error in (({"code": "x"}, "bad_request"), ({"code": "a&b=c" * 4}, "bad_request"),
                                   ({"code": "unreachable-code"}, "unreachable"),
                                   ({"refresh": "refused-token"}, "refused")):
                status, body, _ = route("/api/strava/token", body=payload)
                self.assertEqual(json.loads(body), {"ok": False, "error": error}, payload)
                self.assertNotIn(secret.encode(), body)
            self.assertEqual(route("/api/strava/token", {"Origin": "http://evil.example"}, {"code": "abcdef0123456789"})[0], 403)

            # A refusal from Strava lands in the server log in Strava's words, and nothing else does.
            report = {"stage": "upload", "status": 403, "message": "Forbidden\n<script>",
                      "errors": [{"resource": "Application", "field": "athletes", "code": "limit exceeded"}, "junk"],
                      "token": "acc-should-not-appear"}
            with mock.patch("builtins.print") as printed:
                status, body, _ = route("/api/strava/report", body=report)
            self.assertEqual((status, json.loads(body)), (200, {"ok": True}))
            line = printed.call_args[0][0]
            self.assertEqual(line, "Strava refused upload: status 403 message 'Forbiddenscript' "
                                   "errors [Application/athletes/limit exceeded]")
            self.assertNotIn("acc", line)
            self.assertEqual(route("/api/strava/report", body={"message": "x" * 9000})[0], 413)
            self.assertEqual(route("/api/strava/report", body={"status": 1}, headers={"Origin": "http://evil.example"})[0], 403)


class BurstTest(unittest.TestCase):
    def test_many_files_at_once(self):
        """A landscape asks for dozens of files at once. All have to wait their turn, even while the server is busy."""
        with tempfile.TemporaryDirectory() as home, patch.multiple(
            store, ROOT=Path(home), DB=Path(home) / "rides.sqlite"
        ):
            app = server.make_server(0)
            waiting = []
            try:
                # Nobody answers yet, so every connection has to fit in the queue.
                for _ in range(60):
                    waiting.append(socket.create_connection(app.server_address, timeout=2))
            finally:
                for connection in waiting:
                    connection.close()
                app.server_close()


if __name__ == "__main__":
    unittest.main()
