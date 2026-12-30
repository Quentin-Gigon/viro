import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import landscapes  # noqa: E402


class LandscapeTests(unittest.TestCase):
    def setUp(self):
        self.box = tempfile.TemporaryDirectory()
        self.addCleanup(self.box.cleanup)
        self.root = Path(self.box.name)
        self.built, self.packs, self.here = (self.root / n for n in ("built", "packs", "here"))
        for folder in (self.built / "pass", self.packs, self.here):
            folder.mkdir(parents=True)
        self.write(self.built / "pass", "first")
        self.source = self.packs.as_uri() + "/"
        self.pack = landscapes.pack("pass", self.packs, self.source, self.built)

    def write(self, folder, text):
        (folder / "course.json").write_text(json.dumps({"id": text}))
        for name in ("road.bin", "things.bin", "1-2688-1153.bin", "4-42-17.bin"):
            (folder / name).write_bytes(text.encode() * 100)
        (folder / "notes.txt").write_text("not part of a landscape")

    def test_a_landscape_arrives_as_it_was_packed(self):
        self.assertEqual(landscapes.state(self.here / "pass", self.pack), "missing")
        landscapes.fetch("pass", self.pack, self.here)
        self.assertEqual(landscapes.state(self.here / "pass", self.pack), "ready")
        names = sorted(p.name for p in (self.here / "pass").iterdir())
        self.assertEqual(names, [".pack", "1-2688-1153.bin", "4-42-17.bin", "course.json", "road.bin", "things.bin"])
        self.assertEqual((self.here / "pass/road.bin").read_bytes(), (self.built / "pass/road.bin").read_bytes())
        self.assertEqual([p.name for p in self.here.iterdir()], ["pass"])

    def test_the_same_landscape_makes_the_same_file(self):
        self.assertEqual(landscapes.pack("pass", self.packs, self.source, self.built), self.pack)

    def test_a_newer_landscape_replaces_the_old_one_whole(self):
        landscapes.fetch("pass", self.pack, self.here)
        self.write(self.built / "pass", "second")
        (self.built / "pass/4-42-17.bin").unlink()
        newer = landscapes.pack("pass", self.packs, self.source, self.built)
        self.assertEqual(landscapes.state(self.here / "pass", newer), "old")
        landscapes.fetch("pass", newer, self.here)
        self.assertEqual(landscapes.state(self.here / "pass", newer), "ready")
        self.assertFalse((self.here / "pass/4-42-17.bin").exists())

    def test_one_that_was_built_here_is_told_apart(self):
        self.assertEqual(landscapes.state(self.built / "pass", self.pack), "own")

    def test_a_damaged_file_changes_nothing(self):
        landscapes.fetch("pass", self.pack, self.here)
        archive = self.packs / self.pack["url"].rsplit("/", 1)[1]
        whole = archive.read_bytes()
        for damaged in (whole[:-10], whole[:200] + b"x" + whole[201:], whole + b"more"):
            archive.write_bytes(damaged)
            with self.assertRaises(ValueError):
                landscapes.fetch("pass", self.pack, self.here)
        self.assertEqual(landscapes.state(self.here / "pass", self.pack), "ready")
        self.assertEqual([p.name for p in self.here.iterdir()], ["pass"])

    def test_nothing_is_written_outside_the_landscape(self):
        for name in ("../escape.bin", "/tmp/road.bin", "sub/road.bin", "run.py", "..\\road.bin"):
            archive = self.packs / "bad.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("course.json", "{}")
                z.writestr(name, "x")
            bad = {"url": self.source + "bad.zip", "bytes": archive.stat().st_size, "sha256": landscapes.digest(archive)}
            with self.assertRaises(ValueError, msg=name):
                landscapes.fetch("pass", bad, self.here)
        self.assertEqual(list(self.here.iterdir()), [])
        self.assertFalse((self.root / "escape.bin").exists())


if __name__ == "__main__":
    unittest.main()
