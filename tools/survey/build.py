"""Build the real landscape along a course from survey data. See studio/survey/README.md.

    python tools/survey/build.py --cache DIR --course tremola [--only road,things,1,2,3,4] [--squares 2686-1155]
"""

import argparse
import io
import json
import math
import os
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]

import cadastre  # noqa: E402
import daylight  # noqa: E402
import ground  # noqa: E402
import houses  # noqa: E402
import kinds  # noqa: E402
import osm  # noqa: E402
import pack  # noqa: E402
import pavements  # noqa: E402
import register  # noqa: E402
import road as roads  # noqa: E402
import sources  # noqa: E402
import stand  # noqa: E402
import stones  # noqa: E402
import surface  # noqa: E402
import things  # noqa: E402
import tlm  # noqa: E402
import view  # noqa: E402
import vines  # noqa: E402
from build_routes import ROADS, decode_line  # noqa: E402

DEST = roads.ROOT / "studio/survey"
SIDE = {1: 1000, 2: 4000, 3: 16000, 4: 64000}
VIEWS = {20: 9000, 80: 48000, 400: 170000}  # size of the cells in which visibility is worked out, and how far
REACH = {1: 950, 2: 7500, 3: 42000, 4: 170000}  # squares in view from nearer than this get this level
CLOSE = {"lanzarote": 600}  # the same for level 1 of a long course
PIXELS = 2048
SHADE = 512
VINES_REACH = 420  # metres from the course within which vines stand in their rows
WIND = {"leman": 1.1, "bielersee": 1.0, "lanzarote": 2.0}  # how rough water is, 0.55 for a small lake in the mountains
# What the air takes away on top of clear air: salt and dust of the Sahara, or the haze of a summer day in the mountains.
MIST = {"lanzarote": 4.5e-5, "tremola": 1e-4, "scheidegg": 1e-4, "chasseral": 1e-4}  # else 3e-5
REGION = {"leman": "lake", "tremola": "south", "chasseral": "jura", "lanzarote": "canary"}  # what houses look like there. The rest is "land".
LARCHES = {"tremola": 0.45, "alpine": 0.4, "scheidegg": 0.05}  # share of larches among the conifers higher up
QUALITY = {1: 55, 2: 54, 3: 52, 4: 50}
# Where the sun stands, clockwise from north: the time of day when it lights what one sees ahead.
MORNING, SUN = 140, {"tremola": 138, "scheidegg": 110, "chasseral": 150, "leman": 215, "bielersee": 150, "lanzarote": 150}


# In 2024 the Jura and the lakes at its foot were photographed in early spring: bare woods and straw-coloured pastures. Here
# the land has its colours from the photos of the summer before that, 2021. The road is measured in the newest ones.
SUMMER = {"chasseral": 2023, "bielersee": 2023}


# Where the mapped line runs beside the road, too far off to find it in the photo: (metres along, metres to the right) read
# from the photo.
SHIFTED = {
    "lanzarote": (
        ((116440, 0), (116480, -1.8), (116520, -2.5), (116560, -3.4), (116600, -4.3), (116660, -4.0), (116720, -5.1), (116760, -4.0),
         (116780, -2.8), (116820, -2.2), (116850, -1.3), (116890, 0)),
        ((133480, 0), (133555, 0.4), (133580, 1.9), (133620, 3.6), (133650, 4.7), (133680, 5.1), (133830, 5.1), (133860, 4.6),
         (133900, 3.9), (133920, 3.2), (134000, 3.0), (134060, 0)),
    ),
}
# Where the mapped line lies up to 11 m beside the road, and the axis of swissTLM3D on it: from and to in metres along.
BESIDE = {"chasseral": ((10440, 10790),)}
# Where the mapped line cuts across a roundabout that is newer than itself: from and to in metres along, and the way round,
# east and north, read from the photo.
ROUND = {
    "lanzarote": (
        (17562, 17670, (
            (626184.2, 3202306.5), (626187.2, 3202314), (626190.9, 3202321.3), (626193.3, 3202331), (626193, 3202340), (626189.6, 3202348.6),
            (626184, 3202355.4), (626176.6, 3202360.6), (626168, 3202363.2), (626159.2, 3202363.1), (626150.8, 3202360.5), (626143.5, 3202355.4),
            (626138, 3202348.6), (626133.9, 3202341), (626128.9, 3202333.2),
        )),
    ),
}
# Where palms and planted kerbs beside the road mislead the search for its edges: (metres along, left, right) of the line,
# read from the photo.
HELD = {
    "lanzarote": (
        ((2470, -2.7, 4.9), (2490, -4.6, 5.0), (2520, -4.7, 5.0), (2545, -4.8, 4.7), (2580, -4.9, 4.5), (2610, -5.2, 4.2), (2625, -5.3, 3.8),
         (2650, -5.3, 3.6), (2680, -5.3, 3.7), (2700, -5.2, 3.9), (2740, -4.8, 4.3), (2765, -4.6, 5.0), (2790, -4.6, 5.1)),
        ((60730, -3.5, 3.5), (60790, -3.5, 3.4), (60800, -3.7, 3.2), (60825, -4.1, 2.8), (60845, -4.2, 2.7), (60865, -3.9, 2.8), (60885, -3.5, 3.1),
         (60905, -2.9, 3.8)),
        ((63160, -3.9, 3.5), (63180, -5.0, 3.4), (63200, -5.5, 3.5), (63225, -5.5, 3.9), (63250, -5.2, 4.3), (63280, -4.8, 4.4), (63300, -4.0, 4.8),
         (63315, -3.4, 5.3)),
        ((73885, -3.4, 3.7), (73965, -3.4, 3.8), (74012, -3.4, 3.8), (74030, -3.6, 3.5), (74045, -3.8, 3.4), (74060, -3.6, 3.8)),
        ((92780, -7.3, 4.0), (92800, -6.4, 4.0), (92806, -5.5, 4.0), (92826, -5.6, 4.0), (92834, -7.0, 4.1), (92880, -6.9, 4.3), (92930, -6.8, 4.1)),
        ((109900, -2.3, 2.8), (109950, -2.3, 2.7), (109960, -2.3, 1.7), (109985, -2.3, 1.9), (110000, -2.2, 2.3), (110015, -2.1, 2.9)),
    ),
}


def survey_of(key, cache):
    """The survey grids of the country a course lies in."""
    if key == "lanzarote":
        import canary

        return canary.Canary(cache)
    survey = sources.Swiss(cache)
    survey.summer = SUMMER.get(key)
    return survey


