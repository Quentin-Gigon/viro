"""Grows trees and bushes and photographs them from all sides, for studio/survey/plants.bin.

    python tools/survey/plants.py FOLDER KEEP [JOBS]
        FOLDER holds the glTF models that boughs.py names, with 2k textures. Finished plants stay in KEEP, so that a
        second run goes on from there. JOBS is the number of workers, 6 if left out.

Every tree stands as it stands in the ride, with the sun where it always is, so its light and shade can be worked out
here. Far away the app shows the photographs. Near by it builds the same tree again, with a small picture per bough.
"""

import hashlib
import io
import math
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boughs  # noqa: E402
import daylight  # noqa: E402
import pack  # noqa: E402
import raster  # noqa: E402
import sprigs  # noqa: E402

DEST = Path(__file__).resolve().parents[2] / "studio/survey/plants.bin"
AROUND, HEIGHTS = 12, (8, 42)  # directions round the tree, and how far from above, in degrees
TILE = (160, 256)
CARD = 256
SUPER = 3
BARK = {"fir": 0, "leaf": 6, "feather": 7}

SPECIES = {
    "spruce0": {"grow": "conifer", "height": 22, "radius": 3.3, "bare": 0.02, "droop": 20, "seed": 1},
    "spruce1": {"grow": "conifer", "height": 25, "radius": 2.9, "bare": 0.05, "droop": 26, "seed": 2},
    "spruce2": {"grow": "conifer", "height": 13, "radius": 2.6, "bare": 0.0, "droop": 10, "seed": 3},
    "spruce3": {"grow": "conifer", "height": 24, "radius": 2.7, "bare": 0.3, "droop": 24, "seed": 4},
    "larch0": {"grow": "conifer", "height": 20, "radius": 3.4, "bare": 0.12, "droop": 6, "seed": 5, "airy": 1.7, "tint": (1.5, 1.35, 0.9)},
    "larch1": {"grow": "conifer", "height": 17, "radius": 2.7, "bare": 0.06, "droop": 12, "seed": 6, "airy": 1.6, "tint": (1.55, 1.35, 0.95)},
    "broad0": {"grow": "crown", "height": 17, "radius": 6.4, "trunk": 0.17, "lobes": 13, "bough": "leaf", "size": 2.0, "seed": 7},
    "broad1": {"grow": "crown", "height": 21, "radius": 5.6, "trunk": 0.2, "lobes": 14, "bough": "leaf", "size": 2.1, "seed": 8},
    "broad2": {"grow": "crown", "height": 12, "radius": 4.6, "trunk": 0.18, "lobes": 10, "bough": "leaf", "size": 1.7, "seed": 9},
    "broad3": {"grow": "crown", "height": 15, "radius": 5.6, "trunk": 0.2, "lobes": 11, "bough": "feather", "size": 0.66, "seed": 10, "tint": (0.8, 0.86, 0.8)},
    "poplar0": {"grow": "crown", "height": 24, "radius": 2.6, "trunk": 0.05, "lobes": 13, "bough": "leaf", "size": 1.7, "seed": 11, "column": True},
    # Young trees. A tall one made small would have leaves like a bonsai.
    "spruce4": {"grow": "conifer", "height": 5.0, "radius": 1.35, "bare": 0.0, "droop": 2, "seed": 15},
    "broad4": {"grow": "crown", "height": 6.0, "radius": 1.75, "trunk": 0.07, "lobes": 8, "bough": "leaf", "size": 0.95, "seed": 16},
    "broad5": {"grow": "crown", "height": 8.5, "radius": 2.9, "trunk": 0.12, "lobes": 9, "bough": "leaf", "size": 1.25, "seed": 17},
    "bush0": {"grow": "bush", "height": 3.0, "radius": 2.0, "bough": "leaf", "size": 1.05, "seed": 12},
    "bush1": {"grow": "bush", "height": 2.0, "radius": 1.8, "bough": "leaf", "size": 0.9, "seed": 13},
    "bush2": {"grow": "bush", "height": 4.2, "radius": 2.7, "bough": "leaf", "size": 1.3, "seed": 14, "count": 64},
}


