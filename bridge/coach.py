#!/usr/bin/env python3
"""Send a dated ride to Viro without exposing the coach's files over HTTP."""

import argparse
import json
import sys
from datetime import date, timedelta

import store


def parse_day(value):
    if value in ("today", "tomorrow"):
        return str(store.today() + timedelta(days=int(value == "tomorrow")))
    return date.fromisoformat(value).isoformat()


def parse_step(value):
    # Seconds @ start watts [- end watts] / label [/ cue]
    numbers, label, *cue = value.split("/", 2)
    seconds, watts = numbers.split("@")
    watts = list(map(int, watts.split("-")))
    if len(watts) not in (1, 2):
        raise ValueError("Use seconds@start-end/Label/optional cue")
    return {
        "seconds": int(seconds),
        "from": watts[0],
        "to": watts[-1],
        "label": label,
        "cue": cue[0] if cue else "",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for name in ("ride", "rest", "other", "approve", "show"):
        sub = subs.add_parser(name)
        sub.add_argument("date", type=parse_day, help="YYYY-MM-DD, today or tomorrow in Zürich")
        if name in ("ride", "rest", "other"):
            sub.add_argument("title")
            sub.add_argument("--note", default="")
        if name == "ride":
            sub.add_argument("steps", nargs="+", type=parse_step, metavar="300@90-120/Warm-up/Cue")
            sub.add_argument("--mode", choices=store.MODES, default="guided")
            sub.add_argument("--route", choices=store.COURSES[:-1], default="zurich")
            sub.add_argument("--cap", type=int)
            sub.add_argument("--cadence", type=lambda v: list(map(int, v.split("-"))))
            sub.add_argument("--hr-limit", type=int, dest="hrLimit")
            sub.add_argument("--limited", action="store_true")
            sub.add_argument("--pending", action="store_true")
            sub.add_argument(
                "--slot",
                type=int,
                default=1,
                help="Keep slot 1 for edits. Use 2 for a separate second session.",
            )
    subs.add_parser("json", help="Read one dated workout object from standard input")
    args = vars(parser.parse_args())
    store.initialize()
    action = args.pop("action")
    if action == "show":
        record = store.get_plan(args["date"])
    elif action == "approve":
        existing = store.get_plan(args["date"])
        if not existing or existing["status"] != "pending":
            raise ValueError("No pending ride on that date")
        if args["date"] != str(store.today()):
            raise ValueError("Only today's pending workout can be cleared")
        record = store.publish(dict(existing, status="ready"), expected=existing)
    elif action == "json":
        record = store.publish(json.load(sys.stdin))
    else:
        if action == "ride":
            args["status"] = "pending" if args.pop("pending") else "ready"
        else:
            args["status"] = action
        record = store.publish({k: v for k, v in args.items() if v is not None})
    print(json.dumps(record, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, TypeError) as error:
        sys.exit("Viro could not save the session. " + str(error))
