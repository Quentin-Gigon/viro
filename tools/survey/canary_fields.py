"""What stands and grows on each square kilometre of Lanzarote, and what the ground there is made of.

Walls come from the base map where the photo of 2024 still shows them, and from the photo where the map has none. Every
plant is a spot in the infrared photo. What kind it is follows from the maps of crops and palms and from where it grows:
a vine in its pit, a palm at a house, a thorny scrub on the stones. Heights of plants are not measured by anybody. They
follow from their width.
"""

import math
import os
import pickle

import cv2
import numpy as np

import canary_land as land
import daylight
from canary_map import Rows

NEAR = 640  # metres from the course: what is farther away is only in the photo
CLOSE = 440  # walls are searched for in the photo up to here
RIM = 8
RUBBLE, PIT, WHITE, PLAIN = range(4)  # walls: loose lava stones, a crescent of them, white plaster, bare concrete blocks
VINE, SCRUB, SPURGE, PALM, FIG, CACTUS, TREE, LOW, ALOE = range(9)
KINDS = ("vine", "scrub", "spurge", "palm", "fig", "cactus", "tree", "low", "aloe")
# Groups of crops on the map of fields.
NONE, VINES, CACTI, ALOES, FIGS, OLIVES, TREES, GREENS, FALLOW = range(9)


def group(crop):
    if crop.startswith(("Viña", "Asociación Viña")):
        return VINES
    if crop in ("Tunera", "Pitaya", "Piña"):
        return CACTI
    if crop == "Aloe":
        return ALOES
    if crop == "Higuera":
        return FIGS
    if crop in ("Olivo", "Almendro"):
        return OLIVES
    if crop in ("Cítricos", "Mango", "Aguacate", "Papaya", "Platanera", "Granado", "Moringa") or crop.startswith(("Templado", "Subtropicales")):
        return TREES
    if crop in ("Barbecho", "Huerta Limpia", "Superficie agrícola no utilizada", "Pastoreo sobre superficie no agrícola"):
        return FALLOW
    return GREENS


