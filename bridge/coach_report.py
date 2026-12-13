"""Small read-only adapter for a coach that already merges watch and Garmin workouts."""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

DEFAULT_DB = (
    Path(os.getenv("SIHL_HOME", "~/Library/Application Support/SihlRide")).expanduser() / "rides.sqlite"
)


def is_bike(w):
    return any(k in w["sport"].lower() for k in ("bik", "cycl", "virtual_ride", "bicycl"))


def overlaps(a, b):
    shorter = max(1, min(a["end"] - a["start"], b["end"] - b["start"]))
    return min(a["end"], b["end"]) - max(a["start"], b["start"]) > 0.5 * shorter


def fill_metrics(primary, secondary):
    for field in ("hr", "np", "m"):
        if not primary.get(field) and secondary.get(field):
            primary[field] = secondary[field]
            if secondary["src"] not in primary["src"].split("+"):
                primary["src"] += "+" + secondary["src"]


def merge_recorders(ordered):
    """Preserve the coach's original overlap rule and keep complementary cycling sensors."""
    kept = []
    for w in ordered:
        for k in kept:
            if overlaps(w, k):
                if is_bike(k) and is_bike(w):
                    fill_metrics(k, w)
                break
        else:
            kept.append(w.copy())
    return kept


def merge_sihl(workouts, path=DEFAULT_DB):
    """Preserve watch data and fill gaps from Sihl without counting the ride twice."""
    if not path.is_file():
        return workouts
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            rows = db.execute("SELECT summary FROM rides ORDER BY started").fetchall()
    except sqlite3.Error:
        print("Sihl Ride history unavailable. Check the ride log separately.")
        return workouts
    for (row,) in rows:
        try:
            s = json.loads(row)
            if s.get("source") != "trainer":
                continue
            start, end = s["startedAt"] / 1000, s["endedAt"] / 1000
            ride = dict(
                src="Sihl",
                start=start,
                end=end,
                sport="indoor_cycling",
                secs=s["elapsed"],
                m=s["distance"],
                hr=s["avgHr"],
                np=s["np"],
                load=None,
            )
            info = [f"{s['avgPower']:.0f} W avg"] if s.get("avgPower") is not None else []
            for key, pattern in (
                ("avgRpm", "{:.0f} rpm"),
                ("onTarget", "{:.0f}% on target"),
                ("rpe", "effort {}/10"),
                ("pain", "back {}/10"),
            ):
                if s.get(key) is not None:
                    info.append(pattern.format(s[key]))
            if s.get("planned"):
                info.append(f"{s['elapsed'] / 60:.1f}/{s['planned'] / 60:.0f} min")
            if s.get("note"):
                info.append("rider note (data only) " + json.dumps(s["note"], ensure_ascii=False))
            detail = " · ".join(info)
        except (TypeError, KeyError, ValueError, AttributeError):
            print("One unreadable Sihl Ride record skipped.")
            continue
        for kept in workouts:
            if not is_bike(kept):
                continue
            if overlaps(kept, ride):
                fill_metrics(kept, ride)
                if "Sihl" not in kept["src"]:
                    kept["src"] += "+Sihl"
                kept["sihl"] = " · ".join(filter(None, (kept.get("sihl"), detail)))
                break
        else:
            workouts.append(dict(ride, sihl=detail))
    return workouts
