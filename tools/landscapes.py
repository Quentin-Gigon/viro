#!/usr/bin/env python3
"""Fetch the real landscapes of the courses. They are too large for git.

    python3 tools/landscapes.py              fetch what is missing or out of date, for all courses
    python3 tools/landscapes.py tremola      the same for some courses only
    python3 tools/landscapes.py --check      only say what is missing or out of date
    python3 tools/landscapes.py --pack DIR TAG    for maintainers: pack the landscapes that were built anew on this
                                                  computer into DIR, to be published under TAG (docs/release.md)

Each landscape is a zip file in a GitHub release. studio/survey/packs.json says where the one is that belongs to this
version of Viro, with its checksum. A course without its landscape uses drawn scenery, so Viro also works without this.
A landscape that was built on this computer is never replaced. Needs Python 3.9 or later and nothing else.
"""

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

SURVEY = Path(__file__).resolve().parents[1] / "studio" / "survey"
RELEASES = "https://github.com/Quentin-Gigon/viro/releases/download/"
MARK = ".pack"  # in each fetched landscape: the checksum of the zip file it came from
FILE = re.compile(r"course\.json|(?:road|things|[1-4]-\d{1,5}-\d{1,5})\.bin")


def digest(path):
    found = hashlib.sha256()
    with open(path, "rb") as f:
        for part in iter(lambda: f.read(1 << 20), b""):
            found.update(part)
    return found.hexdigest()


def state(folder, pack):
    """What a landscape here is, compared with the one that belongs to this version."""
    if not (folder / "course.json").exists():
        return "missing"
    mark = folder / MARK
    if not mark.exists():
        return "own"
    return "ready" if mark.read_text().strip() == pack["sha256"] else "old"


def download(url, target, size, report):
    """Copies a file from the network. Returns its checksum."""
    found, done = hashlib.sha256(), 0
    with urllib.request.urlopen(url, timeout=60) as reply, open(target, "wb") as out:  # noqa: S310
        for part in iter(lambda: reply.read(1 << 20), b""):
            done += len(part)
            if done > size:
                raise ValueError(f"{url} is larger than it should be")
            found.update(part)
            out.write(part)
            report(done)
    return found.hexdigest()


def unpack(archive, folder):
    with zipfile.ZipFile(archive) as z:
        names = [i.filename for i in z.infolist()]
        if len(set(names)) != len(names) or not all(FILE.fullmatch(n) for n in names) or "course.json" not in names:
            raise ValueError(f"{archive.name} does not hold a landscape")
        z.extractall(folder)


def fetch(course, pack, survey=SURVEY, report=lambda done: None):
    """Fetches one landscape and puts it in place of the old one, or leaves everything as it was."""
    room = shutil.disk_usage(survey).free
    if room < 2 * pack["bytes"] + 500_000_000:
        raise OSError(f"Not enough room: {room // 1_000_000} MB left on this disk")
    with tempfile.TemporaryDirectory(prefix=".fetch-", dir=survey) as work:
        work = Path(work)
        archive, fresh = work / "pack.zip", work / course
        if download(pack["url"], archive, pack["bytes"], report) != pack["sha256"]:
            raise ValueError(f"The landscape of {course} arrived damaged. Please try again")
        unpack(archive, fresh)
        (fresh / MARK).write_text(pack["sha256"] + "\n")
        folder = survey / course
        if folder.exists():
            folder.rename(work / "old")
        fresh.rename(folder)


def pack(course, target, source, survey=SURVEY):
    """One zip file for a landscape, the same every time. The files in it are compressed already."""
    files = sorted(p for p in (survey / course).iterdir() if FILE.fullmatch(p.name))
    draft = target / f".{course}.zip"
    with zipfile.ZipFile(draft, "w", zipfile.ZIP_STORED) as z:
        for path in files:
            z.writestr(zipfile.ZipInfo(path.name, (2020, 1, 1, 0, 0, 0)), path.read_bytes())
    checksum = digest(draft)
    archive = target / f"landscape-{course}-{checksum[:8]}.zip"
    draft.replace(archive)
    return {"url": source + archive.name, "bytes": archive.stat().st_size, "sha256": checksum}


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("courses", nargs="*")
    a.add_argument("--check", action="store_true")
    a.add_argument("--pack", nargs=2, metavar=("DIR", "TAG"))
    a = a.parse_args()
    listed = SURVEY / "packs.json"
    known = json.loads(listed.read_text())
    if a.pack:
        target = Path(a.pack[0])
        target.mkdir(parents=True, exist_ok=True)
        for course in a.courses or sorted(p.parent.name for p in SURVEY.glob("*/course.json")):
            made = pack(course, target, RELEASES + a.pack[1] + "/")
            size = f"{made['bytes'] // 1_000_000} MB"
            if made["sha256"] == known.get(course, {}).get("sha256"):
                (target / made["url"].rsplit("/", 1)[1]).unlink()
                print(f"{course}: published already, {size}")
            else:
                known[course] = made
                print(f"{course}: {made['url'].rsplit('/', 1)[1]}, {size}")
        listed.write_text(json.dumps(dict(sorted(known.items())), indent=2) + "\n")
        return 0
    unknown = sorted(set(a.courses) - set(known))
    if unknown:
        raise ValueError(f"No landscape for {', '.join(unknown)}. There is one for {', '.join(known)}")
    missing = 0
    for course, wanted in known.items():
        if a.courses and course not in a.courses:
            continue
        now, size = state(SURVEY / course, wanted), wanted["bytes"] // 1_000_000
        if now in ("ready", "own"):
            print(f"{course}: {'here' if now == 'ready' else 'built on this computer, kept'}")
        elif a.check:
            missing += 1
            print(f"{course}: {'out of date' if now == 'old' else 'missing'} ({size} MB)")
        else:
            shown = lambda done: print(f"\r{course}: {done // 1_000_000} of {size} MB", end="", flush=True)  # noqa: E731,B023
            fetch(course, wanted, report=shown if sys.stdout.isatty() else lambda done: None)
            print(f"\r{course}: fetched, {size} MB    ")
    return 1 if missing else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as problem:
        sys.exit(f"{problem}")
