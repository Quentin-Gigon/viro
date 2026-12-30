"""Local-only storage for date-specific sessions and completed trainer rides."""

import json
import math
import os
import re
import sqlite3
import time
from contextlib import closing, contextmanager, suppress
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

ZONE = ZoneInfo(os.getenv("SIHL_TIMEZONE", "Europe/Zurich"))
ROOT = Path(os.getenv("SIHL_HOME", "~/Library/Application Support/SihlRide")).expanduser()
DB = ROOT / "rides.sqlite"
COURSES = (
    "zurich", "leman", "bielersee", "buchenegg", "chasseral", "scheidegg", "tremola", "alpine", "lanzarote",
    "aurora", "custom",
)
MODES = ("guided", "erg", "terrain", "observe")
MAX_SECONDS = 12 * 3600
ID = re.compile(r"[A-Za-z0-9_-]{8,80}")


def today():
    return datetime.now(ZONE).date()


def initialize():
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with connection() as db:
        # Ride logs up to 0.2.0 use a write-ahead log. SQLite then makes a helper file for every connection, so on a
        # nearly full disk even reading the log failed. If another program has it open, the next start changes it.
        with suppress(sqlite3.OperationalError):
            db.execute("PRAGMA journal_mode=DELETE").fetchall()
        db.executescript("""
          CREATE TABLE IF NOT EXISTS plans(day TEXT PRIMARY KEY, data TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS rides(
              id TEXT PRIMARY KEY, started INTEGER NOT NULL, summary TEXT NOT NULL, samples TEXT NOT NULL);
          CREATE INDEX IF NOT EXISTS by_time ON rides(started);
        """)
    DB.chmod(0o600)


@contextmanager
def connection():
    with closing(sqlite3.connect(DB, timeout=10)) as db, db:
        yield db


def require(test, message):
    if not test:
        raise ValueError(message)


def num(v, minimum, maximum, label="value", optional=False):
    if optional and v is None:
        return None
    require(type(v) in (int, float) and minimum <= v <= maximum and math.isfinite(v), f"Invalid {label}")
    return v


def short(value, length, label="text"):
    require(isinstance(value, str) and len(value) <= length, f"Invalid {label}")
    return " ".join(value.split())


def plan_record(p):
    """Allowlisted format. A hold can never contain an executable stale workout."""
    day = date.fromisoformat(p["date"]).isoformat()
    status = p["status"]
    require(status in ("ready", "pending", "rest", "other"), "Unknown plan status")
    record = dict(
        date=day,
        status=status,
        title=short(p["title"], 70),
        note=short(p.get("note", ""), 400),
        updated=int(time.time() * 1000),
    )
    require(record["title"], "A title is required")
    if status in ("rest", "other"):
        return record
    slot = p.get("slot", 1)
    require(type(slot) is int and 1 <= slot <= 9, "Session slot must be 1–9")
    mode = p.get("mode", "guided")
    route = p.get("route", "zurich")
    cap = num(p.get("cap", 400), 50, 800, "power limit")
    require(mode in MODES and route in COURSES[:-1], "Invalid mode or route")
    require(isinstance(p.get("steps"), list), "A list of steps is required")
    limited = p.get("limited", False)
    require(isinstance(limited, bool), "limited must be boolean")
    if limited:
        require(mode in ("guided", "observe"), "Limited rides require flat or sensor-only mode")
        require("cap" in p, "Give limited rides an explicit power ceiling")
    cadence = p.get("cadence")
    if cadence is not None:
        require(isinstance(cadence, list) and len(cadence) == 2, "Expected two cadence targets")
        num(cadence[0], 40, 140, "cadence")
        num(cadence[1], cadence[0], 150, "cadence")
    steps = []
    for raw in p["steps"]:
        require(type(raw["seconds"]) is int, "Give duration in whole seconds")
        target = num(raw["from"], 30, cap, "target")
        steps.append(
            dict(
                label=short(raw["label"], 48),
                seconds=num(raw["seconds"], 1, MAX_SECONDS, "duration"),
                **{"from": target},
                to=num(raw.get("to", target), 30, cap, "end target"),
                cue=short(raw.get("cue", ""), 180),
            )
        )
    duration = sum(s["seconds"] for s in steps)
    require(1 <= len(steps) <= 500 and 10 <= duration <= MAX_SECONDS, "Invalid workout length")
    record.update(
        mode=mode,
        route=route,
        cap=cap,
        limited=limited,
        steps=steps,
        cadence=cadence,
        slot=slot,
        hrLimit=num(p.get("hrLimit"), 70, 230, "heart-rate limit", True),
        id="coach-" + day + (f"-{slot}" if slot != 1 else ""),
        source="coach",
    )
    return record


def publish(p, expected=None):
    record = plan_record(p)
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT data FROM plans WHERE day=?", (record["date"],)).fetchone()
        prior = json.loads(previous[0]) if previous else None
        if expected is not None:
            require(expected == prior, "The session changed. Review today's plan before approving.")
        if prior:
            record["updated"] = max(record["updated"], prior["updated"] + 1)
        db.execute("INSERT OR REPLACE INTO plans VALUES(?,?)", (record["date"], json.dumps(record)))
    return record


def get_plan(day):
    with connection() as db:
        result = db.execute("SELECT data FROM plans WHERE day=?", (str(day),)).fetchone()
    return json.loads(result[0]) if result else None


def agenda():
    d = today()
    with connection() as db:
        rows = db.execute(
            "SELECT data FROM plans WHERE day BETWEEN ? AND ? ORDER BY day",
            (str(d), str(d + timedelta(days=7))),
        )
        plans = [json.loads(row[0]) for row in rows]
        rides = [
            json.loads(row[0])
            for row in db.execute("SELECT summary FROM rides ORDER BY started DESC LIMIT 100")
        ]
    return dict(
        date=str(d),
        today=next((p for p in plans if p["date"] == str(d)), None),
        upcoming=[p for p in plans if p["date"] > str(d)],
        history=rides,
    )


