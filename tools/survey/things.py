"""Everything along a course that is neither ground, road, tree nor house, for studio/survey/<course>/things.bin.

Walls, parapets, rails and posts at the road's edges are measured (rims.py). Other walls, fences, railways, bridges,
galleries, power lines, wind turbines, masts and street furniture come from swissTLM3D and OpenStreetMap.
"""

import math
import pickle
from functools import lru_cache

import numpy as np
from scipy.ndimage import gaussian_filter1d, map_coordinates, median_filter, minimum_filter1d

import ground
import houses
import osm
import pack
import rims
import road as roads
import tlm

# What a line is, and what it is made of. studio/survey/things.mjs knows the same numbers.
SHEET, BAR, RAIL, WIRE, TRACK, FENCE = range(6)
MASONRY, RUBBLE, CONCRETE, BLOCKS, KERB, STEEL, WOOD, HEDGE, ASPHALT, ARCADE, PLAIN = range(11)
SPOTS = (
    "post", "guide", "lamp", "bench", "bin", "stop", "milestone", "sign", "pass", "board", "fountain", "flag", "cross",
    "bollard", "pole", "pylon", "turbine", "mast", "pier", "barrier", "tower",
)
# Colours of old walls: granite in the Alps, limestone in the Jura, sandstone and lime at the lakes.
STONE = {"lanzarote": (98, 90, 83), "tremola": (152, 150, 144), "alpine": (150, 148, 142), "scheidegg": (140, 139, 133), "chasseral": (174, 168, 152), "leman": (166, 156, 136), "bielersee": (172, 165, 146)}
GREY, PALE, RUST, GRANITE = (152, 150, 144), (182, 180, 174), (118, 112, 104), (139, 139, 136)
# Steel rails that one can see in the photo, but too close to the painted line for the rule that finds the others:
# side of the road (-1 left, 1 right), from and to in metres.
RAILS = {"tremola": ((1, 2391, 2463), (1, 6294, 6347))}


class Ground:
    """Heights at single places: half-metre cells near the course, the regional model elsewhere."""

    def __init__(self, course):
        self.course, self.survey = course, course.survey
        self.square = lru_cache(maxsize=16)(self._square)

    def _square(self, e, n):
        box = (e * 1000, n * 1000, e * 1000 + 1000, n * 1000 + 1000)
        low, roofed, lumps = self.course.heights(*box)
        return low, np.fmax(self.survey.surface(*box) - lumps, low)

    def at(self, p):
        """(bare ground, whatever stands there) at places (n × 2)."""
        p = np.asarray(p, float)[:, :2]
        low, high = np.zeros(len(p)), np.zeros(len(p))
        km = np.floor(p / 1000).astype(int)
        for e, n in np.unique(km, axis=0):
            on = (km == (e, n)).all(1)
            q = p[on]
            where = [(n * 1000 + 1000 - q[:, 1]) / 0.5 - 0.5, (q[:, 0] - e * 1000) / 0.5 - 0.5]
            a, b = self.square(int(e), int(n))
            low[on], high[on] = (map_coordinates(z, where, order=1, mode="nearest") for z in (a, b))
        return low, high

    def far(self, p):
        p = np.asarray(p, float)[:, :2]
        a, b = np.floor(p.min(0) / 100) * 100 - 100, np.ceil(p.max(0) / 100) * 100 + 100
        cell = 10 if max(b - a) < 12000 else 50
        shape = tuple(int(v) for v in ((b - a) / cell)[::-1])
        z = self.survey.far_heights((*a, *b), shape)
        return map_coordinates(z, [(b[1] - p[:, 1]) / cell - 0.5, (p[:, 0] - a[0]) / cell - 0.5], order=1, mode="nearest")


def resample(p, step):
    """Points every `step` metres or so along a line, with the corners kept."""
    p = np.asarray(p, float)
    out = [p[:1]]
    for a, b in zip(p[:-1], p[1:]):
        n = max(1, math.ceil(np.linalg.norm(b[:2] - a[:2]) / step))
        out.append(a + (b - a) * (np.arange(1, n + 1) / n)[:, None])
    return np.vstack(out)


def aside(p):
    """Unit vectors to the right of a line at each of its points."""
    return roads.rightward(p[:, :2])


