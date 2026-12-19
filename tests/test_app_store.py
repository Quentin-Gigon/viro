"""The Viro app keeps its own ride log (ios/Ride/RideStore.swift). It must accept, refuse and
summarise rides exactly as the server's bridge/store.py does. Needs a Mac with Swift; skipped elsewhere."""

import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bridge"))
import store


def ride(seed, seconds=240):
    """A plausible trainer ride with dropouts, pauses, missing sensors and workout blocks."""
    r = random.Random(seed)
    start = 0
    t, at, far, samples = 0, start, 0.0, []
    for i in range(seconds):
        gap = r.random() < 0.02
        t += r.choice([1, 1, 1, 2, 3]) if gap else 1
        at += (r.randrange(2, 400) if gap else 1) * 1000
        far += r.choice([0, 4.5, 7, 9.25])
        s = dict(t=t, at=at, distance=far)
        if r.random() > 0.05:
            s["watts"] = r.choice([0, 95, 150, 180.5, 210, 333])
        if r.random() > 0.3:
            s["hr"] = r.randrange(90, 180)
        if r.random() > 0.2:
            s["rpm"] = r.choice([0, 72, 88.5, 95])
        if r.random() > 0.4:
            s["target"] = r.choice([0, 100, 150, 200, None])
        if r.random() > 0.5:
            s["speed"] = r.choice([0, 6.5, 9, 12.25])
        if r.random() > 0.5:
            s["altitude"] = r.choice([-12, 408, 1760.5])
        if i % 60 == 0:
            s["block"] = f"  Block \t {i // 60}  "
        samples.append(s)
    samples[0]["watts"] = 150
    start = int(time.time() - 60) * 1000 - at - 2000  # The pauses are random, so date the ride from its end.
    at += start
    for s in samples:
        s["at"] += start
    data = dict(
        id=f"parity-ride-{seed:04d}",
        title="  Lake   loop ",
        courseName="Zürich Lakefront",
        route=r.choice(store.COURSES),
        mode=r.choice(store.MODES),
        source="trainer",
        elapsed=t,
        startedAt=start,
        endedAt=at + 2000,
        distance=far,
        ascent=r.choice([0, 12.5, 480]),
        samples=samples,
    )
    if seed % 2:
        data.update(workoutId="coach-2026-12-19", planned=1800, rpe=7, pain=0.5, note=" legs\n fine ")
    return data


def broken():
    """One fault per ride. The app must refuse each with the server's own words."""
    def change(**fields):
        return {**ride(1, 30), **fields}

    def sample(index, **fields):
        r = ride(1, 30)
        r["samples"][index].update(fields)
        return r

    def without(key):
        r = ride(1, 30)
        del r[key]
        return r

    return [
        change(source="demo"),
        change(id="short"),
        change(id="bad/../id-000"),
        change(startedAt=1000),
        change(startedAt="yesterday"),
        change(startedAt=True),
        change(endedAt=int(time.time() + 86400) * 1000),
        change(elapsed=0),
        change(elapsed=13 * 3600),
        change(distance=10**7),
        change(mode="race"),
        change(route="moon"),
        change(mode=None),
        change(samples=[]),
        change(samples="none"),
        change(samples=[1, 2, 3]),
        change(title="x" * 101),
        change(title=None),
        change(courseName=5),
        change(workoutId="w" * 101),
        change(planned=-1),
        change(ascent=60000),
        change(ascent=None),
        change(rpe=11),
        change(pain=-1),
        change(note="n" * 401),
        change(note=None),
        sample(3, t=0),
        sample(3, at=0),
        sample(3, distance=-1),
        sample(3, speed=70),
        sample(3, altitude=9500),
        sample(3, hr=10),
        sample(3, rpm=300),
        sample(3, watts=4000),
        sample(3, watts="150"),
        sample(3, target=2000),
        sample(3, block="b" * 49),
        sample(3, block=7),
        {**ride(1, 30), "samples": [dict(s, watts=0) for s in ride(1, 30)["samples"]]},
        without("id"),
        without("title"),
        without("startedAt"),
        without("samples"),
        without("ascent"),
        without("mode"),
    ]


def close(a, b):
    """Equal JSON, allowing the last bit of a float to differ."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(close(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(close(x, y) for x, y in zip(a, b))
    if type(a) in (int, float) and type(b) in (int, float):
        return abs(a - b) <= 1e-9 * max(1, abs(a), abs(b))
    return a == b


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("xcrun"), "Needs a Mac with Swift")
class AppStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.tool = Path(cls.folder.name) / "store-checks"
        build = subprocess.run(
            ["xcrun", "swiftc", "-swift-version", "5", "ios/Ride/RideStore.swift", "ios/Tests/StoreChecks.swift", "-o", str(cls.tool)],
            cwd=ROOT, capture_output=True, text=True,
        )
        if build.returncode:
            raise unittest.SkipTest("Swift could not build the check: " + build.stderr[-400:])

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def app(self, rides):
        done = subprocess.run([str(self.tool)], input=json.dumps(rides), capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        return json.loads(done.stdout)

    def server(self, data):
        """The same steps on the server's store, in an empty log."""
        with tempfile.TemporaryDirectory() as home:
            with mock.patch.object(store, "ROOT", Path(home)), mock.patch.object(store, "DB", Path(home) / "rides.sqlite"):
                store.initialize()
                try:
                    summary = store.save_ride(data)
                except (TypeError, KeyError, AttributeError):
                    return {"error": "Malformed ride"}
                except ValueError as error:
                    return {"error": str(error)}
                note = {**data, "note": "  second   thoughts ", "rpe": 3}
                return dict(
                    summary=summary,
                    samples=store.get_ride(summary["id"])["samples"],
                    again=store.save_ride(note),
                    listed=len(store.agenda()["history"]),
                    annotated=store.annotate(summary["id"], note),
                    deleted=store.delete_ride(summary["id"]),
                    after=len(store.agenda()["history"]),
                )

    def test_good_rides_match_the_server(self):
        rides = [ride(seed) for seed in range(12)] + [ride(99, 3700)]
        for data, answer in zip(rides, self.app(rides)):
            expected = self.server(data)
            self.assertIn("summary", expected, expected)
            self.assertNotIn("error", answer, answer)
            for key in expected:
                self.assertTrue(close(answer[key], expected[key]), f"{data['id']} {key}: {answer[key]} != {expected[key]}")

    def test_bad_rides_are_refused_in_the_same_words(self):
        rides = broken()
        for index, (data, answer) in enumerate(zip(rides, self.app(rides))):
            expected = self.server(data)
            self.assertIn("error", expected, f"case {index} was accepted by the server")
            self.assertEqual(answer, expected, f"case {index}")


if __name__ == "__main__":
    unittest.main()