def metrics(samples):
    def average(field):
        values = [s[field] for s in samples if s.get(field) is not None]
        return round(mean(values), 1) if values else None

    watts = [s["watts"] for s in samples if s.get("watts") is not None]
    # One sample per active second. Reset rolling windows across missing telemetry.
    segment, total, fourth, count = [], 0, 0, 0
    last = None
    for s in samples:
        w = s.get("watts")
        if w is None or (last is not None and (s["t"] - last["t"] > 1.6 or s["at"] - last["at"] > 1800)):
            segment, total = [], 0
        last = s
        if w is None:
            continue
        segment.append(w)
        total += w
        if len(segment) > 30:
            total -= segment.pop(0)
        if len(segment) == 30:
            fourth += (total / 30) ** 4
            count += 1
    targeted = [s for s in samples if s.get("target") and s.get("watts") is not None]
    compliance = (
        round(
            100
            * sum(abs(s["watts"] - s["target"]) <= max(10, 0.1 * s["target"]) for s in targeted)
            / len(targeted)
        )
        if targeted
        else None
    )
    return dict(
        avgPower=average("watts"),
        avgHr=average("hr"),
        avgRpm=average("rpm"),
        peakPower=max(watts, default=None),
        np=round((fourth / count) ** 0.25) if count else None,
        onTarget=compliance,
        workKj=round(sum(watts) / 1000, 1),
    )


def feedback(values):
    return dict(
        rpe=num(values.get("rpe"), 1, 10, "effort", True),
        note=short(values.get("note", ""), 400),
    )


def save_ride(r):
    require(r.get("source") == "trainer", "Only trainer rides go to the coach")
    require(isinstance(r["id"], str) and ID.fullmatch(r["id"]), "Invalid ride ID")
    start = num(r["startedAt"], 1609459200000, (time.time() + 300) * 1000, "ride start")
    end = num(r["endedAt"], start, min(start + 86400000, (time.time() + 300) * 1000), "ride end")
    elapsed = num(r["elapsed"], 1, min(MAX_SECONDS, (end - start) / 1000 + 3), "active time")
    distance = num(r["distance"], 0, elapsed * 60 + 50, "distance")
    require(r["mode"] in MODES and r["route"] in COURSES, "Invalid mode or course")
    require(
        isinstance(r["samples"], list) and 1 <= len(r["samples"]) <= elapsed + 3, "Invalid sample count"
    )
    points = []
    blocks = 0
    for s in r["samples"]:
        prev = points[-1] if points else None
        point = dict(
            t=num(s["t"], prev["t"] + 0.05 if prev else 0, elapsed + 1, "sample time"),
            at=num(s["at"], prev["at"] if prev else start, end + 1000, "timestamp"),
            distance=num(
                s["distance"], prev["distance"] if prev else 0, distance + 1, "sample distance"
            ),
            speed=num(s.get("speed"), 0, 65, "speed", True),
            altitude=num(s.get("altitude"), -500, 9000, "altitude", True),
            hr=num(s.get("hr"), 20, 250, "heart rate", True),
            rpm=num(s.get("rpm"), 0, 250, "cadence", True),
            watts=num(s.get("watts"), 0, 3500, "power", True),
            target=num(s.get("target"), 0, 1500, "target", True),
        )
        if "block" in s:
            blocks += 1
            require(blocks <= 500, "Too many workout blocks")
            point["block"] = short(s["block"], 48)
        points.append(point)
    require(any((s["watts"] or 0) > 0 for s in points), "No measured pedal power")
    summary = dict(
        id=r["id"],
        title=short(r["title"], 100),
        source="trainer",
        mode=r["mode"],
        route=r["route"],
        courseName=short(r["courseName"], 100),
        workoutId=short(r.get("workoutId", ""), 100),
        planned=num(r.get("planned"), 0, MAX_SECONDS, "planned time", True),
        startedAt=start,
        endedAt=end,
        elapsed=elapsed,
        distance=distance,
        ascent=num(r["ascent"], 0, 50000, "elevation gain"),
        **metrics(points),
        **feedback(r),
    )
    with connection() as db:
        db.execute(
            "INSERT OR IGNORE INTO rides VALUES(?,?,?,?)",
            (summary["id"], start, json.dumps(summary), json.dumps(points, separators=(",", ":"))),
        )
        stored = json.loads(
            db.execute("SELECT summary FROM rides WHERE id=?", (summary["id"],)).fetchone()[0]
        )
        require(stored["startedAt"] == start, "Ride ID already in use")
        return stored


def annotate(ride_id, values):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT summary FROM rides WHERE id=?", (ride_id,)).fetchone()
        require(row, "Unknown ride")
        summary = {**json.loads(row[0]), **feedback(values)}
        db.execute("UPDATE rides SET summary=? WHERE id=?", (json.dumps(summary), ride_id))
    return summary


def delete_ride(ride_id):
    require(isinstance(ride_id, str) and ID.fullmatch(ride_id), "Invalid ride ID")
    with connection() as db:
        deleted = db.execute("DELETE FROM rides WHERE id=?", (ride_id,)).rowcount
    require(deleted, "Unknown ride")
    return dict(id=ride_id, deleted=True)


def get_ride(ride_id):
    with connection() as db:
        row = db.execute("SELECT summary,samples FROM rides WHERE id=?", (ride_id,)).fetchone()
    return dict(**json.loads(row[0]), samples=json.loads(row[1])) if row else None