class Fields:
    def __init__(self, survey, base, lift, line):
        from scipy.spatial import cKDTree

        self.survey, self.lift, self.line = survey, lift, cKDTree(line)
        self.walls = [(code, Rows(base / f"l-{code}.npz")) for code in (5164, 5160, 5163, 5242) if (base / f"l-{code}.npz").exists()]
        self.crops, self.palms = Rows(base / "crops.npz"), np.load(base / "palms.npy")
        self.what = [w.split("|") for w in self.crops.what]
        self.group = np.array([group(w[0]) for w in self.what], np.uint8)
        # A layer of black ash keeps the ground moist. Fields that nobody has worked for long lose it.
        self.ash = np.array([w[1].startswith("Enarenado") for w in self.what])
        # Figs, almonds and other trees that stand in a field or round it.
        self.garden = np.array([any(k in " ".join(w[2:4]) for k in ("Higuera", "Tunera", "Frutal", "Olivo", "Almendro")) for w in self.what])
        self.palm_tree = cKDTree(self.palms)
        rows = lambda codes: [Rows(base / f"a-{code}.npz") for code in codes if (base / f"a-{code}.npz").exists()]  # noqa: E731
        self.town, self.still, (self.pools,) = rows((5521, 5526, 5515, 5527, 5523)), rows((5436, 5439, 5440)), rows((5463,))

    def map(self, square, cells, value):
        """The map of fields with one number for each of them. square: left, bottom, side."""
        left, bottom, side = square
        out = np.zeros((cells, cells), np.uint8)
        r = self.crops
        scale = cells / side
        for k in r.within((left, bottom, left + side, bottom + side)):
            if r.of[k, 1] == 0:
                spots = np.rint(((r.part(k)[:, :2] - (left, bottom + side)) * (1, -1) * scale - 0.5) * 16).astype(np.int32)
                cv2.fillPoly(out, [spots], int(value[r.of[k, 0]]), cv2.LINE_8, 4)
        return out

    def square(self, e, n):
        """What stands on a square kilometre, looked for once and then kept. walls: [(points, kind, height, thickness,
        colour)], pits: x, y, radius, plants: x, y, radius, strength, height, kind."""
        path = self.survey.cache / "canary-fields" / f"{e}-{n}.pickle"
        if not path.exists():
            path.parent.mkdir(exist_ok=True)
            temp = path.with_suffix(f".{os.getpid()}.tmp")
            temp.write_bytes(pickle.dumps(self.look(e, n)))
            temp.replace(path)
        return pickle.loads(path.read_bytes())

    def look(self, e, n):
        import canary_ground

        left, bottom, side = e * 1000, n * 1000, 1000
        s = self.survey
        x, y = np.meshgrid(left + np.arange(0, 1001, 50), bottom + np.arange(0, 1001, 50))
        if self.line.query(np.column_stack([x.ravel(), y.ravel()]))[0].min() > NEAR + 30:
            return {"walls": [], "pits": np.zeros((0, 3)), "plants": np.zeros((0, 6))}
        day, more, green = land.views(s, left, bottom, side, RIM)
        size = day.shape[0]
        whole = (left - RIM, bottom - RIM, side + 2 * RIM)
        corner = np.array([left - RIM, bottom + side + RIM])
        at = (np.arange(size // 40 + 1) * 40 + 20) * land.CELL
        x, y = np.meshgrid(corner[0] + at, corner[1] - at)
        away = self.line.query(np.column_stack([x.ravel(), y.ravel()]))[0].reshape(x.shape).astype(np.float32)
        near = lambda metres: cv2.resize((away < metres).astype(np.uint8), None, fx=40, fy=40, interpolation=cv2.INTER_NEAREST)[:size, :size] > 0  # noqa: E731
        light = daylight.linear(s.developed(day, whole))
        value = light @ daylight.WEIGHT
        ground = s.bare(left - RIM, bottom - RIM, left + side + RIM, bottom + side + RIM)
        fields = self.map(whole, size, self.group)
        w = cv2.GaussianBlur(land.contrast(day), (0, 0), 0.8)
        close = near(CLOSE)

        walls = []
        for code, rows in self.walls:
            for k in rows.within((left - 2, bottom - 2, left + side + 2, bottom + side + 2)):
                p = rows.part(k)
                if self.line.query(p[:, :2])[0].min() > NEAR:
                    continue
                walls += self.known(p, code, w, light, ground, corner)
        # The crescents of stones round the vines, and straight walls that the map does not have.
        vines = cv2.dilate((fields == VINES).astype(np.uint8), np.ones((15, 15), np.uint8)) > 0
        arcs = land.crescents(w, vines & close)
        dark = cv2.blur(value, (41, 41)) < 0.085
        dark &= (fields > 0) & close
        lines = land.straight(w, dark, 0.3)
        # The same colour as the ash beside it means a furrow. Stones are grey and lighter.
        for a, b, c, d, _ in lines:
            p = np.array([[corner[0] + b, corner[1] - a], [corner[0] + d, corner[1] - c]])
            tone = self.tone(light, p, corner)
            if tone[0] < 1.45 * tone[2] and np.linalg.norm(p[1] - p[0]) > 4:
                walls.append((p, RUBBLE, 0.65, 0.5, tone))
        crescents = []
        for a, b, r, way, before, after, score in arcs:
            t = np.linspace(way - before, way + after, max(4, math.ceil(r * (before + after) / 0.55)))
            p = np.column_stack([corner[0] + b + np.cos(t) * r, corner[1] - a - np.sin(t) * r])
            tone = self.tone(light, p, corner)
            crescents.append((p, PIT, float(np.clip(0.34 * r, 0.45, 0.85)), 0.42, tone))
        pits = np.column_stack([corner[0] + arcs[:, 1], corner[1] - arcs[:, 0], arcs[:, 2]]) if len(arcs) else np.zeros((0, 3))
        plants = land.plants(np.where(near(NEAR), more, 0), green)
        plants = np.column_stack([corner[0] + plants[:, 1], corner[1] - plants[:, 0], plants[:, 2:4]])
        # What lies on the rim belongs to the next square.
        inside = lambda p: (p[:, 0] >= left) & (p[:, 0] < left + side) & (p[:, 1] >= bottom) & (p[:, 1] < bottom + side)  # noqa: E731
        walls = [w for w in walls + crescents if inside(np.array([(w[0][0] + w[0][-1]) / 2]))[0]]
        return {"walls": walls, "pits": pits[inside(pits)], "plants": canary_ground.named(s, e, n, plants[inside(plants)], self)}

    @staticmethod
    def tone(light, p, corner):
        """Middle colour of the brightest pixels along a line."""
        q = np.vstack([np.linspace(a, b, max(2, int(np.linalg.norm(b - a) / 0.4) + 1)) for a, b in zip(p[:-1], p[1:])])
        i, j = (np.clip(np.rint(v).astype(int), 1, light.shape[0] - 2) for v in ((corner[1] - q[:, 1]) / land.CELL - 0.5, (q[:, 0] - corner[0]) / land.CELL - 0.5))
        around = np.stack([light[i + a, j + b] for a in (-1, 0, 1) for b in (-1, 0, 1)])
        best = around.sum(-1).argmax(0)
        return np.median(around[best, np.arange(len(i))], 0)

    def known(self, p, code, w, light, ground, corner):
        """The parts of a wall on the map that the photo still shows, moved to where it shows them."""
        from scipy.ndimage import map_coordinates

        top = p[:, 2] - self.lift.at(p)
        d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1))]
        if d[-1] < 1.2:
            return []
        out = []
        cuts = np.linspace(0, d[-1], max(1, round(d[-1] / 24)) + 1)
        for a, b in zip(cuts[:-1], cuts[1:]):
            m = np.r_[a, d[(d > a + 0.05) & (d < b - 0.05)], b]
            q = np.column_stack([np.interp(m, d, p[:, k]) for k in (0, 1)])
            rows = np.column_stack([corner[1] - q[:, 1], q[:, 0] - corner[0]])
            if (rows < 0).all(1).any() or (rows > w.shape[0] * land.CELL).any():
                rows = np.clip(rows, 0.5, w.shape[0] * land.CELL - 0.5)
            score, off, side = land.hide(w, rows)
            foot = map_coordinates(ground, [rows[:, 0] / 0.5 - 0.5, rows[:, 1] / 0.5 - 0.5], order=1, mode="nearest")
            tall = float(np.median(np.interp(m, d, top) - foot))
            tone = self.tone(light, q, corner)
            pale = float(tone @ daylight.WEIGHT) > 0.36
            if score < (0.05 if pale else 0.1):
                continue
            q = q + np.array([side[1], -side[0]]) * off  # rows grow to the south
            if code == 5242:
                out.append((q, PIT if len(p) > 3 else RUBBLE, 0.6, 0.42, tone))
            elif pale:
                out.append((q, WHITE, float(np.clip(tall, 0.7, 2.6)), 0.25, tone))
            else:
                out.append((q, RUBBLE, float(np.clip(tall, 0.55, 1.5)), 0.5, tone))
        # A wall goes on where a tree hides it for a few metres.
        return out