def spin(azimuth, pitch, roll=0.0):
    """Turns +x to a direction: azimuth in degrees from +x towards +z, pitch up from level, roll about itself."""
    a, p, r = (math.radians(v) for v in (azimuth, pitch, roll))
    yaw = np.array([[math.cos(a), 0, -math.sin(a)], [0, 1, 0], [math.sin(a), 0, math.cos(a)]])
    up = np.array([[math.cos(p), -math.sin(p), 0], [math.sin(p), math.cos(p), 0], [0, 0, 1]])
    own = np.array([[1, 0, 0], [0, math.cos(r), -math.sin(r)], [0, math.sin(r), math.cos(r)]])
    return yaw @ up @ own


def aim(direction, roll=0.0):
    d = np.asarray(direction, float) / np.linalg.norm(direction)
    return spin(math.degrees(math.atan2(d[2], d[0])), math.degrees(math.asin(d[1])), roll)


@lru_cache(maxsize=1)
def stock(folder):
    """The boughs trees are made of. Fir branches are joined to fuller sprays, as a spruce has them."""
    return joined(folder)[:2]


@lru_cache(maxsize=1)
def fringe(folder):
    """The sprigs that boughs are made of near by: {name: thing}, and where they sit on each bough."""
    return sprigs.cut(boughs.library(folder)[1], joined(folder)[2], spin)


@lru_cache(maxsize=1)
def joined(folder):
    skins, found = boughs.library(folder)
    rng = np.random.default_rng(5)
    out = {k: v for k, v in found.items() if not k.startswith("fir")}
    made = {}
    for i, (main, wide) in enumerate((("fir0", 1.0), ("fir1", 1.1), ("fir2", 1.0), ("fir3", 0.9))):
        long_ = found[main][0][:, 0].max()
        parts = [found[main]]
        branches = made[f"spray{i}"] = [(main, np.eye(3), 1.0, np.zeros(3))]
        spine = found[main][0]
        for k, at in enumerate(np.linspace(0.12, 0.88, 13)):
            side = 1 if k % 2 else -1
            near = spine[np.abs(spine[:, 0] - at * long_) < 0.06]
            foot = np.array([at * long_, np.median(near[:, 1]) if len(near) else 0, 0])
            branch = f"fir{int(rng.integers(3, 6))}"
            points, uv, normals, faces, skin = found[branch]
            scale = wide * (0.95 - 0.62 * at) * rng.uniform(0.85, 1.15)
            turn = spin(side * rng.uniform(34, 62), rng.uniform(-38, -8), rng.uniform(-50, 50))
            parts.append((points * scale @ turn.T + foot, uv, normals @ turn.T, faces, skin))
            branches.append((branch, turn, scale, foot))
        out[f"spray{i}"] = boughs.join(parts)
    out["tip"] = found["fir5"]
    return raster.Skins(skins), out, made


def noise(rng, count):
    """A lumpy factor around 1 for directions on a circle."""
    a, b = rng.uniform(0, 2 * np.pi, count), rng.uniform(-1, 1, count) / np.arange(1, count + 1)
    return lambda t: 1 + sum(w * np.cos((k + 1) * t + s) for k, (s, w) in enumerate(zip(a, b))) * 0.12