class Course:
    """Everything the squares of one course share."""

    def __init__(self, key, cache):
        self.key, self.cache = key, Path(cache)
        self.survey = survey_of(key, self.cache)
        d, xy, z = roads.centreline(key, decode_line(ROADS[key]), self.survey.project, 1)
        self.survey.begin(key, xy)
        self.d, self.z = d, z
        measured = self.cache / f"road-{key}.npz"
        if not measured.exists():
            np.savez(measured, **self.measure(d, xy))
        with np.load(measured) as f:
            self.xy, self.half, self.room = f["xy"], f["half"], f["room"] if "room" in f.files else None
        if self.room is None:
            near = [houses.footprint(h) for h in self.survey.homes(self.xy[::25])]
            self.xy, self.half, self.room = roads.between(roads.rounded(self.xy), self.half, near)
            np.savez_compressed(measured, xy=self.xy, half=self.half, room=self.room)
        self.origin = tuple(int(v) for v in np.round((self.xy.min(0) + self.xy.max(0)) / 2 / 1000) * 1000)
        self.wide, edges = np.stack([self.half, self.half]), self.edges_file
        if edges.exists():  # both edges of the asphalt, once the photo has been read closely
            rows = np.load(edges)
            self.wide = np.stack([np.interp(d, np.arange(rows.shape[1]) * surface.STEP, side) for side in rows])
        self.wide = np.minimum(self.wide, np.maximum(0.8, self.room - 0.05))
        stay, walls = None, ()
        if self.stay_file.exists():
            with np.load(self.stay_file) as f:
                rows, walls = f["stay"], f["walls"]
            near = np.clip(np.rint(d / (rows[0, 1] - rows[0, 0])).astype(int), 0, rows.shape[1] - 1)
            stay = rows[1:, near]
        paths = pavements.Pavements(*pickle.loads(self.paths_file.read_bytes())) if self.paths_file.exists() else None
        self.bed = ground.Bed(self.xy, z, self.wide, np.zeros(len(d)), stay, walls, paths)
        self.deck = self.bed.deck = self.bridges()
        self.ride = daylight.direction(daylight.HEIGHT, SUN.get(key, MORNING))
        self.kinds = surface.kinds(osm.load(self.cache, key), self.xy, d)

    # Kept between the steps: both edges of the road, what is painted on it, and where walls hold the ground.
    edges_file = property(lambda self: self.cache / f"edges-{self.key}.npy")
    lines_file = property(lambda self: self.cache / f"lines-{self.key}.pickle")
    stay_file = property(lambda self: self.cache / f"stay-{self.key}.npz")
    paths_file = property(lambda self: self.cache / f"paths-{self.key}.pickle")
    grey_file = property(lambda self: self.cache / f"grey-{self.key}.txt")

    @property
    def grey(self):
        """How bright the photo shows the asphalt of the course."""
        return float(self.grey_file.read_text()) if self.grey_file.exists() else 0.25

    def bridges(self):
        """1 where the course itself runs over a bridge."""
        deck = np.zeros(len(self.d))
        for info, parts in tlm.layer(self.cache, self.key, "STRASSE"):
            if "Bruecke" not in (info.get("KUNSTBAUTE") or "") or roads.CLASSES.get(info.get("OBJEKTART"), 0) < 1.5:
                continue
            for p in parts:
                if len(p) > 1 and self.runs_along(p):
                    a, b = sorted(self.bed.tree.query(p[[0, -1], :2])[1])
                    if b - a < 1.5 * np.linalg.norm(p[0, :2] - p[-1, :2]) + 20:
                        deck[a : b + 1] = 1
        return deck

    def beside(self, points, reach):
        """Whether a line on the map stands right at the edge of this road."""
        return bool((self.bed.nearest(np.asarray(points, float)[:, :2])[0] < reach).mean() > 0.5)

    def runs_along(self, points):
        """Whether a line on the map is this very road."""
        import shapely

        line = shapely.LineString(points[:, :2])
        q = np.array([line.interpolate(m).coords[0] for m in np.arange(0, line.length + 1, 5)])
        return bool((self.bed.tree.query(q)[0] < 3.2).mean() > 0.8)

    def measure(self, d, xy):
        fine = np.linspace(0, d[-1], 2 * (len(d) - 1) + 1)
        line = np.column_stack([np.interp(fine, d, xy[:, k]) for k in (0, 1)])
        for first, last, way in ROUND.get(self.key, ()):
            line = roads.detour(fine, line, first, last, way)
        for first, last in BESIDE.get(self.key, ()):
            line = roads.onto(fine, line, first, last, tlm.layer(self.cache, self.key, "STRASSE"))
        for points in SHIFTED.get(self.key, ()):
            at, by = np.array(points, float).T
            line = line + roads.rightward(line) * roads.smooth(np.interp(fine, at, by), fine, 5)[:, None]
        right = roads.rightward(line)
        half, aside = roads.classes(tlm.layer(self.cache, self.key, "STRASSE"), line[::4], right[::4])
        ok = np.isfinite(half)
        expected = np.interp(np.arange(len(line)), np.flatnonzero(ok) * 4, half[ok])
        left, rightmost = np.empty(len(line)), np.empty(len(line))
        piece, rim = 100000 if len(line) < 100000 else 16000, 800  # rows
        for a in range(0, len(line), piece):
            cut = slice(max(0, a - rim), min(len(line), a + piece + rim))
            offsets, photo = roads.strip(self.survey, line[cut])
            found = roads.edges(offsets, photo, expected[cut], fine[1])
            if self.survey.fields is not None:
                found = roads.lined(offsets, photo, fine[1], *roads.smooth_band(offsets, photo, fine[1], *found))
            for out, side in zip((left, rightmost), found):
                out[a : a + piece] = side[a - cut.start :][:piece]
            print("road", int(fine[a]), "m", flush=True)
        for points in HELD.get(self.key, ()):
            at, *edges = np.array(points, float).T
            here = (fine >= at[0]) & (fine <= at[-1])
            left[here], rightmost[here] = (np.interp(fine[here], at, v) for v in edges)
        if self.survey.fields is not None:
            left, rightmost = roads.steady(line, left, rightmost, fine[1])
        middle = (left + rightmost) / 2
        moved = line + right * middle[:, None]
        return {"xy": roads.smooth(moved, fine, 1.2)[::2], "half": ((rightmost - left) / 2)[::2]}

    @lru_cache(maxsize=None)
    def visible(self, cell):
        """(nearest distance of view, left, bottom) on a grid of `cell` metres, rows south to north."""
        low = np.floor((self.xy.min(0) - VIEWS[cell]) / 1000) * 1000
        high = np.ceil((self.xy.max(0) + VIEWS[cell]) / 1000) * 1000
        shape = tuple(int(v) for v in ((high - low) / cell)[::-1])

        def look():
            z = self.survey.far_heights((*low, *high), shape)[::-1]
            step = 25
            every = 100 if len(self.xy) < 30000 else 250
            return view.nearest_view(z, *low, cell, self.xy[::step], self.z[::step], every=every)

        seen = self.survey.kept(f"seen-{self.key}-{cell}.npy", look)
        return np.where(np.isnan(seen), np.inf, seen).astype(np.float32), low[0], low[1]  # the cache keeps no "never"

    def seen(self, x, y):
        """Nearest distance from which these points are in view, inf if never."""
        out = np.full(np.broadcast(x, y).shape, np.inf, np.float32)
        todo = np.ones(out.shape, bool)
        for cell in VIEWS:
            grid, left, bottom = self.visible(cell)
            i, j = np.floor((y - bottom) / cell).astype(int), np.floor((x - left) / cell).astype(int)
            ok = todo & (i >= 0) & (j >= 0) & (i < grid.shape[0]) & (j < grid.shape[1])
            out[ok] = grid[i[ok], j[ok]]
            todo &= ~ok
        return out

    @lru_cache(maxsize=1)
    def squares(self):
        """{level: [(east, north)]} in units of the level's side."""
        out = {}
        for level, cell in ((1, 20), (2, 20), (3, 80), (4, 400)):
            seen, left, bottom = self.visible(cell)
            i, j = np.nonzero(seen < (CLOSE.get(self.key, REACH[1]) if level == 1 else REACH[level]))
            side = SIDE[level]
            here = np.unique(np.column_stack([(left + (j + 0.5) * cell) // side, (bottom + (i + 0.5) * cell) // side]).astype(int), axis=0)
            out[level] = {tuple(int(v) for v in s) for s in here}
        for level in (2, 3, 4):  # a square also has a coarse picture of itself for a rider who is far away
            out[level] |= {(e // 4, n // 4) for e, n in out[level - 1]}
        return {k: sorted(v) for k, v in out.items()}

    def houses(self, e, n):
        """The houses of a square kilometre, with what OpenStreetMap says about them."""
        folder = self.cache / "homes"
        done = folder / f"{self.key}.done"
        if not done.exists():
            import shapely

            folder.mkdir(exist_ok=True)
            for old in (self.cache / "lumps").glob(f"{self.key}-*.npz"):
                old.unlink()
            areas, tags = [], []
            for _, t, points in osm.load(self.cache, self.key):
                if "building" in t and len(points) > 3:
                    areas.append(shapely.Polygon(points).buffer(0))
                    tags.append(t)
            tree = shapely.STRtree(areas)
            squares = {}
            for house in self.survey.homes(self.xy[::25]):
                middle = houses.footprint(house).reshape(-1, 2).mean(0)
                if self.bed.tree.query(middle)[0] > houses.NEAR:
                    continue
                here = tree.query(shapely.Point(middle), predicate="intersects")
                if len(here):
                    house["tags"] = tags[here[0]]
                squares.setdefault((int(middle[0] // 1000), int(middle[1] // 1000)), []).append(house)
            if self.key != "lanzarote":
                rows = register.load(self.survey, self.key, self.xy)
                for some in squares.values():
                    register.join(some, rows)
            for (a, b), some in squares.items():
                (folder / f"{self.key}-{a}-{b}.pickle").write_bytes(pickle.dumps(some))
            done.touch()
        path = folder / f"{self.key}-{e}-{n}.pickle"
        if not path.exists():
            return []
        return pickle.loads(path.read_bytes())

    @lru_cache(maxsize=6)
    def lumps(self, e, n):
        """What the ground of a square kilometre has too much at the walls of houses, in steps of 4 mm, and where roofs are."""
        path = self.cache / "lumps" / f"{self.key}-{e}-{n}.npz"
        if not path.exists():
            path.parent.mkdir(exist_ok=True)
            near = [h for a in (-1, 0, 1) for b in (-1, 0, 1) for h in self.houses(e + a, n + b)]
            size, rim = 2 * SIDE[1], 20
            much, roofed = np.zeros((size, size), np.int16), np.zeros((size, size), bool)
            if near:
                box = (e * 1000 - rim, n * 1000 - rim, e * 1000 + 1000 + rim, n * 1000 + 1000 + rim)
                z = self.survey.heights(*box)
                roofs = covered(near, box[0], box[3], z.shape)
                cut = slice(2 * rim, 2 * rim + size)
                much[:] = np.rint((z - ground.terraced(ground.settled(z, roofs), roofs))[cut, cut] * 250)
                roofed = roofs[cut, cut]
            part = path.with_name(f"{path.stem}-{os.getpid()}.part.npz")  # several workers can want the same square
            np.savez_compressed(part, much=much, roofed=np.packbits(roofed, axis=1))
            part.replace(path)
        with np.load(path) as f:
            return f["much"], np.unpackbits(f["roofed"], axis=1).astype(bool)

    def heights(self, left, bottom, right, top):
        """The ground in half-metre cells without lumps at the walls of houses, where a roof is, and what was taken away."""
        z = self.survey.heights(left, bottom, right, top)
        lumps, roofed = np.zeros(z.shape, np.float32), np.zeros(z.shape, bool)
        for e in range(int(left // 1000), int(math.ceil(right / 1000))):
            for n in range(int(bottom // 1000), int(math.ceil(top / 1000))):
                a, b = max(left, e * 1000), min(right, e * 1000 + 1000)
                c, d = max(bottom, n * 1000), min(top, n * 1000 + 1000)
                here = slice(round(2 * (top - d)), round(2 * (top - c))), slice(round(2 * (a - left)), round(2 * (b - left)))
                there = slice(round(2 * (n * 1000 + 1000 - d)), round(2 * (n * 1000 + 1000 - c))), slice(round(2 * (a - e * 1000)), round(2 * (b - e * 1000)))
                much, roofs = self.lumps(e, n)
                lumps[here], roofed[here] = much[there] / 250, roofs[there]
        return z - lumps, roofed, lumps

    @lru_cache(maxsize=1)
    def lakes(self):
        """The lakes as [(bounds, rings)], islands left out. The map has their shores in pieces."""
        import shapely
        from shapely.ops import polygonize

        path = self.cache / f"lakes-{self.key}.pickle"
        if not path.exists():
            rows = tlm.layer(self.cache, self.key, "STEHENDES_GEWAESSER")
            pick = lambda kind: [shapely.LineString(p[:, :2]) for a, parts in rows if a.get("OBJEKTART") == kind for p in parts if len(p) > 1]  # noqa: E731
            found, islands = (list(polygonize(pick(kind))) for kind in ("See", "Seeinsel"))
            tree = shapely.STRtree(islands)
            out = []
            for lake in found:
                if lake.area < 400:
                    continue
                holes = [islands[k] for k in tree.query(lake) if lake.contains(islands[k].representative_point())]
                shape = lake.difference(shapely.unary_union(holes)) if holes else lake
                for part in getattr(shape, "geoms", [shape]):
                    out.append((part.bounds, [np.array(r.coords)[:, :2] for r in (part.exterior, *part.interiors)]))
            path.write_bytes(pickle.dumps(out))
        return pickle.loads(path.read_bytes())

    def wet(self, square, size, z=None):
        """Share of water in every cell of a square. z: heights, which show the lakes that the map leaves out."""
        import cv2

        left, bottom, side = square
        fine = np.zeros((2 * size, 2 * size), np.uint8)
        for (a, b, c, d), rings in self.lakes():
            if c > left and a < left + side and d > bottom and b < bottom + side:
                spots = [np.rint(((r - (left, bottom + side)) * (1, -1) * 2 * size / side - 0.5) * 16).astype(np.int32) for r in rings]
                cv2.fillPoly(fine, spots, 1, cv2.LINE_8, 4)
        out = cv2.resize(fine.astype(np.float32), (size, size), interpolation=cv2.INTER_AREA)
        if z is not None:
            from scipy.ndimage import label, maximum_filter, minimum_filter

            level, count = label(maximum_filter(z, 3) - minimum_filter(z, 3) < 0.02)
            large = np.bincount(level.ravel(), minlength=count + 1) * (side / len(z)) ** 2 > 60000
            large[0] = False
            flat = large[level]
            around = np.where(flat, z, -9999)
            flat |= np.abs(maximum_filter(around, 3) - z) < 0.02  # the filter above took the rim away
            out = np.maximum(out, cv2.resize(flat.astype(np.float32), (size, size), interpolation=cv2.INTER_LINEAR))
        return out

    # -- the light in the photos

    def samples(self, e, n):
        """Ground, surface and photo of a square kilometre in cells of 1 m. None where there is no photo."""
        s = self.survey
        photo = s.photo(e, n, PIXELS)
        if photo is None:
            return None
        low = s.height_square(e, n)
        top = np.fmax(s.surface(e * 1000, n * 1000, e * 1000 + 1000, n * 1000 + 1000), low)
        light = resize_colour(daylight.linear(photo), 1000)
        return top.reshape(1000, 2, 1000, 2).max((1, 3)), low.reshape(1000, 2, 1000, 2).mean((1, 3)), light

    def suns(self):
        """Where the sun stood in the photos, and how strong light and shade are, for every 4 km."""
        path = self.cache / f"suns-{self.key}{f'-{self.survey.summer}' if self.survey.summer else ''}.json"
        if not path.exists():
            groups, found = {}, {}
            for e, n in self.squares()[1]:
                groups.setdefault((e // 4, n // 4), []).append((e, n))
            for key, places in groups.items():
                # The squares nearest to the road, and the part of each with the most to throw a shadow.
                places.sort(key=lambda p: self.bed.tree.query([p[0] * 1000 + 500, p[1] * 1000 + 500])[0])
                parts = []
                for data in filter(None, (self.samples(*p) for p in places[:4])):
                    top, low, light = data
                    steep = np.abs(np.gradient(top)[0]).reshape(5, 200, 5, 200).mean((1, 3))
                    i, j = np.unravel_index(np.argmax(steep[:4, :4] + steep[1:, :4] + steep[:4, 1:] + steep[1:, 1:]), (4, 4))
                    parts.append(tuple(v[i * 200 : i * 200 + 400, j * 200 : j * 200 + 400] for v in (top, low, light)))
                sun, sure = daylight.cast(parts)
                if sun is None or sure < 1:
                    continue
                normal, light, clear = [], [], []
                for top, low, colour in parts:
                    from scipy.ndimage import gaussian_filter

                    slope = np.stack(daylight.normals(gaussian_filter(low, 2.0), 1.0), -1)
                    free = (top - low < 0.4)[45:-45:2, 45:-45:2]
                    normal.append(slope[45:-45:2, 45:-45:2][free])
                    light.append(colour[45:-45:2, 45:-45:2][free])
                    clear.append(daylight.shadow(top, 1, sun, 90)[45:-45:2, 45:-45:2][free])
                fit = daylight.Sun.fit(sun, *(np.concatenate(v) for v in (normal, light, clear)))
                height, azimuth = math.degrees(math.asin(sun[1])), math.degrees(math.atan2(sun[0], -sun[2])) % 360
                print("sun", key, f"height {height:.0f} azimuth {azimuth:.0f} sure {sure:.2f}", "" if fit else "no light", flush=True)
                if fit:
                    found[f"{key[0]}-{key[1]}"] = {**fit.save(), "sure": sure}
            if found:
                found["all"] = max(found.values(), key=lambda v: v["sure"])
            else:
                found["all"] = daylight.USUAL.save()
            path.write_text(json.dumps(found))
        return json.loads(path.read_text())

    @lru_cache(maxsize=64)
    def sun(self, e, n):
        """The sun in the photo of a 4 km square."""
        suns = self.suns()
        return daylight.Sun(**{k: v for k, v in (suns.get(f"{e}-{n}") or suns["all"]).items() if k != "sure"})


@lru_cache(maxsize=1)
def course(key, cache):
    return Course(key, cache)


@lru_cache(maxsize=1)
def layers(key, cache):
    return {name: tlm.layer(Path(cache), key, name) for name in ("BODENBEDECKUNG", "NUTZUNGSAREAL", "VERKEHRSAREAL", "STRASSE", "FLIESSGEWAESSER")}


def resize(grid, size, smooth=True):
    """A grid on another number of cells, averaged when it gets smaller."""
    import cv2

    way = cv2.INTER_AREA if size < grid.shape[0] else (cv2.INTER_LINEAR if smooth else cv2.INTER_NEAREST)
    return cv2.resize(np.asarray(grid, np.float32), (size, size), interpolation=way)


def foveate(light, wanted, native):
    """Leave out detail that nobody can see: every pixel evened out to its wanted metres per pixel."""
    import cv2

    level = np.log2(np.maximum(wanted / native, 1)).astype(np.float32)
    out, soft = light.copy(), light
    for k in range(1, 7):
        if not (level > k - 1).any():
            break
        soft = cv2.pyrDown(soft)  # half as large each time
        big = cv2.resize(soft, light.shape[1::-1], interpolation=cv2.INTER_LINEAR)
        out += (big - out) * np.clip(level - (k - 1), 0, 1)[..., None]
    return out


def avif(pixels, quality, speed=5):
    from PIL import Image

    out = io.BytesIO()
    Image.fromarray(pixels).save(out, "AVIF", quality=quality, speed=speed, subsampling="4:2:0")
    return out.getvalue()


def natural(light):
    """Shade in the photo leaves a blue cast that no land has. Grass and leaves turn teal, rock turns blue."""
    r, g, b = (light[..., k] for k in range(3))
    leafy = np.clip((g - np.maximum(r, 1.05 * b)) / np.maximum(0.15 * g, 1e-4), 0, 1)
    blue, red = g * (0.98 - 0.44 * leafy), g * (0.88 - 0.28 * leafy)
    light = np.stack([np.where(r < red, red - 0.25 * (red - r), r), g, np.where(b > blue, blue + 0.25 * (b - blue), b)], -1)
    # No grass is brighter than this in the sun. Where shade was taken for less than it is, it would glow.
    value = light @ daylight.WEIGHT
    soft = np.where(value > 0.15, 0.15 + 0.08 * (1 - np.exp(-(value - 0.15) / 0.08)), value)
    return light * (1 - leafy * (1 - soft / np.maximum(value, 1e-4)))[..., None]


def lightened(light, raw, cells):
    """In the deepest shade the photo has only noise. The ground there gets the colour that its kind has elsewhere."""
    import cv2

    size = light.shape[0]
    sure = np.clip((cv2.GaussianBlur(raw @ daylight.WEIGHT, (0, 0), 2.5) - 0.003) / 0.006, 0, 1)
    if sure.min() > 0.99:
        return light
    small, clear = resize_colour(light, kinds.CELLS), resize(sure, kinds.CELLS)
    usual = np.array([kinds.USUAL.get(k, (0.12, 0.13, 0.08)) for k in range(19)], np.float32)
    for k in range(19):
        here = small[(cells == k) & (clear > 0.97)]
        if len(here) > 20000:
            usual[k] = 0.5 * usual[k] + 0.5 * np.median(here, 0)
    fill = cv2.resize(cv2.GaussianBlur(usual[cells], (0, 0), 1.5), (size, size), interpolation=cv2.INTER_LINEAR)
    # What little the photo shows there still tells lighter from darker spots.
    value = cv2.GaussianBlur(light @ daylight.WEIGHT, (0, 0), 3)
    wide = daylight.blur(value, 40)
    fill = fill * np.clip(value / np.maximum(wide, 1e-4), 0.75, 1.3)[..., None]
    return light * sure[..., None] + fill * (1 - sure[..., None])


def swept(light, cells, away):
    """Car parks, squares and streets near the road without the cars, their shadows and those of trees."""
    import cv2

    hard = (np.isin(cells, kinds.HARD) & (away < 160)).astype(np.float32)
    if hard.sum() < 200:
        return light
    size, half = light.shape[0], kinds.CELLS // 2
    small, share = resize_colour(light, half), cv2.resize(hard, (half, half), interpolation=cv2.INTER_AREA)
    keep = (share > 0.9).astype(np.float32)
    value = np.log(np.maximum(small @ daylight.WEIGHT, 1e-4))
    even = None
    for sigma, spread in ((14, 0.55), (11, 0.32), (8, 0.24)):
        if even is not None:
            keep = ((share > 0.9) & (np.abs(value - np.log(np.maximum(even @ daylight.WEIGHT, 1e-4))) < spread)).astype(np.float32)
        weight = daylight.blur(keep, sigma) + 0.02 * daylight.blur(share, 40) + 1e-5
        rest = small[share > 0.9]
        usual = np.median(rest, 0) if len(rest) else np.array(kinds.USUAL[kinds.PAVED], np.float32)
        even = (daylight.blur(small * keep[..., None], sigma) + usual * (weight - daylight.blur(keep, sigma))[..., None]) / weight[..., None]
    even = cv2.resize(even.astype(np.float32), (size, size), interpolation=cv2.INTER_LINEAR)
    gap = np.abs(np.log(np.maximum(light @ daylight.WEIGHT, 1e-4) / np.maximum(even @ daylight.WEIGHT, 1e-4)))
    calm = np.clip((0.34 - gap) / 0.12, 0, 1)[..., None] * 0.5  # half of the small patches and stains stay
    clean = even + (light - even) * calm
    where = cv2.GaussianBlur(resize(hard, size), (0, 0), 1.2)[..., None] * np.clip((160 - resize(away, size)) / 40, 0, 1)[..., None]
    return light * (1 - where) + clean * where


def greyed(light, cells, homes):
    """Asphalt and concrete are grey. Between houses and in the shade the photo makes them brown, green or blue, and too
    dark."""
    hard = np.where(np.isin(cells, (kinds.PAVED, kinds.CONCRETE)), np.where(homes < 40, 0.92, 0.75), 0).astype(np.float32)
    if hard.max() == 0:
        return light
    hard = resize(hard, light.shape[0])[..., None]
    pale = resize(cells == kinds.CONCRETE, light.shape[0])[..., None]
    value = light @ daylight.WEIGHT
    grey = np.clip(value, 0, 0.42)
    grey = np.where(grey < 0.15, 0.09 + 0.4 * grey, grey)[..., None]
    grey = grey * (np.array([1.0, 0.99, 0.99], np.float32) * (1 - pale) + np.array([1.0, 0.98, 0.95], np.float32) * pale)
    return light * (1 - hard) + grey * hard


def filled_in(light, keep):
    """Every pixel outside keep takes the colour of what is kept around it."""
    filled, known = light * keep[..., None], keep
    for sigma in (3, 9, 24):
        soft = lambda v: daylight.blur(v, sigma)  # noqa: E731,B023
        weight = soft(known)
        filled = np.where(known[..., None] > 0.02, filled, soft(filled * known[..., None]) / np.maximum(weight, 1e-4)[..., None])
        known = np.maximum(known, np.clip(weight * 40 - 1, 0, 1))
    return filled


def tidied(light, cells, tall, roofed, homes, away, scanned=True):
    """Lawns and yards near the road without parked cars, toys and tarpaulins, and nothing of the roofs on the ground
    beside a house. The roofs in the photo lean over it. tall: what stands there, homes: metres to a house, away: metres
    to the road. scanned: whether tall comes from a laser, which sees cars. Returns the photo, and True where one stood."""
    import cv2

    size = light.shape[0]
    small = resize_colour(light, kinds.CELLS)
    value = small @ daylight.WEIGHT
    red, green, blue = (small[..., k] for k in range(3))
    garden = (homes < 45) & (away < 160) & np.isin(cells, (kinds.MEADOW, kinds.LAWN, kinds.PASTURE, kinds.SOIL, *kinds.HARD)) & scanned
    gaudy = garden & (value > 0.03) & ((red > 1.5 * green) | (blue > 1.45 * green))
    grey = green < 1.06 * np.maximum(red, blue)
    standing = cv2.morphologyEx((garden & (tall > 0.7) & (tall < 2.7) & grey & ~roofed).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    count, label, stats, _ = cv2.connectedComponentsWithStats(standing, connectivity=4)
    area, long_ = stats[:, cv2.CC_STAT_AREA] / 4, np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) / 2
    car = (area > 2.5) & (area < 22) & (long_ < 7.5)
    car[0] = False
    gone = car[label] if count > 1 else np.zeros(cells.shape, bool)
    spread = lambda v, n: cv2.dilate(v.astype(np.uint8), np.ones((n, n), np.uint8))  # noqa: E731
    out = spread(gone | gaudy, 5) | spread(roofed, 5)
    if not out.any():
        return light, gone
    share = np.clip(cv2.GaussianBlur(resize(out, size), (0, 0), 1.0), 0, 1)
    return light * (1 - share[..., None]) + filled_in(light, (share < 0.05).astype(np.float32)) * share[..., None], gone


LAKE, SEA = np.array([0.016, 0.042, 0.050], np.float32), np.array([0.010, 0.042, 0.066], np.float32)


def calm(light, wet, cell, sea=False):
    """The photo of a lake shows glitter, boats and the seams of the pictures. Only its colour is kept, and far from the
    shore of a large lake not even that. The surf and the shallow water of the sea stay as they are, and so do the stones
    and the white water of a stream. cell: metres per pixel."""
    import cv2

    if not (wet > 0.5).any():
        return light
    inside = (wet > 0.95).astype(np.float32)
    soft = lambda v: daylight.blur(v, 22)  # noqa: E731
    even = soft(light * inside[..., None]) / np.maximum(soft(inside), 1e-3)[..., None]
    shore = cv2.copyMakeBorder((wet > 0.5).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_REPLICATE)
    away = cv2.distanceTransform(shore, cv2.DIST_L2, 5)[1:-1, 1:-1, None] * cell
    if sea:
        deep = np.clip((away - 45) / 170, 0, 1) ** 0.7
        light = light * (1 - deep) + (0.35 * np.minimum(even, 0.12) + 0.65 * SEA) * deep
        return light
    deep = 0.55 + 0.45 * np.clip((away - 40) / 160, 0, 1)
    share = np.clip(wet * 2 - 1, 0, 1)[..., None]
    return light * (1 - share) + ((1 - deep) * np.minimum(even, 0.25) + deep * LAKE) * share


def picture(light, quality):
    noise = np.random.default_rng(1).random(light.shape[:2], np.float32)[..., None] - 0.5
    return avif(np.clip(np.rint(daylight.display(light) * 255 + noise), 0, 255).astype(np.uint8), quality)


def shades(**maps):
    """Sun and sky per spot, 0 to 2 times that of level open ground."""
    return {k: avif(np.clip(np.rint(resize(v, SHADE) * 127.5), 0, 255).astype(np.uint8), 45) for k, v in maps.items()}


def pixel_centres(square, size):
    left, bottom, side = square
    at = (np.arange(size) + 0.5) / size * side
    return np.meshgrid(left + at, bottom + side - at)


def mesh(parts, base, unit, square, drop, normal_reach):
    """Join nets into one mesh with a skirt round each, so that no gap shows between fine and coarse land."""
    left, bottom, side = square
    points, heights, normals, faces, groups = [], [], [], [], []
    at = count = 0
    scale = side / ground.STEPS
    for p, z, tri, relief, box in parts:
        n = relief.slope(*p.T, normal_reach)
        q = np.rint((p - (left, bottom)) / scale).astype(np.int64)
        order, tri = ground.ordered(q, tri[:, [0, 2, 1]])  # north is down in the file, which turns triangles over
        p, z, n, q = p[order], z[order], n[order], q[order]
        a, b, s = box
        rim, skirt = [], []
        for k, edge in ((0, a), (0, a + s), (1, b), (1, b + s)):
            on = np.flatnonzero(np.abs(p[:, k] - edge) < scale)
            on = on[np.argsort(p[on, 1 - k])]
            low = len(p) + sum(len(r) for r in rim) + np.arange(len(on))
            rim.append(on)
            quads = np.column_stack([on[:-1], on[1:], low[:-1], on[1:], low[1:], low[:-1]]).reshape(-1, 3)
            skirt.append(quads)
        rim = np.concatenate(rim)
        points += [q, q[rim]]
        heights += [z, z[rim] - drop]
        normals += [n, n[rim]]
        tri = np.vstack([tri, *skirt])
        faces.append(tri + at)
        groups.append([count, len(tri) * 3])
        at += len(q) + len(rim)
        count += len(tri) * 3
    q, z, n, tri = np.vstack(points), np.concatenate(heights), np.vstack(normals), np.vstack(faces)
    y = np.rint((z - base) / unit).astype(np.int64)
    # Storage has north down, like the picture.
    q = np.column_stack([q[:, 0], ground.STEPS - q[:, 1]])
    block = pack.mesh_block(q, y, np.rint(n[:, [0, 2]] * 127).astype(np.int64), tri, False)
    return pack.squeeze(block), {"points": len(q), "faces": len(tri), "groups": groups}


RIM = 32  # pixels of its neighbours' photos round the photo of a near square: 15.6 m


def rimmed(c, photo, e, n):
    """The photo of a square with a rim of its neighbours' where the road comes close to them, because places beside the
    road take their colours from a little farther off."""
    out = np.pad(photo, ((RIM, RIM), (RIM, RIM), (0, 0)), mode="edge")
    whole, inner, first, last = slice(None), slice(RIM, -RIM), slice(0, RIM), slice(-RIM, None)
    x, y = (c.xy - (e * 1000, n * 1000)).T
    along = [(v > -20) & (v < 1020) for v in (y, x)]
    for a, b, near, to, start in (
        (-1, 0, (np.abs(x) < 30) & along[0], (inner, first), (whole, last)),
        (1, 0, (np.abs(x - 1000) < 30) & along[0], (inner, last), (whole, first)),
        (0, 1, (np.abs(y - 1000) < 30) & along[1], (first, inner), (last, whole)),
        (0, -1, (np.abs(y) < 30) & along[1], (last, inner), (first, whole)),
    ):
        other = c.survey.photo(e + a, n + b, PIXELS) if near.any() else None
        if other is not None:
            out[to] = other[start]
    return out


def paint_out(c, light, square):
    """Take the road out of the photo. Its own ribbon lies there, and its grey must not run into the grass beside it.
    Between the road and a wall close to it lies a narrow gutter, which has the colour of the road, unless grass grows there.
    Returns the photo, and where such gutters are: 1 paved, 2 loose stones beside setts, else 0."""
    from scipy.ndimage import map_coordinates

    x, y = pixel_centres(square, light.shape[0])
    rough = resize(c.bed.tree.query(np.column_stack([x[8::16, 8::16].ravel(), y[8::16, 8::16].ravel()]))[0].reshape(-1, light.shape[0] // 16), light.shape[0])
    i, j = np.nonzero(rough < 30)
    p = np.column_stack([x[i, j], y[i, j]])
    gutter = np.zeros(light.shape[:2], np.uint8)
    if not len(i):
        return light, gutter
    beyond, _, _, k = c.bed.nearest(p)
    hand = c.bed.hand(p, k)
    wall = c.bed.stay[hand, k]
    close = wall < 3.4
    on = (beyond < 0.9) | close & (beyond < wall + 0.2)
    i, j, p, k, hand, wall, close, beyond = (v[on] for v in (i, j, p, k, hand, wall, close, beyond))
    if not len(i):
        return light, gutter
    left, bottom, side = square
    cell = side / light.shape[0]

    def colour(out):
        q = c.xy[k] + c.bed.right[k] * ((hand * 2 - 1) * (c.wide[hand, k] + out))[:, None]
        at = [(bottom + side - q[:, 1]) / cell - 0.5, (q[:, 0] - left) / cell - 0.5]
        return np.stack([map_coordinates(light[..., b], at, order=1, mode="nearest") for b in range(3)], -1)

    before = np.minimum(wall * 0.55, 2.0)
    seen = colour(before)
    green = close & (wall > 1.1) & (seen[:, 1] > 1.05 * np.maximum(seen[:, 0], seen[:, 2]))
    total = 0
    for free, inside, grown in ((1.3, -0.9, 0.7), (1.9, -1.4, 1.0), (2.6, -1.9, 1.3)):
        total = total + colour(np.where(green, before * grown, np.where(close, inside, free)))
    light = light.copy()
    light[i, j] = total / 3
    paved = close & ~green & (beyond > -1)
    gutter[i[paved], j[paved]] = np.where(c.kinds[k[paved]] == 1, 2, 1)
    return light, gutter


def beside_walls(c, light, square):
    """Along a wall the photo is stretched, because the ground was a steep bank when the picture was straightened. The
    ground on both sides of a wall takes its colours from a little farther out."""
    from scipy.ndimage import map_coordinates

    walls = c.bed.walls
    if walls.tree is None:
        return light
    size = light.shape[0]
    left, bottom, side = square
    cell = side / size
    x, y = pixel_centres(square, size // 16)
    near = walls.tree.query(np.column_stack([x.ravel(), y.ravel()]), distance_upper_bound=16 * cell + 3)[0].reshape(x.shape) < np.inf
    i, j = np.nonzero(np.repeat(np.repeat(near, 16, 0), 16, 1))
    if not len(i):
        return light
    p = np.column_stack([left + (j + 0.5) * cell, bottom + side - (i + 0.5) * cell])
    k, s = walls.across(p, 3.2)
    behind = walls.thick[k] + 0.9
    on = (k >= 0) & (s > -1.5) & (s < behind)
    i, j, p, k, s, behind = i[on], j[on], p[on], k[on], s[on], behind[on]
    if not len(i):
        return light
    # As in a mirror that stands 1.5 m in front of the wall, or 0.9 m behind it.
    to = np.where(s < walls.thick[k] * 0.5, -3.0 - s, 2 * behind - s)
    q = p + walls.way[k] * (to - s)[:, None]
    at = [(bottom + side - q[:, 1]) / cell - 0.5, (q[:, 0] - left) / cell - 0.5]
    light = light.copy()
    light[i, j] = np.stack([map_coordinates(light[..., b], at, order=1, mode="nearest") for b in range(3)], -1)
    return light


def below_bridges(c, light, square, z):
    """The photo shows bridges from above. What lies below them takes its colours from around, and is bare ground.

    z: half-metre heights of the square. Returns the photo, and True under the bridges on the same grid as z.
    """
    import cv2
    import shapely

    left, bottom, side = square
    size, fine = light.shape[0], z.shape[0]
    under, bare = np.zeros((size, size), np.uint8), np.zeros((fine, fine), np.uint8)
    spots = lambda ring, n: np.rint(((np.array(ring.coords)[:, :2] - (left, bottom + side)) * (1, -1) * n / side - 0.5) * 16).astype(np.int32)  # noqa: E731
    for p, half, gallery, _ in things.crossings(c):
        if gallery or p[:, 0].max() < left - 20 or p[:, 0].min() > left + side + 20 or p[:, 1].max() < bottom - 20 or p[:, 1].min() > bottom + side + 20:
            continue
        line = shapely.LineString(p[:, :2])
        for n, picture_, wide in ((size, under, half + 1.4), (fine, bare, half - 0.8)):
            if wide > 0:
                shape = line.buffer(wide, cap_style="flat", join_style="round")
                for part in getattr(shape, "geoms", [shape]):
                    if not part.is_empty:
                        cv2.fillPoly(picture_, [spots(r, n) for r in (part.exterior, *part.interiors)], 1, cv2.LINE_8, 4)
    if not under.any():
        return light, bare > 0
    filled = filled_in(light, (cv2.dilate(under, np.ones((3, 3), np.uint8)) == 0).astype(np.float32))
    share = np.clip(cv2.GaussianBlur(under.astype(np.float32), (0, 0), 1.5) * 1.6, 0, 1)[..., None]
    soil = np.array([0.150, 0.125, 0.092], np.float32)
    dry = cv2.GaussianBlur(resize(bare, size), (0, 0), 3)[..., None] * 0.6
    return light * (1 - share) + (filled * (1 - dry) + soil * dry) * share, bare > 0


def covered(homes, left, top, shape):
    """Which half-metre cells of a grid lie under a roof."""
    import cv2

    out = np.zeros(shape, np.uint8)
    for house in homes:
        for t in np.concatenate([houses.footprint(house), *(r[..., :2] for r in house["roofs"])]):
            cv2.fillConvexPoly(out, np.rint((t - (left, top)) * (2, -2) * 16).astype(np.int32), 1, cv2.LINE_8, 4)
    return out > 0


@lru_cache(maxsize=2)
def plants(library="plants"):
    """What plants.py and desert.py grew."""
    data = (DEST / f"{library}.bin").read_bytes()
    return json.loads(data[8 : 8 + int.from_bytes(data[4:8], "little")])["plants"]


def trees(c, square, z, top, light, roofed, base):
    """The block of trees of a near square. z, top, roofed: half-metre grids with a rim. light: evened photo."""
    left, bottom, side, rim = square
    s = c.survey
    edge = 16  # cells around the square, so that a crown on its border is seen whole
    cut = slice(2 * rim - edge, 2 * (rim + side) + edge)
    colour = np.pad(resize_colour(light, 2 * side), ((edge, edge), (edge, edge), (0, 0)), mode="edge")
    size = 2 * side + 2 * edge
    x, y = pixel_centres((left - edge / 2, bottom - edge / 2, side + edge), size // 4)
    beyond = np.full(x.shape, 99.0)
    away = c.bed.tree.query(np.column_stack([x.ravel(), y.ravel()]))[0].reshape(x.shape)
    near = away < 12
    beyond[near] = c.bed.nearest(np.column_stack([x[near], y[near]]))[0]
    keep_out = resize(beyond, size) < 0.9
    mix = s.broadleaf((left, bottom, left + side, bottom + side), (side // 10, side // 10))
    larches = np.interp(z[cut, cut].mean(), [900, 1500], [0, LARCHES.get(c.key, 0.02)])
    found = stand.find(top[cut, cut], z[cut, cut], colour, roofed[cut, cut], mix, larches, keep_out, resize(away, size))
    i, j = found[:, 0] - edge, found[:, 1] - edge
    inside = (i >= 0) & (j >= 0) & (i < 2 * side) & (j < 2 * side)
    px, py = left + (j + 0.5) / 2, bottom + side - (i + 0.5) / 2
    # What nobody can see is left out, and small things far from the road too.
    away = c.bed.tree.query(np.column_stack([px, py]))[0]
    seen = c.seen(px, py) < 1400
    inside &= (seen | (away < 120)) & (found[:, 2] > np.interp(away, [60, 250, 600, 900], [0.5, 0.9, 1.3, 1.8]))
    found, px, py = found[inside], px[inside], py[inside]
    if not len(found):
        return None, 0
    shares = stand.light(found, top[cut, cut], z[cut, cut], 0.5, c.ride)
    rng = np.random.default_rng(int(left + bottom))
    plant = stand.species(found, plants(), rng)
    i, j = found[:, 0].astype(int), found[:, 1].astype(int)
    foot = c.bed.level(np.column_stack([px, py]), z[cut, cut][i, j])
    # On a slope the lower side of a bush reaches farther down.
    steep = np.hypot(*np.gradient(stand.gaussian_filter(z[cut, cut], 3), 0.5))[i, j]
    sink = np.minimum(steep, 1.2) * found[:, 3] * np.where(found[:, 4] == stand.BUSH, 0.6, 0.12)
    foot, found[:, 2] = foot - sink, found[:, 2] + sink
    found[:, 0] -= edge
    found[:, 1] -= edge
    return pack.squeeze(stand.block(found, shares, plant, plants(), side, foot, base)), len(found)


def beside_road(c, points):
    """Whether a wall keeps clear of the asphalt."""
    if c.bed.tree.query(points)[0].min() > 12:
        return True
    return c.bed.nearest(points)[0].min() > 0.35


def growth(c, square, z, top, light, base, ground_at):
    """The block of plants of a near square where they were found in photos, as `trees`."""
    import canary_ground

    left, bottom, side, rim = square
    inner = slice(2 * rim, 2 * (rim + side))
    found = c.survey.around(left // 1000, bottom // 1000)["plants"]
    if not len(found):
        return None, 0
    away = c.bed.tree.query(found[:, :2])[0]
    near = np.flatnonzero(away < 14)
    clear = np.full(len(found), 99.0)
    if len(near):
        clear[near] = c.bed.nearest(found[near, :2])[0]
    keep = (clear > np.where(found[:, 5] == canary_ground.PALM, 0.4, 0.25 + 0.6 * found[:, 2])) & (c.seen(*found[:, :2].T) < 1400)
    found = canary_ground.rows(square[:3], found[keep], resize_colour(light, 2 * side), away[keep])
    if not len(found):
        return None, 0
    shares = stand.light(found, top[inner, inner], z[inner, inner], 0.5, c.ride)
    grown = plants("island")
    names = [p["name"].rstrip("0123456789") for p in grown]
    rng = np.random.default_rng(int(left + bottom))
    plant = np.zeros(len(found), int)
    for kind, name in enumerate(canary_ground.KINDS):
        on = np.flatnonzero(found[:, 4] == kind)
        mine = [k for k, v in enumerate(names) if v == name]
        if name == "tree":
            mine = [k for k, v in enumerate(names) if v == "broad"]
        if name == "low":
            mine += [k for k, v in enumerate(names) if v == "bush"]
        if len(on):
            # The plant that has to be stretched least. Leaves should not grow with it.
            slim, wide = (np.array([grown[k][a] / b for k in mine for b in [grown[k]["wide"] if a == "tall" else 1.0]]) for a in ("tall", "wide"))
            gap = np.abs(np.log((found[on, 2] / found[on, 3])[:, None] / slim)) + 0.8 * np.abs(np.log(found[on, 3][:, None] / wide))
            plant[on] = np.array(mine)[np.argmin(gap + rng.normal(0, 0.25, gap.shape), 1)]
    foot = ground_at(left + (found[:, 1] + 0.5) / 2, bottom + side - (found[:, 0] + 0.5) / 2) - 0.03
    return pack.squeeze(stand.block(found, shares, plant, grown, side, foot, base)), len(found)


def boulders(c, square, light, z, top, cells, roofed, base):
    """The block of boulders of a near square, and the photo and the ground without them."""
    import cv2

    left, bottom, side, rim = square
    inner = slice(2 * rim, 2 * (rim + side))
    low, top, roofed = z[inner, inner], top[inner, inner], roofed[inner, inner]
    x, y = pixel_centres((left, bottom, side), side // 2)
    p = np.column_stack([x.ravel(), y.ravel()])
    away = c.bed.tree.query(p)[0]
    beyond = np.full(len(p), 99.0)
    near = away < 14
    if near.any():
        gap, _, _, i = c.bed.nearest(p[near])
        hand = c.bed.hand(p[near], i)
        beyond[near] = gap - np.where(c.bed.stay[hand, i] < 9, 4.2, 0)  # stone walls are as grey as boulders
    away, beyond = (resize(v.reshape(x.shape), 2 * side) for v in (away, beyond))
    colour = resize_colour(light, 2 * side)
    # On a bank steeper than 45 degrees a grey patch is rock or a wall.
    steep = np.hypot(*np.gradient(cv2.GaussianBlur(low, (0, 0), 2), 0.5)) > 0.95
    found, under = stones.find(colour, low, top, cells, roofed | steep | (beyond < 0.7), away, np.random.default_rng(int(left * 7 + bottom)))
    if not len(found):
        return None, 0, light, cells
    # Grass goes on below them. Its colour comes from around.
    wide = cv2.dilate(under.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    keep = (~wide).astype(np.float32)
    soft = lambda v: cv2.GaussianBlur(v, (0, 0), 3.5)  # noqa: E731
    around = soft(colour * keep[..., None]) / np.maximum(soft(keep), 1e-3)[..., None]
    share = resize(wide, light.shape[0])[..., None]
    light = light * (1 - share) + cv2.resize(around, light.shape[1::-1], interpolation=cv2.INTER_LINEAR) * share
    turf = np.where(low > 1650, kinds.PASTURE, kinds.MEADOW).astype(np.uint8)
    cells = np.where(wide & np.isin(cells, (kinds.SCREE, kinds.ROCK)), turf, cells)
    i, j = found[:, 0].astype(int), found[:, 1].astype(int)
    calm, east, south = stones.lie(low)
    foot = c.bed.level(np.column_stack([left + (found[:, 1] + 0.5) / 2, bottom + side - (found[:, 0] + 0.5) / 2]), np.minimum(calm, low + 0.1)[i, j])
    return pack.squeeze(stones.block(found, side, foot, (east[i, j], south[i, j]), base)), len(found), light, cells


def vineyard(c, square, z, top, cells, roofed, away):
    """The block of vine rows of a near square. z to away: its half-metre cells."""
    import cv2
    from scipy.ndimage import map_coordinates, maximum_filter

    left, bottom, side = square
    tall = top - z
    low = (cells == kinds.VINES) & (tall < 2.6) & ~roofed & (away < VINES_REACH)
    if low.sum() < 400:
        return None, 0
    size = round(side / vines.CELL)
    photo = c.survey.photo(left // 1000, bottom // 1000, size)
    if photo is None:
        return None, 0
    i, j = np.nonzero(low & (away < 14))
    if len(i):
        low[i, j] = c.bed.nearest(np.column_stack([left + (j + 0.5) / 2, bottom + side - (i + 0.5) / 2]))[0] > 0.8
    found = vines.find(photo, cv2.resize(low.astype(np.uint8), (size, size), interpolation=cv2.INTER_NEAREST) > 0)
    if not found:
        return None, 0
    # How high they grow, plot by plot, and how their leaves differ from the usual ones in this photo.
    crown = maximum_filter(tall, 3)
    plots = np.unique([plot for *_, plot in found], return_inverse=True)[1]
    height = np.array([np.median(map_coordinates(crown, [p[:, 1] * 2 - 0.5, p[:, 0] * 2 - 0.5], order=0, mode="nearest")) for p, *_ in found])
    height = np.array([np.quantile(height[plots == k], 0.7) for k in range(plots.max() + 1)])[plots]
    height = np.where(height < 0.7, 1.35, np.clip(height * 1.05, 1.1, 1.8))
    leafy = [colour for _, colour, _ in found if colour is not None]
    usual = np.median(leafy, 0) if leafy else np.ones(3)
    tint = np.array([colour / usual if colour is not None else np.ones(3) for _, colour, _ in found])
    block, count = vines.block(found, height, np.clip(tint, 0.6, 1.6) ** 0.6, side)
    return pack.squeeze(block), count


def bridged(bed, square, cells, z, away):
    """Where a stream runs under the road, the bank that carries the road lies over it. The bank gets stones, not water."""
    i, j = np.nonzero((cells == kinds.WATER) & (away < 14))
    if len(i):
        left, bottom, side, _ = square
        was = z[i, j]
        up = bed.level(np.column_stack([left + (j + 0.5) / 2, bottom + side - (i + 0.5) / 2]), was) - was
        cells[i, j] = np.where(up > 1, kinds.WALL, np.where(up > 0.35, kinds.SCREE, kinds.WATER))


def near_square(key, cache, e, n):
    import cv2

    cv2.setNumThreads(1)
    c = course(key, cache)
    s = c.survey
    left, bottom, side, rim = square = e * 1000, n * 1000, 1000, 72
    box = (left - rim, bottom - rim, left + side + rim, bottom + side + rim)
    z, roofed, lumps = c.heights(*box)
    relief = ground.Relief(z, box[0], box[3], 0.5)
    bed = c.bed

    # How far from the road, every 8 m. The points on the rim ask the road itself, so that neighbours agree on them.
    gx, gy = np.meshgrid(left + np.arange(0, side + 1, 8), bottom + np.arange(0, side + 1, 8))
    aways = bed.tree.query(np.column_stack([gx.ravel(), gy.ravel()]))[0].reshape(gx.shape)

    def allowed(p, spacing):
        from scipy.ndimage import map_coordinates

        far = bed.tree.query(p)[0] if len(p) < 3000 else map_coordinates(aways, [(p[:, 1] - bottom) / 8, (p[:, 0] - left) / 8], order=1, mode="nearest")
        return np.where(spacing < np.maximum(0.9, far / 50), np.inf, 0.08 + 0.006 * far)

    rows, _ = bed.rows(square[:3])
    must = np.column_stack([rows, bed.level(rows, relief.at(*rows.T))]) if len(rows) else None
    p, h, tri = ground.net(relief, square[:3], allowed, 16, 1024, must, bed.crowded, bed.level, bed.walls)
    base = math.floor(h.min()) - 20
    block, info = mesh([(p, h, tri, relief, square[:3])], base, 0.02, square[:3], 12, 1.0)

    # Light: what the photo has of it, and what the ride needs. Shadows of trees and houses come from the surface model.
    top = np.fmax(s.surface(*box) - lumps, z)
    low = z.reshape(z.shape[0] // 2, 2, -1, 2).mean((1, 3))
    high = top.reshape(low.shape[0], 2, -1, 2).max((1, 3))
    wide = 4000
    far = s.far_heights((left - wide, bottom - wide, left + side + wide, bottom + side + wide), (900, 900))
    middle = slice(400, 500)
    inner = slice(rim, rim + side)
    from scipy.ndimage import gaussian_filter, minimum_filter

    more = slice(rim - 16, rim + side + 16)  # as far as the photo with its rim, but for some centimetres
    slope = np.stack(daylight.normals(gaussian_filter(low, 1.2), 1.0), -1)[more, more]
    photo = s.photo(e, n, PIXELS)
    if photo is None:
        photo = s.wide_photo((left, bottom, left + side, bottom + side), (PIXELS, PIXELS), 17)
    photo = rimmed(c, photo, e, n)
    then = c.sun(e // 4, n // 4)
    # Shadows of trees are not always just where they should be, so a rim of a metre round them is looked at as well.
    clear = np.minimum(np.pad(resize(daylight.shadow(far, 10, then.sun, wide)[middle, middle], side), 16, mode="edge"), minimum_filter(daylight.shadow(high, 1, then.sun, rim), 3)[more, more])
    light, size = daylight.linear(photo), photo.shape[0]
    raw = light[RIM:-RIM, RIM:-RIM]
    light = natural(daylight.even(light, resize(slope @ then.sun, size), resize(clear, size), then))
    slope = slope[16:-16, 16:-16]

    data = layers(key, cache)
    fine = kinds.CELLS
    half_metres, more = slice(2 * rim, 2 * rim + fine), slice(2 * rim - 32, 2 * rim + fine + 32)
    edge = RIM * side / PIXELS
    around = left - edge, bottom - edge, side + 2 * edge
    light, dry = below_bridges(c, light, around, z[more, more])
    light, gutter = paint_out(c, beside_walls(c, light, around), around)
    light, gutter, dry = light[RIM:-RIM, RIM:-RIM], gutter[RIM:-RIM, RIM:-RIM], dry[32:-32, 32:-32]
    homes = cv2.distanceTransform((~roofed).astype(np.uint8), cv2.DIST_L2, 5)[half_metres, half_metres] / 2 if roofed.any() else np.full((fine, fine), 999.0, np.float32)
    x, y = pixel_centres(square[:3], fine // 8)
    away = resize(c.bed.tree.query(np.column_stack([x.ravel(), y.ravel()]))[0].reshape(x.shape), fine)
    wild = s.fields is not None
    if wild:
        import canary_ground

        cells = canary_ground.materials(s, square[:3], resize_colour(light, fine), z[half_metres, half_metres], homes, data, osm_near(key, cache), c.runs_along, away)
    else:
        cells = kinds.draw(
            square[:3], data["BODENBEDECKUNG"], data["NUTZUNGSAREAL"], data["VERKEHRSAREAL"], data["STRASSE"], data["FLIESSGEWAESSER"],
            osm_near(key, cache), z[half_metres, half_metres], resize(slope[..., 1], fine), resize_colour(light, fine), c.runs_along,
            (top - z)[half_metres, half_metres], homes, away, plots(key, cache)["LCSF"],
            [rings for rings, _ in c.bed.paths.shapes] if c.bed.paths else (), daylight.blur(roofed.astype(np.float32), 50)[half_metres, half_metres], c.grey,
        )
    cells[dry & np.isin(cells, (kinds.MEADOW, kinds.PASTURE, kinds.SCREE, kinds.WOOD))] = kinds.SOIL
    gutter = cv2.resize(gutter, (fine, fine), interpolation=cv2.INTER_NEAREST)
    cells = np.where(gutter == 1, kinds.PAVED, np.where(gutter == 2, kinds.GRAVEL, cells)).astype(cells.dtype)
    # Where a yard or a garden ends in an upright step, a wall holds it.
    upright = np.hypot(*np.gradient(z, 0.5))[half_metres, half_metres] > 1.15
    cells[upright & (homes < 45) & (away > 3) & np.isin(cells, (*kinds.HARD, kinds.LAWN, kinds.MEADOW, kinds.SOIL))] = kinds.WALL
    roofs = lightened(light, raw, cells)
    light = greyed(swept(roofs, cells, away), cells, homes)
    light, gone = tidied(light, cells, (top - z)[half_metres, half_metres], roofed[half_metres, half_metres], homes, away, not wild)
    # Parked cars are part of the surface model. In the ride they are gone.
    cars = np.isin(cells, kinds.HARD) & ((top - z)[half_metres, half_metres] < 2.9) & ~roofed[half_metres, half_metres] & (not wild)
    top[half_metres, half_metres] = np.where(cars | gone, z[half_metres, half_metres], top[half_metres, half_metres])
    rows, count_rows = vineyard(c, square[:3], z[half_metres, half_metres], top[half_metres, half_metres], cells, roofed[half_metres, half_metres], away)
    # Vines have rows of their own and are no bushes.
    low_ = (cells == kinds.VINES) & ((top - z)[half_metres, half_metres] < 2.4)
    top[half_metres, half_metres] = np.where(low_, z[half_metres, half_metres], top[half_metres, half_metres])
    high = top.reshape(low.shape[0], 2, -1, 2).max((1, 3))
    ride = c.ride
    lie = np.maximum(0, slope @ ride) / ride[1]
    mountain = resize(daylight.shadow(far, 10, ride, wide)[middle, middle], side)
    bare = lie * np.minimum(mountain, daylight.shadow(low, 1, ride, rim)[inner, inner])
    full = lie * np.minimum(mountain, daylight.shadow(high, 1, ride, rim, 0.12, low)[inner, inner])
    sky = resize(daylight.openness(far, 10, 2500)[middle, middle], side) * np.maximum(0.3, daylight.openness(high, 1, 30, 8, low)[inner, inner])

    rocks, count_rocks = None, 0
    if not wild:
        rocks, count_rocks, light, cells = boulders(c, square, light, z, top, cells, roofed, base)
    bridged(bed, square, cells, z[half_metres, half_metres], away)
    flow = kinds.running(cells, z[half_metres, half_metres])
    light = calm(light, resize((cells == kinds.WATER) & (flow == 0), PIXELS), side / PIXELS, wild)
    x, y = pixel_centres(square[:3], PIXELS)
    wanted = np.minimum(c.seen(x, y), 6000) / 1000 * 1.2
    # `seen` works in cells of 20 m. Beside the road the true distance is known.
    beside = c.bed.tree.query(np.column_stack([x[::8, ::8].ravel(), y[::8, ::8].ravel()]))[0].reshape(x[::8, ::8].shape)
    beside = np.repeat(np.repeat(beside, 8, 0), 8, 1)
    wanted = np.where(beside < 160, np.minimum(wanted, 0.1 + beside / 400), wanted)
    header = {"level": 1, "east": left, "north": bottom + side, "side": side, "base": base, "unit": 0.02, **info}
    blocks = {
        "mesh": block, "photo": picture(foveate(light, wanted, side / PIXELS), QUALITY[1]),
        "kinds": pack.squeeze(kinds.shored(cells, flow).tobytes()), **shades(bare=bare, full=full, sky=sky),
    }
    if rocks:
        blocks["stones"], header["stones"] = rocks, count_rocks
    if rows:
        blocks["vines"], header["vines"] = rows, count_rows
    ground_at = lambda x, y: bed.level(np.column_stack([x, y]), relief.at(np.asarray(x, float), np.asarray(y, float)))  # noqa: E731
    wood, count = growth(c, square, z, top, light, base, ground_at) if wild else trees(c, square, z, top, light, roofed, base)
    if wood:
        blocks["trees"], header["trees"] = wood, count
    if wild:
        found = [w for w in s.around(e, n)["walls"] if beside_road(c, w[0])]
        lava, count = canary_ground.walls(canary_ground.parapets(found, bed, ground_at), square[:3], base, ground_at)
        if lava:
            blocks["walls"], header["walls"] = lava, count
    beside_the_road = lambda x, y: c.bed.tree.query(np.column_stack([x, y]))[0] > 5.5  # noqa: E731
    homes, count = houses.block(c.houses(e, n), square[:3], base, roofs, ground_at, REGION.get(key, "land"), float(low.mean()), beside_the_road, lambda x, y: bed.xy[bed.tree.query([x, y])[1]] - (x, y), trades(key, cache))
    if homes:
        blocks["houses"], header["homes"] = homes, count
    return pack.container(header, blocks)


@lru_cache(maxsize=1)
def plots(key, cache):
    """The cadastral survey along a course, as far as it is open."""
    c = course(key, cache)
    return cadastre.load(c.survey, key, c.xy)


@lru_cache(maxsize=1)
def osm_near(key, cache):
    return osm.load(Path(cache), key)


@lru_cache(maxsize=1)
def trades(key, cache):
    """The shops along a course, and the streets that they look at."""
    c = course(key, cache)
    ways = [p[:, :2] for info, parts in layers(key, cache)["STRASSE"] for p in parts if roads.CLASSES.get(info.get("OBJEKTART"), 0) > 0 and len(p) > 1]
    return houses.Trades(osm_near(key, cache), np.vstack([c.xy[::3], *(pavements.walk(p, 4.0) for p in ways)]))


def resize_colour(light, size):
    import cv2

    return cv2.resize(light, (size, size), interpolation=cv2.INTER_AREA)


def wide_square(key, cache, level, e, n):
    """Level 2 to 4: sixteen nets that can be left out one by one where finer land is loaded."""
    c = course(key, cache)
    s = c.survey
    side = SIDE[level]
    left, bottom = e * side, n * side
    cell = {2: 10, 3: 20, 4: 100}[level]
    rim = {2: 1200, 3: 3200, 4: 9600}[level]
    bounds = (left - rim, bottom - rim, left + side + rim, bottom + side + rim)
    size = round((side + 2 * rim) / cell)
    bare = s.far_heights(bounds, (size, size))
    bare = np.where(np.isnan(bare), 0, bare)
    z = bare
    if level < 4:  # seen from afar a wood is a raised surface, not a flat green patch
        z = z + np.clip(np.nan_to_num(s.canopy(bounds, (size, size))), 0, 45) * 0.85
    gx = left - rim + (np.arange(size) + 0.5) * cell
    gy = bottom + side + rim - (np.arange(size) + 0.5) * cell
    curved = z - view.drop(np.hypot(gx[None, :] - c.origin[0], gy[:, None] - c.origin[1]))
    relief = ground.Relief(curved, left - rim, bottom + side + rim, cell)
    part = side // 4
    near = {2: 700.0, 3: 4000.0, 4: 30000.0}[level]

    def allowed(p, spacing):
        q = np.maximum(c.bed.tree.query(p)[0], near)
        return np.where(np.isfinite(c.seen(*p.T)), 1, 4) * (0.9 + 0.0012 * q)

    parts, kept = [], []
    for j in range(4):
        for i in range(4):
            a, b = left + i * part, bottom + (3 - j) * part
            x, y = np.meshgrid(a + (np.arange(25) + 0.5) * part / 25, b + (np.arange(25) + 0.5) * part / 25)
            close = level < 4 and c.bed.tree.query([a + part / 2, b + part / 2])[0] < (1900 if level == 2 else 7000)
            if not close and not np.isfinite(c.seen(x, y)).any():
                kept.append(0)
                continue
            p, h, tri = ground.net(relief, (a, b, part), allowed, 4, {2: 64, 3: 128, 4: 128}[level])
            parts.append((p, h, tri, relief, (a, b, part)))
            kept.append(1)
    if not parts:
        return None
    base = math.floor(min(p[1].min() for p in parts)) - {2: 200, 3: 400, 4: 900}[level]
    unit = {2: 0.05, 3: 0.1, 4: 0.2}[level]
    block, info = mesh(parts, base, unit, (left, bottom, side), {2: 45, 3: 160, 4: 500}[level], cell * 1.2)
    groups = iter(info["groups"])
    info["groups"] = [next(groups) if k else [0, 0] for k in kept]

    photo = s.wide_photo((left, bottom, left + side, bottom + side), (PIXELS, PIXELS), {2: 16, 3: 14, 4: 12}[level])
    light = daylight.linear(photo)
    then = c.sun(*((e, n) if level == 2 else (0, 0)))
    inner = slice(rim // cell, rim // cell + side // cell)
    slope = np.stack(daylight.normals(z, cell), -1)[inner, inner]
    clear = daylight.shadow(z, cell, then.sun, rim)[inner, inner]
    light = natural(daylight.even(light, resize(slope @ then.sun, PIXELS), resize(clear, PIXELS), then))
    ride = c.ride
    lie = np.maximum(0, slope @ ride) / ride[1] * daylight.shadow(z, cell, ride, rim)[inner, inner]
    sky = daylight.openness(z, cell, rim)[inner, inner]
    wet = c.wet((left, bottom, side), 1024, bare[inner, inner])
    light = calm(light, resize(wet, PIXELS), side / PIXELS, s.fields is not None)
    x, y = pixel_centres((left, bottom, side), 256)
    wanted = np.minimum(c.seen(x, y), 120 * side) / 1000 * 1.2
    wanted = np.repeat(np.repeat(wanted, PIXELS // 256, 0), PIXELS // 256, 1)
    header = {"level": level, "east": left, "north": bottom + side, "side": side, "base": base, "unit": unit, **info}
    blocks = {"mesh": block, "photo": picture(foveate(light, wanted, side / PIXELS), QUALITY[level]), **shades(full=lie, sky=sky)}
    if (wet > 0.5).any():
        blocks["lakes"] = avif(np.rint(wet * 255).astype(np.uint8), 55)
    return pack.container(header, blocks)


def smooth_ground(job):
    key, cache, e, n = job
    course(key, cache).lumps(e, n)


def road_light(job):
    """Share of the sun and of the sky on a stretch of road, below trees and beside walls and mountains."""
    key, cache, first, last = job
    c = course(key, cache)
    d = (np.arange(first, last) + 0.5) * surface.ALONG
    offsets = (np.arange(surface.COLUMNS) + 0.5) * 2 * surface.REACH / surface.COLUMNS - surface.REACH
    line = np.column_stack([np.interp(d, c.d, c.xy[:, k]) for k in (0, 1)])
    right = np.column_stack([np.interp(d, c.d, c.bed.right[:, k]) for k in (0, 1)])
    right /= np.maximum(1e-6, np.linalg.norm(right, axis=1, keepdims=True))
    at = (line[:, None] + right[:, None] * offsets[None, :, None]).reshape(-1, 2)
    eye = np.repeat(np.interp(d, c.d, c.z), len(offsets)) + 0.1
    rim = 90
    left, bottom = np.floor(at.min(0)) - rim
    right_, top_ = np.ceil(at.max(0)) + rim
    low = c.survey.heights(left, bottom, right_, top_)
    high = np.fmax(c.survey.surface(left, bottom, right_, top_), low)
    wide = 4000
    box = (np.floor(at[:, 0].mean() / 100) * 100 - wide, np.floor(at[:, 1].mean() / 100) * 100 - wide)
    far = c.survey.far_heights((*box, box[0] + 2 * wide, box[1] + 2 * wide), (800, 800))
    sun = c.ride
    flat = math.hypot(sun[0], sun[2])
    start = np.full(len(at), 0.8)

    def edge(grid, x0, y1, cell, dx, dy, begin, reach):
        return stand._horizon(grid, (y1 - at[:, 1]) / cell, (at[:, 0] - x0) / cell, eye, begin, dx, dy, cell, reach)

    near = lambda dx, dy, reach: edge(high, left, top_, 0.5, dx, dy, start, reach)  # noqa: E731
    away = lambda dx, dy: edge(far, box[0], box[1] + 2 * wide, 10, dx, dy, start * 0 + 60, wide - 700)  # noqa: E731
    hills = away(sun[0] / flat, sun[2] / flat)
    sunny = np.clip((sun[1] / flat - np.maximum(near(sun[0] / flat, sun[2] / flat, rim), hills)) / 0.12 + 0.5, 0, 1)
    land = np.clip((sun[1] / flat - np.maximum(edge(low, left, top_, 0.5, sun[0] / flat, sun[2] / flat, start * 4, rim), hills)) / 0.12 + 0.5, 0, 1)
    sky = 0
    for k in range(12):
        a = 2 * math.pi * (k + 0.5) / 12
        t = np.maximum(0, np.maximum(near(math.cos(a), math.sin(a), 40), away(math.cos(a), math.sin(a))))
        sky = sky + 1 / (1 + t * t) / 12
    return np.stack([sunny, sky, land], -1).reshape(len(d), len(offsets), 3).astype(np.float32)


# How bright each kind of road is on average: asphalt, setts, gravel, concrete. Aerial photos show grey things brighter
# than they are beside grass.
BRIGHT = (0.235, 0.38, 0.32, 0.30)


def toned(cells, kind, edge):
    """The colours of the road, with every kind of surface as bright as it usually is. Also how bright the asphalt was.

    Below trees and cliffs the photo shows the road in the shade, dark and blue. There it takes the colour that it has
    before and after.
    """
    from scipy.ndimage import gaussian_filter1d

    d = (np.arange(len(cells)) + 0.5) * surface.ALONG
    of = kind[np.clip(np.rint(d).astype(int), 0, len(kind) - 1)]
    offsets = (np.arange(surface.COLUMNS) + 0.5) * 2 * surface.REACH / surface.COLUMNS - surface.REACH
    left, right = (np.interp(d, np.arange(len(v)) * surface.STEP, v)[:, None] for v in edge)
    inside = (offsets > 0.3 - left) & (offsets < right - 0.3)
    grey = 0.25
    for k, usual in enumerate(BRIGHT):
        rows = np.flatnonzero(of == k)
        if inside[rows].sum() < 100:
            continue
        on = inside[rows][..., None]
        mean = (cells[rows] * on).sum(1) / np.maximum(on.sum(1), 1)
        soft = lambda v, metres: gaussian_filter1d(v, metres / surface.ALONG, axis=0, mode="nearest")  # noqa: E731
        low = np.maximum(soft(mean, 5), 1e-4)
        bright = low @ daylight.WEIGHT
        typical = np.median(low[bright > np.median(bright) * 0.6], 0)
        blue = low[:, 2] / low[:, 0] * typical[0] / typical[2]
        trust = np.clip((bright / (typical @ daylight.WEIGHT) - 0.42) / 0.2, 0, 1) * np.clip((1.34 - blue) / 0.12, 0, 1)
        trust = np.maximum(soft(np.minimum(trust, (soft(trust, 3) > 0.7) * 1.0), 3), 1e-6)[:, None]
        # New asphalt is darker than old. Such differences stay, but smaller, and all of it is about as grey.
        level = np.where(bright[:, None] > 0, bright[:, None], 1) ** 0.7 * (typical @ daylight.WEIGHT) ** 0.3
        own = low / bright[:, None] / (typical / (typical @ daylight.WEIGHT))
        hue = typical / (typical @ daylight.WEIGHT) * (1 + np.clip((own - 1) * 0.4, -0.05, 0.05))
        wanted = level * hue
        around = (soft(wanted * trust, 60) + typical * 1e-5) / (soft(trust, 60) + 1e-5)
        wanted = wanted * trust + around * (1 - trust)
        grain = cells[rows] / low[:, None]
        # Red and blue cars leave their colour behind.
        value = np.maximum(grain @ daylight.WEIGHT, 1e-4)[..., None]
        odd = np.abs(grain / value - 1).max(-1, keepdims=True)
        grain = value * (1 + (grain / value - 1) * np.minimum(1, 0.05 / np.maximum(odd, 1e-6)))
        keep = np.where(trust[:, None] > 0.5, 1.0, 0.35)
        cells[rows] = wanted[:, None] * np.clip(1 + (grain - 1) * keep, 0.72, 1.35)
        mean = float(cells[rows][inside[rows]].mean(0) @ daylight.WEIGHT)
        print("road", ("asphalt", "setts", "gravel", "concrete")[k], len(rows) * surface.ALONG, "m, brightness", round(mean, 3), "unseen", round(float((trust < 0.5).mean()), 2))
        cells[rows] *= np.clip(usual / mean, 0.45, 1.4)
        grey = mean if k == 0 else grey
    return cells, grey


def other_day(c):
    """How much brighter the photo of the land shows the road than the one in which the road was measured."""
    if not c.survey.summer:
        return 1.0
    at = c.xy[::4, None] + c.bed.right[::4, None] * np.array([-1.2, -0.6, 0.6, 1.2])[:, None]
    then, now = (daylight.linear(roads.sample(c.survey, at, 0.5, land)) @ daylight.WEIGHT for land in (True, False))
    # Only where neither has shade on it.
    free = (then > 0.6 * np.median(then)) & (now > 0.6 * np.median(now))
    ratio = float(np.median(then[free]) / np.median(now[free]))
    print("photo of the land", round(ratio, 2), "times as bright", flush=True)
    return ratio


def folded(cells):
    """A long strip in columns of 512 m side by side."""
    tall = 1024
    strips = math.ceil(len(cells) / tall)
    full = np.concatenate([cells, np.repeat(cells[-1:], strips * tall - len(cells), 0)])
    return full.reshape(strips, tall, surface.COLUMNS, 3).transpose(1, 0, 2, 3).reshape(tall, strips * surface.COLUMNS, 3), strips, tall


def road_file(c, jobs):
    """The road: a point every 1.5 m or so, the colours of its surface, and everything painted on it."""
    names = osm_near(c.key, c.cache)
    cells, edge, lines, kind = surface.survey_road(c, names, jobs=jobs)
    if c.survey.fields is None:
        edge = pavements.edges(c, edge, surface.STEP)
    n = round(c.d[-1] / 1.5) + 1
    d = np.linspace(0, c.d[-1], n)
    at = lambda v: np.interp(d, c.d, v)  # noqa: E731
    from scipy.ndimage import gaussian_filter1d

    left, right = (np.interp(d, np.arange(len(v)) * surface.STEP, gaussian_filter1d(v, 6, mode="nearest")) for v in edge)
    left, right = (np.minimum(v, np.maximum(0.8, at(r) - 0.05)) for v, r in zip((left, right), c.room))
    e, north = c.origin
    track = np.column_stack([at(c.xy[:, 0]) - e, at(c.z), north - at(c.xy[:, 1]), (left + right) / 2, left, right, at(c.deck)])
    blocks = {"track": pack.squeeze(b"".join(pack.deltas(np.rint(track[:, k] * 100), 3) for k in range(7)))}
    cells, grey = toned(cells, kind, edge)
    grey *= other_day(c)
    c.grey_file.write_text(f"{grey:.4f}")
    sheet, strips, tall = folded(cells)
    blocks["tone"] = avif(np.rint(daylight.display(sheet) * 255).astype(np.uint8), 62)
    with ProcessPoolExecutor(jobs) as pool:
        light = np.concatenate(list(pool.map(road_light, [(c.key, c.cache, k, min(len(cells), k + 400)) for k in range(0, len(cells), 400)])))
    blocks["light"] = avif(np.rint(folded(light)[0] * 255).astype(np.uint8), 60)
    blocks["kind"] = pack.squeeze(kind.astype(np.uint8).tobytes())
    lines.sort(key=lambda t: t[0])
    c.lines_file.write_bytes(pickle.dumps([(t[0] * surface.STEP, t[1] * surface.STEP, np.asarray(t[2]), t[3]) for t in lines]))
    every = round(2 / surface.STEP)
    spots = [np.unique(np.r_[np.arange(0, t[1] - t[0], every), t[1] - t[0]]) for t in lines]
    offsets = [np.rint(np.asarray(t[2])[k] * 100) for t, k in zip(lines, spots)]
    column = lambda v, w: pack.deltas(np.asarray(v, np.int64), w)  # noqa: E731
    blocks["lines"] = pack.squeeze(
        column([t[0] for t in lines], 4) + column([t[1] - t[0] for t in lines], 4) + column([t[3] for t in lines], 1)
        + column([round(t[4] * 100) for t in lines], 1) + column(np.concatenate(offsets) if lines else [], 2)
    )
    header = {
        "nodes": n, "metres": len(kind), "strips": strips, "tall": tall, "columns": surface.COLUMNS, "along": surface.ALONG,
        "across": 2 * surface.REACH / surface.COLUMNS, "lines": len(lines), "spots": int(sum(map(len, spots))), "row": surface.STEP, "every": every,
        "grey": round(grey / BRIGHT[0], 3),  # how many times too bright the photo shows asphalt
    }
    return n, pack.container(header, blocks), edge


def look(job):
    """Find walls and plants on one square, and fetch its photo."""
    key, cache, e, n, photo = job
    c = course(key, cache)
    c.survey.fields.square(e, n)
    if photo:
        c.survey.photo(e, n, PIXELS)
    return e, n


def search(c, jobs, pick=None):
    """Look for walls and plants on all near squares and those round them, before anything else needs their heights."""
    from collections import Counter

    c.survey.homes()
    c.survey.roofs(0, 0)
    near = {s for s in c.squares()[1] if not pick or f"{s[0]}-{s[1]}" in pick}
    wanted = Counter((e + a, n + b) for e, n in near for a in (-1, 0, 1) for b in (-1, 0, 1))
    folder = c.survey.cache / "canary-fields"
    todo = [s for s in sorted(wanted, key=lambda s: c.bed.tree.query([s[0] * 1000 + 500, s[1] * 1000 + 500])[1]) if not (folder / f"{s[0]}-{s[1]}.pickle").exists()]
    with ProcessPoolExecutor(jobs) as pool:
        for done, (e, n) in enumerate(pool.map(look, [(c.key, c.cache, *s, s in near) for s in todo]), 1):
            print("looked at", e, n, done, "of", len(todo), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--course", required=True)
    p.add_argument("--only", default="road,things,1,2,3,4")
    p.add_argument("--squares")
    p.add_argument("--missing", action="store_true", help="go on with a build: leave out the squares that are newer than the road")
    p.add_argument("--jobs", type=int, default=6)
    a = p.parse_args()
    only = a.only.split(",")
    c = course(a.course, a.cache)
    out = DEST / a.course
    out.mkdir(parents=True, exist_ok=True)
    if c.survey.fields:
        search(c, a.jobs, set(a.squares.split(",")) if a.squares else None)
    c.suns()
    if "road" in only or not c.edges_file.exists():
        nodes, data, edge = road_file(c, a.jobs)
        (out / "road.bin").write_bytes(data)
        np.save(c.edges_file, edge)
        course.cache_clear()
        c = course(a.course, a.cache)
        meta = {"format": 1, "id": a.course, "east": c.origin[0], "north": c.origin[1], "length": float(c.d[-1]), "nodes": nodes}
        print("road", len(data) // 1000, "kB", flush=True)
    else:
        meta = json.loads((out / "course.json").read_text())
    c.houses(0, 0)
    near = [s for s in c.squares()[1] if not a.squares or "things" in only or f"{s[0]}-{s[1]}" in a.squares]
    fine = sorted({(e + i, n + j) for e, n in near for i in (-1, 0, 1) for j in (-1, 0, 1)})
    todo = [(a.course, a.cache, e, n) for e, n in fine if not (a.cache / "lumps" / f"{a.course}-{e}-{n}.npz").exists()]
    if todo:
        with ProcessPoolExecutor(a.jobs) as pool:
            list(pool.map(smooth_ground, todo))
        print("ground of", len(todo), "squares", flush=True)
    if "things" in only or not c.stay_file.exists():
        data = things.build(c).pack()
        (out / "things.bin").write_bytes(data)
        print("things", len(data) // 1000, "kB", flush=True)
        course.cache_clear()
        c = course(a.course, a.cache)
    squares = c.squares()
    print({k: len(v) for k, v in squares.items()}, "origin", c.origin, flush=True)
    pick = set(a.squares.split(",")) if a.squares else None
    jobs = [(k, e, n) for k in squares if str(k) in only for e, n in squares[k] if not pick or f"{e}-{n}" in pick]
    ridden = {(int(x // 1000), int(y // 1000)) for x, y in c.xy}
    jobs.sort(key=lambda j: (j[0], j[0] == 1 and j[1:] not in ridden))  # the squares that hold the road come first
    if a.missing:
        ready = (out / "things.bin").stat().st_mtime
        jobs = [j for j in jobs if not (out / f"{j[0]}-{j[1]}-{j[2]}.bin").exists() or (out / f"{j[0]}-{j[1]}-{j[2]}.bin").stat().st_mtime < ready]
    failed = []
    with ProcessPoolExecutor(a.jobs) as pool:
        work = {
            job: pool.submit(near_square, a.course, a.cache, *job[1:]) if job[0] == 1 else pool.submit(wide_square, a.course, a.cache, *job)
            for job in jobs
        }
        for (level, e, n), job in work.items():
            path = out / f"{level}-{e}-{n}.bin"
            try:
                data = job.result()
            except Exception as problem:  # one square must not cost the others
                failed.append(path.name)
                print("FAILED", path.name, repr(problem), getattr(problem.__cause__, "tb", ""), flush=True)
                continue
            if data is None:
                path.unlink(missing_ok=True)
                continue
            path.write_bytes(data)
            print(path.name, len(data) // 1000, "kB", flush=True)
    listed = {}
    for path in sorted(out.glob("[1234]-*.bin")):
        level, e, n = map(int, path.stem.split("-"))
        if (e, n) in squares[level]:
            listed.setdefault(str(level), []).append([e, n])
        else:
            path.unlink()
    meta["squares"], meta["sun"] = listed, [round(float(v), 5) for v in c.ride]
    meta["wind"], meta["mist"] = WIND.get(a.course, 0.55), MIST.get(a.course, 3e-5)
    meta["plants"] = "island" if c.survey.fields else "plants"
    (out / "course.json").write_text(json.dumps(meta, separators=(",", ":")) + "\n")
    print("total", sum(f.stat().st_size for f in out.iterdir()) // 1000, "kB")
    if failed:
        sys.exit(f"{len(failed)} squares failed: {' '.join(failed)}")


if __name__ == "__main__":
    main()
