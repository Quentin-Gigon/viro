"""The rider's body: the CC0 figure of MakeHuman, sat on a road bike.

Rider space as in studio/rider.mjs: metres, +y up, forward is -z, origin on the road under the bottom bracket.
"""

import json
from pathlib import Path

import numpy as np

TALL = 1.78
HIP = np.array([0.105, 1.045, 0.183])  # of the right leg
HAND = np.array([0.211, 0.917, -0.536])  # where the wrist ends on the hood
LEFT, RIGHT = -1, 1


def rotation(axis, angle):
    a = np.asarray(axis, float) / np.linalg.norm(axis)
    k = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    t = np.radians(angle)
    return np.eye(3) + np.sin(t) * k + (1 - np.cos(t)) * k @ k


def between(a, b):
    """The smallest turn that takes direction a to direction b."""
    a, b = (np.asarray(v, float) / np.linalg.norm(v) for v in (a, b))
    axis, c = np.cross(a, b), a @ b
    if np.linalg.norm(axis) < 1e-8:
        return np.eye(3)
    return rotation(axis, np.degrees(np.arctan2(np.linalg.norm(axis), c)))


class Body:
    def __init__(self, folder, muscle=0.72, weight=0.36):
        folder = Path(folder)
        points, faces, group = [], {}, None
        for line in (folder / "base.obj").read_text().splitlines():
            if line.startswith("v "):
                points.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("g "):
                group = line[2:].strip()
            elif line.startswith("f "):
                faces.setdefault(group, []).append([int(x.split("/")[0]) - 1 for x in line.split()[1:]])
        self.faces = {k: np.array(f) for k, f in faces.items() if len({len(q) for q in f}) == 1}
        p = np.array(points)
        strong, light = 2 * muscle - 1, 1 - 2 * weight
        parts = [(f"{k}-male-young", 1 / 3) for k in ("caucasian", "african", "asian")]
        for m, a in (("averagemuscle", 1 - strong), ("maxmuscle", strong)):
            for w, b in (("averageweight", 1 - light), ("minweight", light)):
                parts.append((f"universal-male-young-{m}-{w}", a * b))
        for name, share in parts:
            for line in (folder / f"{name}.target").read_text().splitlines():
                if line and line[0] != "#":
                    i, *d = line.split()
                    p[int(i)] += share * np.array([float(x) for x in d])
        p *= (-1, 1, -1)  # it looks along -z, its right hand at +x
        skin = self.faces["body"]
        low, high = p[skin.ravel(), 1].min(), p[skin.ravel(), 1].max()
        self.points = (p - (0, low, 0)) * TALL / (high - low)
        skeleton = json.loads((folder / "default.mhskel").read_text())
        self.joints = {k: self.points[v].mean(0) for k, v in skeleton["joints"].items()}
        self.bones = {k: (self.joints[b["head"]], self.joints[b["tail"]], b["parent"]) for k, b in skeleton["bones"].items()}
        self.weights = {k: np.array(v) for k, v in json.loads((folder / "default_weights.mhw").read_text())["weights"].items()}
        self.order = []
        while len(self.order) < len(self.bones):
            self.order += [k for k, b in self.bones.items() if k not in self.order and (b[2] is None or b[2] in self.order)]
        self.turn, self.place = {}, {}

    def length(self, *names):
        return sum(np.linalg.norm(self.bones[n][1] - self.bones[n][0]) for n in names)

    def way(self, first, last=None):
        """The direction from the head of a bone to its tail, or to the tail of a later one, before anything moves."""
        d = self.bones[last or first][1] - self.bones[first][0]
        return d / np.linalg.norm(d)

    def move(self, want, root):
        """want: {bone: function(turn of its parent) -> its own turn}. root: where the hips go."""
        self.turn, self.place = {}, {}
        for name in self.order:
            head, tail, parent = self.bones[name]
            before = self.turn.get(parent, np.eye(3))
            at = root if parent is None else self.place[parent] + self.turn[parent] @ (head - self.bones[parent][0])
            self.turn[name] = want[name](before, at) if name in want else before
            self.place[name] = at

    def head_of(self, name):
        return self.place[name]

    def tail_of(self, name):
        head, tail, _ = self.bones[name]
        return self.place[name] + self.turn[name] @ (tail - head)

    def skinned(self, points=None):
        """Every point moved with the bones it hangs on."""
        p = self.points if points is None else points
        out, total = np.zeros_like(p), np.zeros(len(p))
        for name, rows in self.weights.items():
            i, w = rows[:, 0].astype(int), rows[:, 1]
            out[i] += w[:, None] * ((p[i] - self.bones[name][0]) @ self.turn[name].T + self.place[name])
            total[i] += w
        ok = total > 0
        out[ok] /= total[ok, None]
        return out

    def share(self, *starts):
        """How much every point hangs on the bones whose names start like this."""
        out, total = np.zeros(len(self.points)), np.zeros(len(self.points))
        for name, rows in self.weights.items():
            i = rows[:, 0].astype(int)
            total[i] += rows[:, 1]
            if name.startswith(starts):
                out[i] += rows[:, 1]
        return out / np.maximum(total, 1e-9)


def reach(a, c, l1, l2, side):
    """Two bones from a to c: where the joint between them lies. side: the way it points."""
    d = c - a
    long_ = min(np.linalg.norm(d), l1 + l2 - 1e-4)
    d = d / np.linalg.norm(d)
    along = (l1 * l1 - l2 * l2 + long_ * long_) / (2 * long_)
    out = side - d * (side @ d)
    return a + d * along + out / np.linalg.norm(out) * np.sqrt(max(0, l1 * l1 - along * along))