class Wood:
    """The limbs of a crown, grown from the trunk to every bough.

    Boughs are joined one by one, the cheapest first. What counts is how long the new branch is, how far it has to turn
    away from the limb it leaves, and how far it is from there to the root (after Cuntz and others, 2010, "One rule to
    grow them all"). So limbs leave the trunk at many heights and fork on their way out, as they do in a real crown."""

    STEP = 0.4

    def __init__(self, trunk, first):
        """trunk: points from the ground up. No limb starts below point number `first`."""
        self.at, self.way = trunk, np.gradient(trunk, axis=0)
        self.way /= np.linalg.norm(self.way, axis=1, keepdims=True)
        self.back = np.arange(len(trunk)) - 1
        self.long = np.r_[0, np.cumsum(np.linalg.norm(np.diff(trunk, axis=0), axis=1))]
        self.room = np.where(np.arange(len(trunk)) < first, 0, 1)  # how many more branches may start here
        self.tips = []

    def join(self, rng, places, ways, stiff, pull, ends):
        """ways: how the branch lies where it arrives. ends: how many branches may go on from there."""
        left = list(range(len(places)))
        while left:
            d = places[left][:, None] - self.at[None]
            long = np.linalg.norm(d, axis=-1) + 1e-6
            ahead = (d * self.way).sum(-1) / long
            cost = long * (1 + stiff * (1 - ahead)) + pull * self.long + np.where(self.room > 0, 0, 1e9)
            i, q = np.unravel_index(np.argmin(cost), cost.shape)
            k = left.pop(int(i))
            self.branch(rng, int(q), places[k], ways[k], ends)

    def branch(self, rng, q, place, way, ends):
        start, long = self.at[q], np.linalg.norm(place - self.at[q])
        straight = (place - start) / max(long, 1e-6)
        out = 0.55 * self.way[q] + 0.65 * straight
        into = 0.7 * straight + 0.45 * way / np.linalg.norm(way)
        count = max(3, math.ceil(long / self.STEP) + 1)
        t = np.linspace(0, 1, count)[:, None]
        line = (2 * t**3 - 3 * t**2 + 1) * start + (t**3 - 2 * t**2 + t) * out * long + (3 * t**2 - 2 * t**3) * place + (t**3 - t**2) * into * long
        line += rng.normal(0, 0.03 * long, 3) * np.sin(np.pi * t) + rng.normal(0, 0.022 * long, 3) * np.sin(2 * np.pi * t)
        lie = np.gradient(line, axis=0)
        lie /= np.maximum(1e-9, np.linalg.norm(lie, axis=1, keepdims=True))
        n = len(self.at)
        self.at, self.way = np.vstack([self.at, line[1:]]), np.vstack([self.way, lie[1:]])
        self.back = np.r_[self.back, q, np.arange(n, n + count - 2)]
        self.long = np.r_[self.long, self.long[q] + np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
        self.room = np.r_[self.room, np.ones(count - 2, int), ends]
        self.room[q] -= 1
        self.tips.append(len(self.at) - 1)

    def limbs(self, tip, thick):
        """Lines with radii, the trunk first. All branches above a place together are as thick as the limb there."""
        n = len(self.at)
        carries = np.zeros(n)
        carries[self.tips] = 1
        for i in range(n - 1, 0, -1):
            carries[self.back[i]] += carries[i]
        radius = tip * np.maximum(carries, 1) ** (math.log(thick / tip) / math.log(carries[0]))
        radius = np.minimum(radius, thick)
        after = [[] for _ in range(n)]
        for i in range(1, n):
            after[self.back[i]].append(i)
        out, begin = [], [(0, None)]
        while begin:
            i, root = begin.pop(0)
            line, wide = ([self.at[root]], [min(radius[i], 0.8 * radius[root])]) if root is not None else ([], [])
            while True:
                line.append(self.at[i])
                wide.append(radius[i])
                if not after[i]:
                    break
                follow = max(after[i], key=lambda k: carries[k])
                begin += [(k, i) for k in after[i] if k != follow]
                i = follow
            # Below a fork a limb swells a little, so its thickness changes over half a metre or more.
            wide = np.convolve(np.pad(wide, 2, "edge"), [0.1, 0.23, 0.34, 0.23, 0.1], "valid")
            out.append(thinned(np.array(line), wide))
        return out


def thinned(line, wide):
    """A limb without the points that hardly change it."""
    keep = [0, len(line) - 1]

    def split(a, b):
        if b - a < 2:
            return
        t = np.linspace(0, 1, b - a + 1)[1:-1]
        off = np.linalg.norm(line[a + 1 : b] - (line[a] + (line[b] - line[a]) * t[:, None]), axis=1) + np.abs(wide[a + 1 : b] - (wide[a] + (wide[b] - wide[a]) * t))
        k = int(np.argmax(off / (0.012 + 0.16 * wide[a + 1 : b])))
        if off[k] > 0.012 + 0.16 * wide[a + 1 + k]:
            keep.append(a + 1 + k)
            split(a, a + 1 + k)
            split(a + 1 + k, b)

    split(0, len(line) - 1)
    keep = sorted(keep)
    return line[keep], wide[keep]


class Tree:
    """limbs: [(points, radii)], boughs: [(name, position, turn, scale)]"""

    def __init__(self, **how):
        self.how = how
        self.limbs, self.boughs = [], []
        getattr(self, how["grow"])(np.random.default_rng(how["seed"]), **{k: v for k, v in how.items() if k not in ("grow", "seed", "tint")})

    def conifer(self, rng, height, radius, bare, droop, airy=1.0):
        sway = rng.normal(0, 0.004, 2) * height
        line = np.array([[sway[0] * t * t, t * height * 0.985, sway[1] * t * t] for t in np.linspace(0, 1, 12)])
        thick = 0.05 + 0.0125 * height
        self.limbs.append((line, thick * (1 - np.linspace(0, 1, 12)) ** 0.9 + 0.012))
        at = lambda y: np.array([np.interp(y, line[:, 1], line[:, k]) for k in range(3)])  # noqa: E731
        lumpy = noise(rng, 5)
        y, turn = max(0.35, bare * height), 0.0
        while y < height * 0.965:
            f = (y / height - bare) / (1 - bare)
            reach = radius * (1 - f) ** 0.86 * min(1, 0.72 + 2.6 * f)
            for _ in range(int(rng.integers(6, 8)) if f < 0.8 else 5):
                turn += 137.5 + rng.normal(0, 14)
                own = max(0.28, reach * rng.uniform(0.78, 1.14) * lumpy(math.radians(turn)))
                pitch = -droop + (droop + 38) * f**1.35 + rng.normal(0, 5)
                name = f"spray{int(rng.integers(0, 4))}"
                self.boughs.append((name, at(y + rng.uniform(-0.12, 0.12)), spin(turn, pitch, rng.normal(0, 14)), own / 2.5))
            y += airy * (0.30 + 0.0085 * height) * rng.uniform(0.8, 1.2) * (1 - 0.4 * f)
        for k in range(3):
            self.boughs.append(("tip", at(height * (0.95 - 0.012 * k)), spin(120 * k + 20, 74 - 9 * k), 0.028 * height**0.8 + 0.1))

    def crown(self, rng, height, radius, trunk, lobes, bough, size, column=False):
        """A crown is a heap of lobes. Boughs cover the outside of each, and limbs grow to them from the trunk."""
        low = height * trunk
        middle, tall = (low + height) / 2 + 0.03 * height, (height - low) / 2
        balls = []
        for k in range(lobes):
            t = (k + 0.5) / lobes
            up = 1 - 2 * t
            turn = k * 2.399963 + rng.normal(0, 0.25)
            wide = math.sqrt(max(0, 1 - up * up)) ** (0.55 if column else 0.8)
            own = (0.40 if not column else 0.62) * radius * rng.uniform(0.72, 1.28)
            r = max(0, radius - own * 0.92) * wide * rng.uniform(0.74, 1.14)
            balls.append((np.array([r * math.cos(turn), middle + up * (tall - own * 0.86), r * math.sin(turn)]), own))
        balls.append((np.array([0, middle, 0]), radius * (0.55 if not column else 0.7)))
        # The trunk goes on into the crown, a little crooked, and gives off its limbs there.
        top = middle + (0.86 if column else 0.42) * tall
        t = np.linspace(0, 1, round(top / Wood.STEP) + 1)
        lean, sway = rng.normal(0, 0.012 * height, 2), rng.uniform(0, 2 * np.pi, 4)
        wave = [0.0045 * height * np.minimum(1, 2 * t) * (np.sin(7 * t + sway[k]) + 0.6 * np.sin(15 * t + sway[k + 2])) for k in (0, 1)]
        stem = np.column_stack([lean[0] * t + wave[0] - wave[0][0], top * t, lean[1] * t + wave[1] - wave[1][0]])
        wood = Wood(stem, int(np.searchsorted(stem[:, 1], low * 0.9)))
        inner = np.array([p for p, _ in balls[:-1]])
        wood.join(rng, inner, (inner - [0, 0, 0]) * [1, 0, 1] / radius + [0, 0.7, 0], 0.8, 0.9 if column else 0.4, 2)
        reach = size * (1.15 if bough == "leaf" else 3.5)
        ways = []
        for k, (place, own) in enumerate(balls):
            count = max(5, round(1.55 * 4 * math.pi * own * own / (reach * reach) * (1.0 if k < lobes else 0.5)))
            for i in range(count):
                up = 1 - 2 * (i + 0.5) / count
                turn = i * 2.399963 + k
                way = np.array([math.sqrt(1 - up * up) * math.cos(turn), up, math.sqrt(1 - up * up) * math.sin(turn)])
                spot = place + way * own * 0.62
                inside = min(np.linalg.norm(spot - p) / o for j, (p, o) in enumerate(balls) if j != k)
                if inside < 0.62 or (spot[1] < low + 0.1 * height and up < -0.4 and not column):
                    continue
                out = way + 0.55 * (spot - [0, middle, 0]) / radius + [0, 0.28, 0]
                name = f"{bough}{int(rng.integers(0, 5 if bough == 'leaf' else 4))}"
                self.boughs.append((name, spot, aim(out, rng.uniform(-180, 180)), size * rng.uniform(0.82, 1.2)))
                ways.append(out)
        wood.join(rng, np.array([b[1] for b in self.boughs]), np.array(ways), 0.9, 0.34, 1)
        self.limbs = wood.limbs(0.011 * size if bough == "leaf" else 0.03 * size, 0.05 + 0.0205 * height)
        self.limbs[0][1][:2] *= [1.3, 1.08]  # where the roots begin

    def bush(self, rng, height, radius, bough, size, count=46):
        """Many stems from one root, with leaves down to the grass."""
        for i in range(count):
            t = (i + 0.5) / count
            turn = i * 2.399963 + rng.normal(0, 0.2)
            up = math.radians(4 + 82 * (1 - t) ** 0.9)
            way = np.array([math.cos(up) * math.cos(turn), math.sin(up), math.cos(up) * math.sin(turn)])
            reach = np.linalg.norm(way * [radius, height, radius]) * (0.62 if i % 3 else 0.36) * rng.uniform(0.82, 1.1)
            spot = way * reach
            spot[1] = max(spot[1], 0.22 * size)
            if i % 2:
                self.limbs.append((np.array([[0, -0.05, 0], spot * [0.42, 0.62, 0.42], spot]), np.array([0.03, 0.021, 0.012])))
            self.boughs.append((f"{bough}{int(rng.integers(0, 5))}", spot, aim(way + [0, 0.35, 0], rng.uniform(-180, 180)), size * rng.uniform(0.8, 1.2)))


def tube(points, radii, skin, sides=9):
    """A limb as triangles, with bark that runs round it."""
    points, radii = np.asarray(points, float), np.asarray(radii, float)
    along = np.gradient(points, axis=0)
    along /= np.maximum(1e-9, np.linalg.norm(along, axis=1, keepdims=True))
    side = np.cross(along, [0.31, 0.2, 0.93])
    side /= np.linalg.norm(side, axis=1, keepdims=True)
    other = np.cross(along, side)
    a = np.linspace(0, 2 * np.pi, sides + 1)
    normal = side[:, None] * np.cos(a)[None, :, None] + other[:, None] * np.sin(a)[None, :, None]
    p = points[:, None] + normal * radii[:, None, None]
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    uv = np.stack(np.broadcast_arrays(a[None] / (2 * np.pi), d[:, None] / 2.2), -1)
    i, j = np.meshgrid(np.arange(len(points) - 1), np.arange(sides), indexing="ij")
    k = (i * (sides + 1) + j).ravel()
    faces = np.concatenate([np.column_stack([k, k + 1, k + sides + 1]), np.column_stack([k + 1, k + sides + 2, k + sides + 1])])
    return p.reshape(-1, 3), uv.reshape(-1, 2), normal.reshape(-1, 3), faces, np.full(len(faces), skin)


def things(tree, stocked):
    """Every part of a tree as triangles in the world."""
    how = tree.how
    bark = BARK[{"conifer": "fir"}.get(how["grow"], how.get("bough", "leaf"))]
    for points, radii in tree.limbs:
        yield tube(points, radii, bark)
    for name, place, turn, scale in tree.boughs:
        points, uv, normals, faces, skin = stocked[name]
        yield points @ (turn.T * scale) + place, uv, normals @ turn.T, faces, skin


@lru_cache(maxsize=2)
def grown(name, folder):
    return Tree(**SPECIES[name])


def extent(tree, stocked):
    """Half width and height of a tree, taken a little inside the last twigs."""
    points = np.concatenate([np.asarray(p) + (b[3] * stocked[b[0]][0][::97]) @ b[2].T for b in tree.boughs for p in [b[1]]])
    return float(np.quantile(np.hypot(points[:, 0], points[:, 2]), 0.998)), float(np.quantile(points[:, 1], 0.9998))


def look(azimuth, height):
    a, h = math.radians(azimuth), math.radians(height)
    return -np.array([math.cos(h) * math.sin(a), math.sin(h), math.cos(h) * math.cos(a)])


SKY = [(e, a) for e, n in ((12, 7), (38, 6), (66, 4)) for a in np.arange(n) * 360 / n + e]


def screen(job):
    """Depth of a tree seen from the sun or from a part of the sky."""
    name, folder, way = job
    skins, stocked = stock(folder)
    tree = grown(name, folder)
    wide, tall = extent(tree, stocked)
    size = 460
    view = raster.View(way, (0, 1, 0.001), (0, tall / 2, 0), size / (2.1 * math.hypot(wide, tall / 2)), (size, size))
    depth = raster.draw(view, things(tree, stocked), skins, plain=True)[0]
    return depth, view.turn, view.centre, view.scale


def photograph(job):
    """One side of a tree: colour, cover, share of sun and share of sky."""
    name, folder, azimuth, height, screens = job
    skins, stocked = stock(folder)
    tree = grown(name, folder)
    wide, tall = extent(tree, stocked)
    e = math.radians(height)
    w, h = 2 * wide, tall * math.cos(e) + 2 * wide * math.sin(e)
    size = (TILE[0] * SUPER, TILE[1] * SUPER)
    view = raster.View(look(azimuth, height), (0, 1, 0), (0, tall / 2, 0), (size[0] / w, size[1] / h), size)
    depth, rgb, facing, skin = raster.draw(view, things(tree, stocked), skins)
    return finish(view, depth, rgb, facing, skin, screens, tree.how.get("tint", (1, 1, 1)), SUPER)


def finish(view, depth, rgb, facing, skin, screens, tint, sup, leaves=(1, 3, 5)):
    on = depth > -1e8
    y, x = np.nonzero(on)
    places = view.back(np.column_stack([x + 0.5, y + 0.5, depth[on]]))
    normal = facing[on].astype(float)
    normal /= np.maximum(1e-6, np.linalg.norm(normal, axis=1, keepdims=True))
    normal *= np.where(normal @ view.turn[2] < 0, -1, 1)[:, None]  # leaves have two sides, and we see this one
    clear = [raster.lit(places, d, t, c, s, d.shape[1], d.shape[0], 0.05) for d, t, c, s in screens]
    leaf = np.isin(skin[on], leaves)
    face = normal @ daylight.RIDE
    sun = clear[0] * np.where(face > 0, face, np.where(leaf, -0.5 * face, 0))
    weight = np.array([math.cos(math.radians(e)) / n for e, n in ((12, 7), (38, 6), (66, 4)) for _ in range(n)])
    sky = sum(w * v for w, v in zip(weight / weight.sum(), clear[1:]))
    full = np.zeros((*depth.shape, 6), np.float32)
    full[on, 0] = 1
    full[on, 1:4] = rgb[on] * np.where(leaf[:, None], tint, 1)
    full[on, 4], full[on, 5] = sun, sky
    small = full.reshape(depth.shape[0] // sup, sup, depth.shape[1] // sup, sup, 6).mean((1, 3))
    cover = small[..., :1]
    small[..., 1:] /= np.maximum(cover, 1e-4)
    return small


def spread(tile, rounds=12):
    """Colour for the empty spots next to a leaf, so that no dark rim shows."""
    import cv2

    cover = tile[..., :1].copy()
    value = tile[..., 1:] * cover
    for sigma in (1.2, 3, 8, 30):
        soft = np.dstack([cv2.GaussianBlur(value[..., k], (0, 0), sigma) for k in range(value.shape[-1])])
        weight = cv2.GaussianBlur(cover[..., 0], (0, 0), sigma)[..., None]
        empty = cover < 0.02
        value = np.where(empty, soft / np.maximum(weight, 1e-5) * np.minimum(1, weight * 50), value)
        cover = np.where(empty, np.minimum(1, weight * 50), cover)
        value = np.where(empty, value, value)
    out = np.where(tile[..., :1] > 0.02, tile[..., 1:], value / np.maximum(cover, 1e-4))
    return np.concatenate([tile[..., :1], out], -1)


def avif(pixels, quality, chroma="4:2:0"):
    from PIL import Image

    out = io.BytesIO()
    Image.fromarray(pixels).save(out, "AVIF", quality=quality, speed=4, subsampling=chroma)
    return out.getvalue()


def sheets(tiles, columns):
    """Tiles side by side as two pictures: colour, and cover with sun and sky."""
    rows = [np.concatenate(tiles[i : i + columns], 1) for i in range(0, len(tiles), columns)]
    whole = np.concatenate(rows)
    colour = np.rint(daylight.display(whole[..., 1:4]) * 255).astype(np.uint8)
    light = np.rint(np.clip(np.dstack([whole[..., 0], whole[..., 4], whole[..., 5]]), 0, 1) * 255).astype(np.uint8)
    return colour, light


SIDES = (((0, -1, 0), (0, 0, -1)), ((0, 0, -1), (0, 1, 0)), ((-1, 0, 0), (0, 1, 0)))  # above, beside, from the tip


def card(job):
    """One side of a bough on its own: colour and cover, and the way its leaves face, in the card's own directions."""
    name, folder, k = job
    skins, stocked = stock(folder)
    thing = stocked[name] if name in stocked else fringe(folder)[0][name]
    low, high = bounds(thing[0]) if name in stocked else extremes(thing[0])
    way, up = SIDES[k]
    size = (CARD * 4, CARD * 4)
    view = raster.View(way, up, (low + high) / 2, 1, size)
    reach = np.abs(view.turn[:2] @ (high - low))
    view.scale = np.array(size) / reach
    depth, rgb, facing, skin = raster.draw(view, [thing], skins)
    on = depth > -1e8
    normal = facing @ view.turn.T * (1, -1, 1)
    normal *= np.where(normal[..., 2:] < 0, -1, 1)
    full = np.dstack([on, rgb, normal[..., :2] * 0.5 + 0.5]) * on[..., None]
    small = full.reshape(CARD, 4, CARD, 4, 6).mean((1, 3)).astype(np.float32)
    small[..., 1:] /= np.maximum(small[..., :1], 1e-4)
    return spread(small)


def bounds(points):
    low, high = np.quantile(points, 0.002, 0), np.quantile(points, 0.998, 0)
    low[0] = min(low[0], 0)
    return low, high


def extremes(points):
    return np.quantile(points, 0.004, 0), np.quantile(points, 0.996, 0)


def shaded(job):
    """Share of sun and of sky on every bough of a tree, as the mean over some of its leaves, and on every sprig."""
    name, folder, screens = job
    _, stocked = stock(folder)
    pieces, places = fringe(folder)
    tree = grown(name, folder)
    weight = np.array([math.cos(math.radians(e)) / n for e, n in ((12, 7), (38, 6), (66, 4)) for _ in range(n)])
    out, spots = [], []
    middle = {k: np.mean(extremes(v[0]), 0) for k, v in pieces.items()}
    reach = {k: np.ptp(extremes(v[0]), 0) * 0.3 for k, v in pieces.items()}
    corners = np.array([[0, 0, 0], [1, 0, 0], [-1, 0, 0], [0, 0, 1], [0, 0, -1]])
    for bough, place, turn, scale in tree.boughs:
        points = stocked[bough][0]
        p = (points[:: max(1, len(points) // 160)] * scale) @ turn.T + place
        clear = [raster.lit(p, d, t, c, s, d.shape[1], d.shape[0], 0.12).mean() for d, t, c, s in screens]
        out.append((clear[0], (weight * clear[1:]).sum() / weight.sum()))
        for piece, at, own, size in places[bough]:
            p = (middle[piece] + corners * reach[piece]) * size @ own.T + at
            spots.append(p * scale @ turn.T + place)
    spots = np.array(spots)
    clear = [raster.lit(spots.reshape(-1, 3), d, t, c, s, d.shape[1], d.shape[0], 0.1).reshape(-1, len(corners)).mean(1) for d, t, c, s in screens]
    fine = np.stack([clear[0], np.tensordot(weight / weight.sum(), np.array(clear[1:]), 1)])
    return np.array(out), np.rint(np.clip(fine, 0, 1) * 255).astype(np.uint8)


def recipe(tree, names, light):
    """What the app needs to build a tree from cards: the boughs with their places, and the limbs with their radii."""
    rows = []
    for (name, place, turn, scale), (sun, sky) in zip(tree.boughs, light):
        rows.append([names.index(name), *place, *(turn[:, 0]), *(turn[:, 1]), scale, sun, sky])
    line = [[len(p)] + [0] * 3 for p, _ in tree.limbs], [[*q, w] for p, r in tree.limbs for q, w in zip(p, r)]
    return np.array(rows, np.float32), np.array(line[0], np.float32), np.array(line[1], np.float32)


def main(folder, keep, jobs=6):
    folder, keep = str(Path(folder).resolve()), Path(keep)
    keep.mkdir(parents=True, exist_ok=True)
    _, stocked = stock(folder)
    names = sorted(stocked)
    blocks = {}
    header = {"tile": TILE, "around": AROUND, "heights": HEIGHTS, "columns": 8, "card": CARD, "plants": [], "boughs": [], "sprigs": []}
    with ProcessPoolExecutor(jobs) as pool:
        for name in names:
            low, high = bounds(stocked[name][0])
            header["boughs"].append({"name": name, "low": low.round(3).tolist(), "high": high.round(3).tolist()})
        cards = list(pool.map(card, [(name, folder, k) for name in names for k in range(3)]))
        colour, facing = sheets(cards, 7)
        header["cards"] = [7, len(cards) // 7]
        blocks["cards"], blocks["facing"] = avif(colour, 60), avif(facing, 55, "4:4:4")
        # The same for sprigs, seen from above only, and where they sit on each bough.
        pieces, places = fringe(folder)
        own = sorted(pieces)
        for name in own:
            low, high = extremes(pieces[name][0])
            header["sprigs"].append({"name": name, "low": low.round(3).tolist(), "high": high.round(3).tolist()})
        colour, facing = sheets(list(pool.map(card, [(name, folder, 0) for name in own])), 6)
        blocks["sprigs"], blocks["leaning"] = avif(colour, 58), avif(facing, 52, "4:4:4")
        rows = [[own.index(piece), *at, *turn[:, 0], *turn[:, 1], size] for name in names for piece, at, turn, size in places[name]]
        header["seats"] = [len(places[name]) for name in names]
        blocks["seats"] = pack.squeeze(np.array(rows, "<f4").tobytes())
        print("cards", len(cards), *(len(blocks[k]) // 1000 for k in ("cards", "facing", "sprigs", "leaning", "seats")), "kB", flush=True)
        for name in SPECIES:
            way = ("wood",) if SPECIES[name]["grow"] == "crown" else ()  # to be changed when a tree grows in another way
            stamp = lambda *more: hashlib.sha1(repr((SPECIES[name], TILE, AROUND, HEIGHTS, SUPER, *way, *more)).encode()).hexdigest()[:8]  # noqa: E731,B023
            done, lit = keep / f"{name}-{stamp()}.pickle", keep / f"{name}-{stamp('sprigs 2')}-glow.pickle"
            tree = grown(name, folder)
            wide, tall = extent(tree, stocked)
            if not done.exists() or not lit.exists():
                ways = [-daylight.RIDE] + [look(a, e) for e, a in SKY]
                screens = list(pool.map(screen, [(name, folder, w) for w in ways]))
                light, fine = pool.submit(shaded, (name, folder, screens)).result()
                lit.write_bytes(pack.squeeze(fine.tobytes()))
            if not done.exists():
                work = [(name, folder, a * 360 / AROUND, e, screens) for e in HEIGHTS for a in range(AROUND)]
                tiles = [spread(t) for t in pool.map(photograph, work)]
                colour, shade = sheets(tiles, 8)
                boughs_, counts, line = recipe(tree, names, light)
                mine = {f"colour-{name}": avif(colour, 56), f"light-{name}": avif(shade, 50, "4:4:4")}
                mine[f"tree-{name}"] = pack.squeeze(np.concatenate([boughs_.ravel(), counts.ravel(), line.ravel()]).astype("<f4").tobytes())
                # Mean colour as the aerial photo would see it, to match single trees with it.
                top = tiles[AROUND:]
                weight = np.concatenate([t[..., 0].ravel() for t in top])
                seen = np.concatenate([(t[..., 1:4] * (0.75 * t[..., 4:5] / daylight.RIDE[1] + 0.25 * t[..., 5:6])).reshape(-1, 3) for t in top])
                entry = {
                    "name": name, "wide": round(wide, 3), "tall": round(tall, 3), "boughs": len(boughs_), "limbs": len(counts), "line": len(line),
                    "mean": ((seen * weight[:, None]).sum(0) / weight.sum()).round(4).tolist(), "tint": SPECIES[name].get("tint", (1, 1, 1)),
                }
                done.write_bytes(pickle.dumps((mine, entry)))
            mine, entry = pickle.loads(done.read_bytes())
            mine[f"glow-{name}"] = lit.read_bytes()
            header["plants"].append(entry)
            blocks.update(mine)
            sizes = [len(blocks[f"{k}-{name}"]) // 1000 for k in ("colour", "light", "tree", "glow")]
            print(name, f"{wide:.1f} x {tall:.1f} m", len(tree.boughs), "boughs", *sizes, "kB", flush=True)
    return header, blocks


if __name__ == "__main__":
    data = pack.container(*main(sys.argv[1], sys.argv[2], *map(int, sys.argv[3:])))
    DEST.write_bytes(data)
    print(DEST, len(data) // 1000, "kB")