def simpler(columns, allowed=0.05):
    """Rows of a line that are needed so that no column is wrong by more than `allowed`. columns: rows × values."""
    keep = np.zeros(len(columns), bool)
    keep[[0, -1]] = True
    todo = [(0, len(columns) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        t = (np.arange(a + 1, b) - a) / (b - a)
        gap = np.abs(columns[a + 1 : b] - columns[a] - (columns[b] - columns[a]) * t[:, None]).max(1)
        k = int(gap.argmax())
        if gap[k] > allowed or b - a > 24:
            k = k if gap[k] > allowed else (b - a) // 2 - 1
            keep[a + 1 + k] = True
            todo += [(a, a + 1 + k), (a + 1 + k, b)]
    return np.flatnonzero(keep)


def crossings(c):
    """Bridges and galleries of other roads and railways: [(points, half width, gallery, railway)]."""
    for layer in ("STRASSE", "EISENBAHN"):
        for info, parts in tlm.layer(c.cache, c.key, layer):
            work = info.get("KUNSTBAUTE") or ""
            if "Bruecke" not in work and work != "Galerie":
                continue
            half = roads.CLASSES.get(info.get("OBJEKTART"), 0) if layer == "STRASSE" else 2.3
            for p in parts:
                long_ = np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1).sum()
                reach = 160 if half < 1.5 else 420 if long_ < 60 else 1800
                if long_ >= 5 and half >= 0.6 and c.bed.tree.query(p[:, :2])[0].min() < reach and not c.runs_along(p):
                    yield p, half, work == "Galerie", layer == "EISENBAHN"


class Things:
    def __init__(self, c):
        self.c, self.lines, self.spots, self.texts, self.holds = c, [], [], [], []
        self.known = None
        self.ground = Ground(c)
        self.stone = STONE.get(c.key, GREY)

    # -- collecting

    def line(self, kind, made, points, hue=GREY, width=0.0, height=0.0, second=None):
        points = np.asarray(points, float)
        if len(points) < 2 or not np.isfinite(points).all():
            return
        if second is not None:
            second = np.asarray(second, float)
            keep = simpler(np.column_stack([points, second]))
            points = np.vstack([points[keep], second[keep]])
        elif kind != WIRE:
            points = points[simpler(points)]
        self.lines.append((kind, made, tuple(int(v) for v in hue), width, height, points))

    def hold(self, face, foot, back, top):
        """A wall that holds the ground. face, back: its line at the foot and behind its top (n × 2). foot, top: heights."""
        way = np.asarray(back, float)[:, :2] - np.asarray(face, float)[:, :2]
        thick = np.linalg.norm(way, axis=1)
        self.holds.append(np.column_stack([np.asarray(face, float)[:, :2], way / np.maximum(1e-6, thick)[:, None], foot, top, thick]))

    def spot(self, kind, x, y, z, turn=0.0, size=1.0, hue=(255, 255, 255), note=0):
        """z: height above the sea. turn: the way it faces, in degrees clockwise from north."""
        self.spots.append((SPOTS.index(kind), x, y, z, turn % 360, size, hue, note))

    def text(self, words):
        if words not in self.texts:
            self.texts.append(words)
        return self.texts.index(words) + 1

    # -- the road's own edges

    def pavements(self, walls):
        """Pavements and islands with their kerbs. The bed of the road is raised there. walls: what holds the ground beside
        the road."""
        import pavements
        import shapely

        c = self.c
        if c.survey.fields:
            shapes, kerbs = [], []
        else:
            shapes, kerbs = pavements.surveyed(c)
            ways = [
                shapely.LineString(p[:, :2]) for info, parts in tlm.layer(c.cache, c.key, "STRASSE") for p in parts
                if roads.CLASSES.get(info.get("OBJEKTART"), 0) > 1.7 and len(p) > 1 and self.near(p, 30) and not c.runs_along(p) and not info.get("STUFE", "0").startswith("-")
            ]
            more = pavements.guessed(c, self.homes(c.xy), ways, walls)
            shapes, kerbs = shapes + more[0], kerbs + more[1]
        c.paths_file.write_bytes(pickle.dumps((shapes, kerbs)))
        c.bed.paths = pavements.Pavements(shapes, kerbs)
        for line, up in kerbs:
            q = pavements.walk(line, 2.0)
            right = pavements.side(q)
            natural = self.ground.at(q)[0]
            top = c.bed.level(q + right * 0.13, natural) + 0.012
            foot = np.column_stack([q + right * 0.07, top - up - 0.12])
            self.line(BAR, KERB if up < 0.2 else CONCRETE, foot, GRANITE, 0.15, 0, second=np.column_stack([foot[:, :2], top]))

    def mapped(self):
        """The walls that maps know beside the road, and the ground that the cadastral survey covers there, as trees of
        points, or None."""
        import cadastre
        from scipy.spatial import cKDTree

        c = self.c
        lines = [p for name, kinds in (("MAUER", None), ("VERBAUUNG", ("Trockenmauer",))) for info, parts in tlm.layer(c.cache, c.key, name) if not kinds or info.get("OBJEKTART") in kinds for p in parts]
        data = cadastre.load(c.survey, c.key, c.xy)
        lines += [rings[0] for kind, rings in data["SOSF"] + data["SOLI"] if kind == "Mauer"]
        lines += [p for _, tags, p in osm.load(c.cache, c.key) if tags.get("barrier") in ("wall", "retaining_wall", "city_wall")]
        near = [resample(p, 0.5)[:, :2] for p in lines if len(p) > 1 and self.near(p, 15)]
        ground = [resample(rings[0], 5)[:, :2] for _, rings in data["LCSF"] if self.near(rings[0], 15)]
        return [cKDTree(np.vstack(v)) if v else None for v in (near, ground)]

    def vineyards(self):
        """The vineyards beside the road, with the few metres round them."""
        import shapely

        c = self.c
        rings = [parts for info, parts in tlm.layer(c.cache, c.key, "NUTZUNGSAREAL") if info.get("OBJEKTART") == "Reben"]
        rings += [[p] for _, tags, p in osm.load(c.cache, c.key) if tags.get("landuse") == "vineyard" and len(p) > 3]
        shapes = [shapely.Polygon(r[0][:, :2]).buffer(4) for r in rings if len(r[0]) > 3 and self.near(r[0], 40)]
        return shapely.union_all(shapes) if shapes else None

    def real(self, places, high, home, known, listed, vines):
        """Where a step in the ground is a wall. The height grid cannot tell a wall from a cut in rock or a steep bank, but
        maps know most walls. Beside a house a low step is one too, and more so where no survey lists the walls. Vineyards
        lie on terraces, and every step in them is a wall."""
        import shapely

        on = known.query(places)[0] < 2.0 if known is not None else np.zeros(len(places), bool)
        free = listed.query(places)[0] > 40 if listed is not None else np.ones(len(places), bool)
        on |= (home < np.where(free, 18, 13)) & (high < np.where(free, 4.5, 3.0))
        if vines is not None:
            on |= shapely.contains_xy(vines, places) & (high < 7)
        return rims.runs(rims.closed(on, 13), 7)

    def edges(self, painted, paint):
        """painted: white edge lines as (hand, first metre, last metre), which are no kerbs. paint: places on all lines, as
        (metre, metres to the right of the road's middle), which are no posts."""
        from scipy.spatial import cKDTree

        c = self.c
        paint = cKDTree(paint * (0.4, 1)) if len(paint) else None
        vines = None if c.survey.fields else self.vineyards()
        length = c.d[-1]
        d = np.arange(0, length, rims.ROW)
        fine = np.arange(0, length, rims.FINE)
        z = np.interp(d, c.d, c.z)
        rock = np.interp(d, c.d, c.kinds == 1) > 0.5  # paved with stones, so with stone posts too
        old = np.convolve(rock, np.ones(241), "same") > 20
        home = self.homes(np.column_stack([np.interp(d, c.d, c.xy[:, k]) for k in (0, 1)]))
        town, self.close = home < 24, home < 15
        known, listed = (None, None) if c.survey.fields else self.mapped()
        stay = np.full((2, len(d)), 9.0, np.float32)  # from here on the ground keeps its measured height
        for hand in (-1, 1):
            at = rims.spots(c, hand, d, rims.OUT)
            low, high = rims.read(c.survey, at)
            low, high = low - z[:, None], high - z[:, None]
            place = lambda k, off, up: np.column_stack([rims.spots(c, hand, d[k], off[:, None])[:, 0], z[k] + up])  # noqa: E731,B023
            taken = np.zeros(len(d), bool)
            deck = np.interp(d, c.d, c.deck) > 0.5
            steps = []
            for name, a, b, *columns in [] if c.survey.fields else rims.standing(c, hand, d, low):
                taken[a : b + 1] = True
                middle = rims.spots(c, hand, d[a : b + 1], ((columns[0] + columns[1]) / 2)[:, None])[:, 0]
                for i, j in self.real(middle, np.abs(columns[3] - columns[2]), home[a : b + 1], known, listed, vines):
                    steps.append((name, a + i, a + j, *(v[i : j + 1] for v in columns)))
            for name, a, b, inner, outer, zi, zo in steps:
                k = np.arange(a, b + 1)
                if deck[k].mean() > 0.5:
                    continue
                # The height grid spreads the step over a metre or so. The stones stand in the middle of it.
                lean = np.clip(0.1 * np.abs(zo - zi), 0.05, 0.4)
                face = inner + np.clip((outer - inner - lean) / 2, 0.08, 0.7)
                if name == "up":
                    foot = place(k, face, np.minimum(zi, 0) - 0.3)
                    top = place(k, face + lean, zo + 0.05)
                    back = place(k, face + lean + 0.47, zo + 0.05)
                    self.line(SHEET, MASONRY, foot, self.stone, second=top)
                    self.line(SHEET, BLOCKS, top, self.stone, second=back)
                    self.hold(foot, z[k] + zi, back, z[k] + zo)
                    stay[(hand + 1) // 2, k] = face - 0.02
                else:
                    top = place(k, face, np.minimum(zi, 0) - 0.03)
                    foot = place(k, face + lean, zo - 0.35)
                    self.line(SHEET, MASONRY, top, self.stone, second=foot)
                    self.line(SHEET, BLOCKS, place(k, np.maximum(face - 0.35, 0.02), np.minimum(zi, 0) - 0.03), self.stone, second=top)
                    self.hold(foot, z[k] + zo, place(k, np.maximum(face - 0.22, 0.02), zi * 0), z[k] + np.minimum(zi, 0))
                    stay[(hand + 1) // 2, k] = face - 0.05
            value, vivid = rims.pictures(c, hand, fine)
            on, off, width, _ = rims.pale(value, vivid)
            on, off, width = (np.r_[v, np.repeat(v[-1:], len(d) - len(v))][: len(d)] for v in (on, off, width))
            for side, first, last in painted:
                if side == hand:
                    on &= ~((d > first - 1) & (d < last + 1) & (off < 0.35))
            if c.bed.paths is not None and c.bed.paths.near is not None:  # its kerb stands already
                on &= c.bed.paths.near.query(place(np.arange(len(d)), off, off * 0)[:, :2])[0] > 1.3
            column = np.clip(np.searchsorted(rims.OUT, off + 1.2), 0, len(rims.OUT) - 1)
            behind = low[np.arange(len(d)), column]
            lower = median_filter(behind, 21, mode="nearest") < -0.35
            level = median_filter(np.abs(behind), 21, mode="nearest") < 0.55
            ledge, _ = rims.ledge(low, high)
            for what, there in (("parapet", on & lower & ~deck), ("kerb", on & level & ~lower & ~taken & ~deck)):
                for a, b in rims.runs(rims.closed(there, 7), 9 if what == "parapet" else round(12 / rims.ROW)):
                    k = np.arange(a, b + 1)
                    middle = median_filter(off[k], 15, mode="nearest")
                    if what == "kerb" and (old | town)[k].mean() < 0.7:
                        continue  # a pale verge
                    if what == "parapet":
                        seen = ledge[k][ledge[k] > 0.2]
                        if old[k].mean() < 0.5 and len(seen) < 0.45 * len(k):
                            continue
                        up = float(np.clip(np.median(seen), 0.32, 0.9)) if len(seen) > 0.15 * len(k) else 0.42
                        wide = float(np.clip(np.median(width[k]), 0.35, 0.6))
                        foot = place(k, middle, np.full(len(k), -0.35))
                        self.line(BAR, BLOCKS, foot, self.stone, wide, 0, second=foot + (0, 0, 0.35 + up))
                    else:
                        foot = place(k, middle, np.full(len(k), -0.2))
                        self.line(BAR, KERB, foot, self.stone if old[k].mean() > 0.5 else GRANITE, float(np.clip(np.median(width[k]), 0.18, 0.34)), 0, second=foot + (0, 0, 0.32))
            posts = rims.posts(value, fine)
            if paint is not None and len(posts):
                m, beyond = np.array([p[:2] for p in posts]).T
                across = hand * (np.interp(m, c.d, c.wide[(hand + 1) // 2]) + beyond)
                posts = [p for p, gap in zip(posts, paint.query(np.column_stack([m * 0.4, across]))[0]) if gap > 0.4]
            self.rows(hand, d, z, posts, on & lower, off, old, deck, low, value)
        return d, stay

    def homes(self, p):
        """Metres from places to the nearest corner of a house."""
        from scipy.spatial import cKDTree

        c = self.c
        squares = {(int(e) + a, int(n) + b) for e, n in np.unique(np.floor(p / 1000), axis=0) for a in (-1, 0, 1) for b in (-1, 0, 1)}
        corners = [houses.footprint(h).reshape(-1, 2) for s in sorted(squares) for h in c.houses(*s)]
        return cKDTree(np.concatenate(corners)).query(p)[0] if corners else np.full(len(p), 999.0)

    def rows(self, hand, d, z, posts, parapet, strip, old, deck, low, value):
        """Rows of posts: granite on the old roads, a steel rail on the others."""
        run, done = [], [0]
        falls = median_filter(low[:, (rims.OUT > 2) & (rims.OUT < 4.1)].min(1), 9, mode="nearest") < -0.5

        def finish():
            if len(run) > 4:
                m = np.array([p[0] for p in run])
                a, b = np.searchsorted(d, m[0] - 1.5), min(len(d), np.searchsorted(d, m[-1] + 1.5)) - 1
                line = median_filter(np.array([max(0.12, p[1]) for p in run]), 5, mode="nearest")
                # Tufts of grass, shadows of a fence and patches repeat as evenly. A rail shines in the photo, and the
                # ground behind it falls.
                rail = lambda k: rims.shine(value, k, np.interp(d[k], m, line)) & falls[k] & ~deck[k]  # noqa: E731
                listed = [(p, q) for side, p, q in RAILS.get(self.c.key, ()) if side == hand and p < m[-1] and q > m[0]]
                if listed:
                    a, b = (int(np.searchsorted(d, v)) for v in listed[0])
                if listed or rail(np.arange(a, b + 1)).mean() > 0.7:
                    while a - 8 > done[0] and rail(np.arange(a - 8, a)).mean() > 0.6:
                        a -= 4
                    while b + 8 < len(d) and rail(np.arange(b + 1, b + 9)).mean() > 0.6:
                        b += 4
                    k = np.arange(a, b + 1)
                    p = np.column_stack([rims.spots(self.c, hand, d[k], np.interp(d[k], m, line)[:, None])[:, 0], z[k] - 0.02])
                    self.line(RAIL, STEEL, p, (178, 180, 180), 4.0 if np.median(np.diff(m)) > 3 else 2.0, 0.75)
                    done[0] = b
            run.clear()

        for m, off, gap, _ in posts:
            i = min(len(d) - 1, int(m / rims.ROW))
            if self.close[i] and not old[i]:
                continue  # in a street these are parked cars
            if old[i]:
                off = strip[i] if parapet[i] else max(0.15, off)
                x, y = rims.spots(self.c, hand, d[i : i + 1], np.array([[off]]))[0, 0]
                self.spot("post", x, y, z[i] - 0.1, float(np.degrees(np.arctan2(*self.c.bed.along[min(len(self.c.d) - 1, int(m))]))), 0.86 + 0.06 * math.sin(m * 7), self.stone)
                continue
            if run and m - run[-1][0] > 5.2 * max(1, gap / 4) + 8:
                finish()
            if not deck[i] and i > done[0]:
                run.append((m, off))
        finish()

    # -- what maps know

    def near(self, points, reach):
        return self.c.bed.tree.query(np.asarray(points, float)[:, :2])[0].min() < reach

    def standing(self, points, made, hue, width, least=0.4, most=6.0, usual=None):
        """A wall, hedge or the like along a line, as high as the surface model shows it."""
        p = resample(points, 1.0)[:, :2]
        right = aside(p)
        out = np.arange(-3, 3.01, 0.25)
        low, high = (v.reshape(len(p), -1) for v in self.ground.at((p[:, None] + right[:, None] * out[:, None]).reshape(-1, 2)))
        n = min(len(p), 9) | 1
        calm = lambda v: median_filter(v, n, mode="nearest")  # noqa: E731

        def steady(off):
            # Walls run on evenly. Where the search jumped to something else, the line of the rest goes on.
            usual = median_filter(off, min(len(off), 31) | 1, mode="nearest")
            return gaussian_filter1d(np.where(np.abs(off - usual) < 0.45, off, usual), 2, mode="nearest")

        near = np.abs(out) <= 1.5
        across = np.median(low[:, out >= 2].mean(1) - low[:, out <= -2].mean(1))
        ridge = high - low
        ridge = (ridge + np.roll(ridge, 1, 1) + np.roll(ridge, -1, 1)) / 3
        pick = lambda grid, at: grid[np.arange(len(p)), np.clip(np.rint((at + 3) / 0.25).astype(int), 0, len(out) - 1)]  # noqa: E731
        holds = made != HEDGE and abs(across) > 0.6
        # The map is right to a metre or so. The step in the ground, or the ridge on it, shows the exact line.
        if holds:
            up = 1 if across > 0 else -1
            step = np.where(near, up * (np.roll(low, -2, 1) - np.roll(low, 2, 1)), -9)
            off = steady(calm(out[step.argmax(1)]))
            foot, back = pick(low, off - up * 0.75), pick(low, off + up * 0.75)
            foot = np.clip(2 * foot - pick(low, off - up * 1.25), foot - 0.3, foot + 0.4)  # the slope goes on to the face
        else:
            off = np.where(near, ridge, -9).argmax(1)
            off = steady(calm(out[off])) if np.median(ridge[np.arange(len(p)), off]) > 0.35 else np.zeros(len(p))
            foot, back = np.minimum(pick(low, off - 0.75), pick(low, off + 0.75)), np.maximum(pick(low, off - 0.75), pick(low, off + 0.75))
        top = np.max([pick(high, off + s) for s in (-0.25, 0, 0.25)], 0)
        p = p + right * off[:, None]
        # Under a tree only its crown was measured. A wall is as high there as where nothing hangs over it.
        wide, little = ((1.75, 2.0), 1.2) if made == HEDGE else ((1.25, 1.5), 0.5)
        bare = np.max([pick(ridge, off + s * at) for s in (-1, 1) for at in wide], 0) < little
        bare = minimum_filter1d(bare.astype(np.uint8), 3, mode="nearest") > 0
        enough = bare.sum() >= max(3, 0.1 * len(p))
        if holds:
            rise = np.clip(top - back, 0, 1.2)
            top = back + np.where(bare, rise, np.minimum(rise, np.median(rise[bare]) if enough else 0.1))
        tall = calm(np.maximum(top, back) - foot)
        if not holds:
            seen = np.maximum(top, back) - foot
            rest = np.median(seen[bare]) if enough else usual or 0.9
            tall = np.where(bare, np.minimum(tall, seen + 0.3), np.minimum(tall, rest))
            tall = np.minimum(tall, np.percentile(tall, 35) + 0.5)
        elif len(tall) > 6:
            tall = rims.even(foot + tall, 12) - foot
        if usual is not None and np.median(tall) < least:
            tall = np.maximum(tall, usual)
        tall = np.clip(tall, least, most)
        # Beside the road the ground is cut down to it.
        deep = np.minimum(foot, self.c.bed.level(p, foot)) - 0.3
        self.line(BAR, made, np.column_stack([p, deep]), hue, width, 0, second=np.column_stack([p, foot + tall]))
        if holds:
            face, behind = p - right * up * width / 2, p + right * up * (width / 2 + 0.05)
            self.hold(face, foot, behind, np.minimum(back, foot + tall))

    def clear(self, p):
        """The parts of a mapped line that keep off the asphalt. Maps draw the wall of a stream right across the bridge."""
        q = resample(p, 0.5)
        free = self.c.bed.nearest(q[:, :2])[0] > 0.2
        return [p] if free.all() else [q[a : b + 1] for a, b in rims.runs(free, 3)]

    def unmeasured(self, p):
        """The parts of a mapped wall that do not stand where the road's own walls have been measured already."""
        from scipy.spatial import cKDTree

        if self.known is None:
            rows = [resample(t[5][: len(t[5]) // 2], 1.0)[:, :2] for t in self.lines if t[0] in (SHEET, BAR) and t[1] in (MASONRY, BLOCKS, KERB)]
            self.known = cKDTree(np.vstack(rows)) if rows else cKDTree(np.zeros((0, 2)))
        out = []
        for p in self.clear(p):
            q = resample(p, 1.0)
            free = self.known.query(q[:, :2])[0] > 1.8 if self.known.n else np.ones(len(q), bool)
            out += [p] if free.all() else [q[a : b + 1] for a, b in rims.runs(free, 5)]
        return out

    def plots(self):
        """Walls, hedges, stairs and fountains of the cadastral survey."""
        import cadastre

        c = self.c
        if c.survey.fields:
            return
        data = cadastre.load(c.survey, c.key, c.xy)
        reach = 260 if len(c.d) > 30000 else 320
        long_ = lambda p: np.linalg.norm(np.diff(p, axis=0), axis=1).sum()  # noqa: E731
        some = [(line, thick) for kind, rings in data["SOSF"] if kind == "Mauer" and self.near(rings[0], reach) for line, thick in cadastre.thin(rings[0])]
        some += [(rings[0], 0.35) for kind, rings in data["SOLI"] if kind == "Mauer" and self.near(rings[0], reach)]
        homes = self.homes(np.array([p.mean(0) for p, _ in some])) if some else ()
        for (p, thick), home in zip(some, homes):
            if long_(p) < 0.8 or c.beside(p, 0.3):
                continue
            # Between newer houses walls are of concrete or plaster, elsewhere of stone. No survey says which.
            smooth = home < 18 and math.sin(p[0, 0] * 3.7 + p[0, 1] * 5.3) > 0.15
            for q in self.unmeasured(p):
                self.standing(q, CONCRETE if smooth else MASONRY, PALE if smooth else self.stone, float(np.clip(thick, 0.16, 1.1)), 0.3, 7.0, usual=0.9)
        self.known = None
        for kind, rings in data["SOSF"]:
            if kind == "schmale_bestockte_Flaeche" and self.near(rings[0], 160):
                for p, thick in cadastre.thin(rings[0], 3.2):
                    if long_(p) > 1.5 and not c.beside(p, 0.3):
                        for q in self.clear(p):
                            self.standing(q, HEDGE, (74, 96, 44), float(np.clip(thick, 0.5, 2.2)), 0.7, 3.2, usual=1.4)
            elif kind == "Brunnen" and self.near(rings[0], 140):
                x, y = rings[0].mean(0)
                self.spot("fountain", x, y, float(self.ground.at(np.array([[x, y]]))[0][0]) - 0.05, 0, 1.0, self.stone)
        # Every single step of a staircase has its own line.
        steps = [rings[0] for kind, rings in data["SOLI"] if kind == "wichtige_Treppe" and len(rings[0]) == 2 and 0.5 < long_(rings[0]) < 9 and self.near(rings[0], 90)]
        if steps:
            z = self.ground.at(np.array([p.mean(0) for p in steps]))[0]
            for p, up in zip(steps, z):
                foot = np.column_stack([p, np.full(2, up - 0.35)])
                self.line(BAR, CONCRETE, foot, PALE, 0.31, 0, second=foot + (0, 0, 0.38))

    def walls(self):
        if self.c.survey.fields:
            return  # every square has its own
        for name, kinds in (("MAUER", None), ("VERBAUUNG", ("Trockenmauer",))):
            for info, parts in tlm.layer(self.c.cache, self.c.key, name):
                if kinds and info.get("OBJEKTART") not in kinds:
                    continue
                for p in parts:
                    if len(p) > 1 and self.near(p, 420) and not self.c.beside(p, 2.4):
                        dry = info.get("OBJEKTART") == "Trockenmauer"
                        for q in self.unmeasured(p):
                            self.standing(q, RUBBLE if dry else MASONRY, self.stone, 0.6 if dry else 0.45, 0.6, usual=0.9)
        self.known = None
        for _, tags, p in osm.load(self.c.cache, self.c.key):
            kind = tags.get("barrier")
            if kind is None or len(p) < 2 or not self.near(p, 160) or self.c.beside(p, 1.6):
                continue
            if kind in ("wall", "retaining_wall", "city_wall"):
                dry = tags.get("wall") in ("dry_stone",)
                stone = dry or tags.get("material") in ("stone", "masonry") or kind == "city_wall"
                for q in self.unmeasured(p):
                    self.standing(q, RUBBLE if dry else MASONRY if stone else CONCRETE, self.stone if stone else PALE, 0.35, 0.5, usual=1.1)
            elif kind == "hedge":
                for q in self.clear(p):
                    self.standing(q, HEDGE, (74, 96, 44), 0.9, 0.7, 3.2, usual=1.4)
            elif kind == "guard_rail":
                for q in (resample(q, 2.0) for q in self.clear(p)):
                    self.line(RAIL, STEEL, np.column_stack([q[:, :2], self.ground.at(q)[0]]), (178, 180, 180), 4.0, 0.75)
            elif kind == "fence":
                wood = tags.get("fence_type") in ("wood", "split_rail", "pole") or tags.get("material") == "wood"
                for q in (resample(q, 2.0) for q in self.clear(p)):
                    self.line(FENCE, WOOD if wood else STEEL, np.column_stack([q[:, :2], self.ground.at(q)[0]]), (132, 108, 78) if wood else (150, 154, 150), 2.4, 1.15)

    def bridges(self):
        """Bridges and galleries of other roads, with the heights that the map has for them."""
        for p, half, gallery, rails in crossings(self.c):
            if gallery:
                self.gallery(p, half + 0.6)
            else:
                self.bridge(p, half + 0.45, rails)

    def bridge(self, p, half, rails):
        p = resample(p, 4.0)
        right = aside(p)
        long_ = np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1).sum()
        deep = 0.35 if half < 1.8 else float(np.clip(0.5 + long_ / 60, 0.6, 2.2))
        side = lambda off, up: np.column_stack([p[:, :2] + right * off, p[:, 2] + up])  # noqa: E731
        self.line(SHEET, CONCRETE if rails else ASPHALT, side(-half, 0.02), PALE, second=side(half, 0.02))
        self.line(SHEET, PLAIN, side(half, -deep), (120, 118, 112), second=side(-half, -deep))
        for hand in (-1, 1):
            foot = side(hand * half, -deep)
            self.line(BAR, CONCRETE, foot, PALE, 0.3, 0, second=foot + (0, 0, deep + (0.12 if half < 1.8 else 0.3)))
            self.line(RAIL if half > 2.2 and not rails else FENCE, STEEL, side(hand * half, 0.12 if half < 1.8 else 0.3), (150, 154, 152), 2.0, 0.75 if half > 2.2 else 1.0)
        # Piers where the ground lies far below.
        d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1))]
        count = round(long_ / 34)
        if count < 2 or half < 1.8:
            return
        for m in np.arange(1, count) / count * long_:
            q = np.array([np.interp(m, d, p[:, k]) for k in range(3)])
            k = min(len(right) - 1, int(np.searchsorted(d, m)))
            ground = min(self.ground.far(q[None])[0], q[2])
            tall = q[2] - deep - ground
            if tall > 3:
                self.spot("pier", q[0], q[1], ground - 1.5, float(np.degrees(np.arctan2(*right[k]))), tall + 1.5, PALE, int(np.clip(half * 20, 0, 255)))

    def gallery(self, p, half):
        """A road under a roof against stones and avalanches: from below one sees a row of pillars with dark gaps."""
        p = resample(p, 5.0)
        right = aside(p)
        ground = [self.ground.far(p[:, :2] + right * s * 25).mean() for s in (-1, 1)]
        hand = 1 if ground[1] < ground[0] else -1
        out = half + 1.2
        side = lambda off, up: np.column_stack([p[:, :2] + right * hand * off, p[:, 2] + up])  # noqa: E731
        self.line(SHEET, ARCADE, side(out, -1.6), PALE, second=side(out, 5.0))
        self.line(BAR, CONCRETE, side(out + 0.1, 4.6), PALE, 0.7, 0, second=side(out + 0.1, 5.7))
        self.line(SHEET, CONCRETE, side(out, 5.3), PALE, second=side(-half, 5.8))
        for k in (0, -1):
            a, b = side(out, -1.0)[k], side(-half, -1.0)[k]
            self.line(SHEET, CONCRETE, np.array([a, b]), PALE, second=np.array([a + (0, 0, 6.4), b + (0, 0, 6.8)]))

    def deck(self):
        """The course's own bridges: sides and railings. The road surface itself is part of road.bin."""
        c = self.c
        for a, b in rims.runs(c.deck > 0.5, 5):
            k = np.arange(max(0, a - 1), min(len(c.d), b + 2))
            for hand in (-1, 1):
                edge = c.wide[(hand + 1) // 2, k]
                at = lambda off, up: np.column_stack([c.xy[k] + c.bed.right[k] * (hand * (edge + off))[:, None], c.z[k] + up])  # noqa: E731,B023
                deep = float(np.clip(0.6 + (b - a) / 60, 0.8, 2.0))
                foot = at(0.35, -deep)
                stone = c.kinds[k].mean() > 0.5 and np.mean(c.kinds[k] == 1) > 0.4
                self.line(BAR, MASONRY if stone else CONCRETE, foot, self.stone if stone else PALE, 0.5, 0, second=at(0.35, 0.75 if stone else 0.22))
                if not stone:
                    self.line(RAIL, STEEL, at(0.35, 0.2), (170, 173, 172), 2.0, 0.85)
            left, right = (np.column_stack([c.xy[k] + c.bed.right[k] * (h * (c.wide[(h + 1) // 2, k] + 0.4))[:, None], c.z[k] - deep]) for h in (-1, 1))
            self.line(SHEET, PLAIN, right, (120, 118, 112), second=left)

    def railways(self):
        for info, parts in tlm.layer(self.c.cache, self.c.key, "EISENBAHN"):
            if info.get("KUNSTBAUTE") in ("Tunnel", "in/auf Gebaeude") or info.get("AUSSER_BETRIEB") == "Wahr":
                continue
            narrow = info.get("OBJEKTART") != "Normalspur"
            for p in parts:
                if len(p) < 2 or not self.near(p, 700):
                    continue
                q = resample(p, 3.0)
                if "Bruecke" not in (info.get("KUNSTBAUTE") or ""):
                    q[:, 2] = np.where(np.abs(q[:, 2] - self.ground.at(q)[0]) < 3, self.ground.at(q)[0] + 0.12, q[:, 2])
                self.line(TRACK, CONCRETE, q, (150, 140, 128), 1.0 if narrow else 1.435, 0)
                # Masts of the overhead line every 50 m or so.
                right = aside(q)
                d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q[:, :2], axis=0), axis=1))]
                tops = []
                for m in np.arange(18, d[-1], 50):
                    k = int(np.searchsorted(d, m))
                    foot = q[k, :2] + right[k] * 2.6
                    self.spot("pole", *foot, q[k, 2] - 0.2, float(np.degrees(np.arctan2(*-right[k]))), 7.4, (138, 142, 140), 1)
                    tops.append([*(q[k, :2]), q[k, 2] + 5.6])
                if len(tops) > 1:
                    self.line(WIRE, STEEL, tops, (70, 74, 74), 0.012, 0.15)

    def power(self):
        """Lines overhead. The corners of the map's lines are the pylons, with the height of the wires."""
        done = {}
        for info, parts in tlm.layer(self.c.cache, self.c.key, "LEITUNG"):
            if info.get("OBJEKTART") not in ("Stromleitung", "Telefonleitung"):
                continue
            phone = info["OBJEKTART"] == "Telefonleitung"
            for p in parts:
                if len(p) < 2 or not self.near(p, 900 if phone else 2600):
                    continue
                ground = self.ground.far(p)
                right = aside(p)
                span = np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1)
                tall = np.clip(p[:, 2] - ground, 6 if phone else 9, 85)
                big = np.median(tall) > 22
                reach = 7.5 if big else 1.4
                for k, q in enumerate(p):
                    key = (round(q[0] / 4), round(q[1] / 4))
                    if key not in done:
                        done[key] = True
                        turn = float(np.degrees(np.arctan2(*right[k])))
                        self.spot("pylon" if big else "pole", q[0], q[1], ground[k] - 0.5, turn, tall[k] + (3.5 if big else 0.6), (150, 156, 156) if big else (112, 92, 70), 0)
                for off, up in ((0, 0.2),) if phone else ((-reach, 0), (0, 5.0 if big else 0.3), (reach, 0)):
                    wire = np.column_stack([p[:, :2] + right * off, ground + tall + (up if big else up)])
                    self.line(WIRE, STEEL, wire, (72, 76, 78), 0.03 if big else 0.012, float(np.clip(np.median(span) / 45, 0.6, 14)))

    def landmarks(self):
        for info, parts in tlm.layer(self.c.cache, self.c.key, "VERSORGUNGSBAUTE_PKT"):
            kind = info.get("OBJEKTART")
            p = parts[0][0]
            if not self.near(p[None], 9000 if kind in ("Windturbine", "Antenne gross") else 2200):
                continue
            ground = float(self.ground.far(p[None])[0])
            tall = float(p[2] - ground)
            if kind == "Windturbine":
                self.spot("turbine", p[0], p[1], ground - 1, 300, max(60.0, tall), (232, 234, 234))
            elif kind == "Antenne gross":
                self.spot("tower", p[0], p[1], ground - 1, 0, max(20.0, tall), (196, 196, 192))
            elif kind == "Antenne klein" and tall > 6:
                self.spot("mast", p[0], p[1], ground - 0.5, 0, tall, (170, 174, 174))

    def furniture(self):
        """Street furniture from OpenStreetMap, turned to the road it stands at."""
        c = self.c
        wanted = {
            ("information", "guidepost"): "guide", ("highway", "street_lamp"): "lamp", ("amenity", "bench"): "bench",
            ("amenity", "waste_basket"): "bin", ("highway", "bus_stop"): "stop", ("historic", "milestone"): "milestone",
            ("information", "board"): "board", ("information", "map"): "board", ("amenity", "fountain"): "fountain",
            ("man_made", "flagpole"): "flag", ("historic", "wayside_cross"): "cross", ("barrier", "bollard"): "bollard",
            ("power", "pole"): "pole", ("barrier", "lift_gate"): "barrier", ("man_made", "cross"): "cross", ("mountain_pass", "yes"): "pass",
        }
        size = {"guide": 2.9, "lamp": 7.5, "bench": 1.0, "bin": 0.95, "stop": 2.7, "milestone": 0.95, "board": 2.1, "fountain": 1.0, "flag": 7.0, "cross": 2.4, "bollard": 0.85, "pole": 8.0, "barrier": 1.0, "pass": 2.2}
        found = [(tags, p) for _, tags, p in osm.load(c.cache, c.key) if len(p) == 1 or tags.get("amenity") in ("bench", "fountain")]
        along = c.bed.tree.query(np.array([p.mean(0) for _, p in found]))[1] if found else ()
        for k in np.argsort(along, kind="stable"):  # one place after another, because the heights are kept by square
            tags, p = found[k]
            kind = next((v for (k, w), v in wanted.items() if tags.get(k) == w), None)
            if kind is None:
                continue
            q = p.mean(0) if len(p) > 1 else p[0]
            if not self.near(q[None], 250 if kind in ("flag", "cross", "pole") else 130):
                continue
            beyond, height, _, i = (v[0] for v in c.bed.nearest(q[None]))
            away = q - c.xy[i]
            hand = 1 if away @ c.bed.right[i] > 0 else -1
            clear = {"guide": 0.7, "lamp": 0.7, "stop": 0.6, "pass": 1.2}.get(kind, 0.5)
            if beyond < clear:  # a node of the road itself: it stands beside it, on the right
                hand = hand if beyond > -1 else 1
                q = c.xy[i] + c.bed.right[i] * hand * (c.wide[(hand + 1) // 2, i] + clear)
            z = height if c.bed.nearest(q[None])[0][0] < 1.2 else float(self.ground.at(q[None])[0][0])
            turn = math.degrees(math.atan2(*(c.xy[i] - q)))
            if kind == "bench":
                turn = float(tags["direction"]) if tags.get("direction", "").replace(".", "").isdigit() else turn
            if kind in ("pass", "stop", "guide", "flag"):
                turn = math.degrees(math.atan2(*-c.bed.along[i]))  # one reads it while riding up
            note = 0
            if kind == "pass":
                name, ele = tags.get("name"), tags.get("ele")
                if not name:
                    continue
                note = self.text(f"{name}\n{ele} m" if ele else name)
            hue = {"guide": (240, 196, 20), "bench": (150, 108, 66), "pole": (112, 92, 70), "milestone": self.stone, "post": self.stone, "fountain": self.stone}.get(kind, (170, 173, 172))
            self.spot(kind, q[0], q[1], z - 0.05, turn, size[kind], hue, note)

    # -- the file

    def pack(self):
        c = self.c
        e, n = c.origin
        whole = lambda v, w: pack.deltas(np.rint(np.asarray(v, float)).astype(np.int64), w)  # noqa: E731
        lines = sorted(self.lines, key=lambda t: c.bed.tree.query(t[5][0, :2])[1])
        p = np.vstack([t[5] for t in lines]) if lines else np.zeros((0, 3))
        block = b"".join(
            [
                bytes(t[0] for t in lines), bytes(t[1] for t in lines), *(bytes(t[2][k] for t in lines) for k in range(3)),
                whole([t[3] * 1000 for t in lines], 3), whole([t[4] * 1000 for t in lines], 3), whole([len(t[5]) for t in lines], 3),
                whole((p[:, 0] - e) * 100, 3), whole(p[:, 2] * 100, 3), whole((n - p[:, 1]) * 100, 3),
            ]
        )
        spots = sorted(self.spots, key=lambda t: (t[0], c.bed.tree.query([t[1], t[2]])[1]))
        s = np.array([t[1:6] for t in spots]) if spots else np.zeros((0, 5))
        stand = b"".join(
            [
                bytes(t[0] for t in spots), whole((s[:, 0] - e) * 100, 3), whole(s[:, 2] * 100, 3), whole((n - s[:, 1]) * 100, 3),
                bytes(int(t[4] / 360 * 256) & 255 for t in spots), whole(s[:, 4] * 100, 3), *(bytes(t[6][k] for t in spots) for k in range(3)), bytes(t[7] for t in spots),
            ]
        )
        header = {"lines": len(lines), "points": len(p), "spots": len(spots), "texts": self.texts, "kinds": SPOTS}
        return pack.container(header, {"lines": pack.squeeze(block), "spots": pack.squeeze(stand)})


def build(c):
    """All of it. Also keeps how the ground beside the road stands, for the squares of land."""
    t = Things(c)
    with open(c.lines_file, "rb") as f:
        lines = pickle.load(f)
    painted = [(-1 if np.mean(at) < 0 else 1, a, b) for a, b, at, colour in lines if colour == 0]
    paint = [np.column_stack([np.linspace(a, b, len(at)), at])[:: 1 if b - a < 8 else 4] for a, b, at, colour in lines if colour < 2 and len(at) > 1]
    c.bed.walls, c.bed.stay = ground.Walls(()), np.full_like(c.bed.stay, 9.0)  # none of an earlier run
    first = Things(c)  # only for the walls that hold the ground, because pavements end there
    first.edges([], np.zeros((0, 2)))
    t.pavements(ground.Walls(np.vstack(first.holds) if first.holds else ()))
    d, stay = t.edges(painted, np.vstack(paint) if paint else np.zeros((0, 2)))
    for part in (t.deck, t.plots, t.walls, t.bridges, t.railways, t.power, t.landmarks, t.furniture):
        before = len(t.lines), len(t.spots)
        part()
        print(part.__name__, len(t.lines) - before[0], "lines", len(t.spots) - before[1], "spots", flush=True)
    np.savez(c.stay_file, stay=np.vstack([d, stay]), walls=np.vstack(t.holds) if t.holds else np.zeros((0, 7)))
    return t