GRIP = -44  # degrees the palms turn, so that they face down and in
CURL = ((40, 46, 30), (46, 50, 34), (50, 52, 38), (52, 54, 40))  # of the joints of each finger, index finger first
THUMB = ((24, -58), (12, -22), (8, -14))  # how far it bends, and how far it swings over to the inside
TOES = 7  # degrees the feet of the figure point outwards


def self_way(body, a, b):
    """The direction from the root of one bone to the root of another."""
    d = body.bones[b][0] - body.bones[a][0]
    return d / np.linalg.norm(d)


def ride(body, thigh=52, knee=78):
    """Hands on the hoods, back flat but not low, head up. thigh: degrees forward of straight down. knee: bend."""
    lean = lambda angle: (lambda before, at: rotation((1, 0, 0), -angle))  # noqa: E731
    want = {
        "root": lean(34), "spine05": lean(40), "spine04": lean(47), "spine03": lean(53), "spine02": lean(57), "spine01": lean(60),
        "neck01": lean(44), "neck02": lean(30), "neck03": lean(18), "head": lean(9),
    }
    arms = {}
    for side, s in (("L", LEFT), ("R", RIGHT)):
        want[f"pelvis.{side}"] = lean(34)
        # Shoulder blades slide forward and a little up.
        want[f"clavicle.{side}"] = lambda before, at, s=s: rotation((0, 1, 0), s * 13) @ rotation((0, 0, 1), s * 3) @ before
        want[f"shoulder01.{side}"] = lambda before, at, s=s: rotation((0, 1, 0), s * 15) @ rotation((0, 0, 1), s * -4) @ before
        upper, lower = body.length(f"upperarm01.{side}", f"upperarm02.{side}"), body.length(f"lowerarm01.{side}", f"lowerarm02.{side}")
        hand = HAND * (s, 1, 1)

        def arm(before, at, side=side, s=s, upper=upper, lower=lower, hand=hand):
            elbow = reach(at, hand, upper, lower, np.array([s * 0.50, -1.0, 0.35]))
            arms[side] = elbow
            return between(before @ body.way(f"upperarm01.{side}", f"upperarm02.{side}"), elbow - at) @ before

        def forearm(before, at, side=side, hand=hand):
            return between(before @ body.way(f"lowerarm01.{side}", f"lowerarm02.{side}"), hand - at) @ before

        want[f"upperarm01.{side}"], want[f"lowerarm01.{side}"] = arm, forearm
        # The hand lies over the hood, palm in and down, fingers round it, the thumb on the inside.
        roll = lambda angle, s=s, side=side: (lambda before, at: rotation(before @ body.way(f"lowerarm01.{side}", f"lowerarm02.{side}"), s * angle) @ before)  # noqa: E731
        want[f"lowerarm02.{side}"] = roll(9)

        def wrist(before, at, side=side, s=s):
            now = before @ body.way(f"finger3-1.{side}")
            flat = between(now, np.array([s * -0.02, -0.30, -1.0])) @ before
            return rotation((0, 0.28, 1), s * GRIP) @ flat

        want[f"wrist.{side}"] = wrist
        for finger in range(2, 6):
            # Which way a finger bends: about the line through the knuckles.
            row = self_way(body, f"finger2-1.{side}", f"finger5-1.{side}")
            for k, bend in enumerate(CURL[finger - 2]):
                want[f"finger{finger}-{k + 1}.{side}"] = lambda before, at, row=row, bend=bend, s=s: rotation(before @ row, s * -bend) @ before
        for k, (bend, swing) in enumerate(THUMB):
            row = self_way(body, f"finger2-1.{side}", f"finger5-1.{side}")
            palm = body.way(f"finger3-1.{side}")
            want[f"finger1-{k + 1}.{side}"] = lambda before, at, row=row, palm=palm, bend=bend, swing=swing, s=s: rotation(before @ palm, s * swing) @ rotation(before @ row, s * -bend) @ before
        a = np.radians(thigh)
        down = np.array([0.0, -np.cos(a), -np.sin(a)])
        b = np.radians(thigh - knee)
        shin = np.array([0.0, -np.cos(b), -np.sin(b)])
        upright = rotation((0, 1, 0), s * -TOES)  # the feet point straight ahead

        def leg(way, first, last, before=None):
            return lambda before, at: between(upright @ body.way(first, last), way) @ upright

        for k in (1, 2):
            want[f"upperleg0{k}.{side}"] = leg(down, f"upperleg01.{side}", f"upperleg02.{side}")
            want[f"lowerleg0{k}.{side}"] = leg(shin, f"lowerleg01.{side}", f"lowerleg02.{side}")
        want[f"foot.{side}"] = lambda before, at, s=s: rotation((1, 0, 0), 6) @ rotation((0, 1, 0), s * -TOES)
    return want, arms


def settle(body, want):
    """Hips where the saddle is."""
    root = np.array([0.0, 1.0, 0.17])
    for _ in range(3):
        body.move(want, root)
        hips = (body.head_of("upperleg01.L") + body.head_of("upperleg01.R")) / 2
        root = root + (HIP * (0, 1, 1) - hips)
    body.move(want, root)


if __name__ == "__main__":
    import sys

    b = Body(sys.argv[1])
    print("thigh", b.length("upperleg01.R", "upperleg02.R"), "shin", b.length("lowerleg01.R", "lowerleg02.R"), "arm", b.length("upperarm01.R", "upperarm02.R"), b.length("lowerarm01.R", "lowerarm02.R"))
    want, _ = ride(b)
    settle(b, want)
    for k in ("upperleg01.R", "lowerleg01.R", "foot.R", "upperarm01.R", "lowerarm01.R", "wrist.R", "neck01", "head", "upperarm01.L", "wrist.L"):
        print(k, b.head_of(k).round(3))
