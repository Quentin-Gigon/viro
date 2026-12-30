"""Plants of the Canary Islands, for studio/survey/island.bin.

    python tools/survey/desert.py FOLDER          FOLDER holds the scanned plants that SCANS names, as glTF with 2k
                                                  pictures, from Poly Haven (CC0).

The thorny and the grey-green shrubs of the Karoo and the Namib look like those of Lanzarote, so they stand in for them.
Palms, prickly pears, agaves and vines are grown here. Trees of gardens come from plants.bin, which has to exist.

Far away the app shows photographs from all sides, as with every other tree. Near by it draws the plant itself, in two
sizes. Sun and sky are worked out here for every point of it.
"""

import json
import math
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boughs  # noqa: E402
import daylight  # noqa: E402
import pack  # noqa: E402
import plants  # noqa: E402
import raster  # noqa: E402

DEST = plants.DEST.with_name("island.bin")
SIZE = 1024
SCANS = ("wild_rooibos_bush", "othonna_cerarioides", "didelta_spinosa", "leipoldtia_schultzei", "searsia_lucida")
DRAWN = ("palm", "succulent", "vine")
TREES = ("broad2", "broad4", "broad5", "bush0", "bush1", "bush2")  # taken over from plants.bin


@dataclass
class Shape:
    """Triangles with a picture. leaf: how thin a face is, 1 lets the sun through. sway: how far a point moves in the wind."""

    points: np.ndarray
    uv: np.ndarray
    normals: np.ndarray
    faces: np.ndarray
    skin: np.ndarray  # per face
    leaf: np.ndarray  # per face

    def moved(self, turn, scale, place):
        return replace(self, points=self.points * scale @ np.asarray(turn).T + place, normals=self.normals @ np.asarray(turn).T)

    def thing(self):
        return self.points, self.uv, self.normals, self.faces, self.skin


def joined(shapes):
    at, out = 0, []
    for s in shapes:
        out.append((s.points, s.uv, s.normals, s.faces + at, s.skin, s.leaf))
        at += len(s.points)
    return Shape(*(np.concatenate(v) for v in zip(*out)))


# ---------------------------------------------------------------------------------------------------------------------
# Scanned plants


def scanned(folder, name, skin):
    """The plants of a scan, tallest first, each standing at the origin."""
    folder = Path(folder) / name
    g = json.loads(next(folder.glob("*.gltf")).read_text())
    scale = next((n["scale"][0] for n in g["nodes"] if "scale" in n), 1.0)
    parts = {}
    for p in boughs.model(folder):
        thin = "leaves" in p["material"] or "twigs" in p["material"]
        faces = p["faces"]
        parts.setdefault(p["mesh"], []).append(Shape(p["points"] * scale, p["uv"], p["normals"], faces, np.full(len(faces), skin), np.full(len(faces), 1.0 if thin else 0.0)))
    out = [joined(v) for v in parts.values()]
    for k, s in enumerate(out):
        if not s.leaf.any():  # one material for all of it: what is small and no stem is a leaf, even a curled one
            piece = pieces(s)
            middle = boughs.middles(s.points, piece)
            off = s.points - middle[piece]
            spread = np.stack([np.bincount(piece, off[:, i] * off[:, j]) for i in range(3) for j in range(3)], -1).reshape(-1, 3, 3) / np.bincount(piece)[:, None, None]
            wide = np.sqrt(np.maximum(0, np.linalg.eigvalsh(spread)))  # the smallest first
            s = replace(s, leaf=((wide[:, 1] > 0.25 * wide[:, 2]) & (wide[:, 2] < 0.12))[piece[s.faces[:, 0]]] * 1.0)
        y = s.points[:, 1]
        foot = s.points[y < y.min() + 0.06 * np.ptp(y)].mean(0) * (1, 0, 1)
        out[k] = replace(s, points=s.points - foot)
    return sorted(out, key=lambda s: -np.ptp(s.points[:, 1]))


def pieces(shape):
    return boughs.islands({"points": shape.points, "faces": shape.faces})


def carded(shape, most=6, flat=0.45, error=0.07):
    """Leaves that are modelled with their rim become a few triangles each. The picture cuts out the rim."""
    piece = pieces(shape)
    order = np.argsort(piece, kind="stable")
    cuts = np.r_[0, np.cumsum(np.bincount(piece))]
    count = np.bincount(piece[shape.faces[:, 0]], minlength=len(cuts) - 1)
    keep, made = np.ones(len(shape.faces), bool), []
    for k in np.flatnonzero(count > most):
        own = order[cuts[k] : cuts[k + 1]]
        p, uv = shape.points[own], shape.uv[own]
        middle = p.mean(0)
        _, wide, axes = np.linalg.svd(p - middle, full_matrices=False)
        if wide[2] > flat * wide[1]:
            continue
        q = (p - middle) @ axes.T
        fit, *_ = np.linalg.lstsq(np.column_stack([q[:, :2], np.ones(len(q))]), uv, rcond=None)
        if np.quantile(np.abs(np.column_stack([q[:, :2], np.ones(len(q))]) @ fit - uv), 0.95) > error:
            continue  # it is rolled up, or its picture is made of several bits
        low, high = q.min(0), q.max(0)
        bend, *_ = np.linalg.lstsq(np.column_stack([q[:, 0] ** 2, q[:, 1] ** 2, np.ones(len(q))]), q[:, 2], rcond=None)
        x, y = np.meshgrid(np.linspace(low[0], high[0], 3), [low[1], 0.0, high[1]] if wide[1] > 0.4 * wide[0] else [low[1], high[1]], indexing="ij")
        x, y = x.ravel(), y.ravel()
        z = bend[0] * x**2 + bend[1] * y**2 + bend[2]
        cols = len(x) // 3
        i = np.array([(r * cols + c, r * cols + c + 1, (r + 1) * cols + c) + (r * cols + c + 1, (r + 1) * cols + c + 1, (r + 1) * cols + c) for r in range(2) for c in range(cols - 1)]).reshape(-1, 3)
        n = np.column_stack([-2 * bend[0] * x, -2 * bend[1] * y, np.ones(len(x))])
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        made.append(Shape(np.column_stack([x, y, z]) @ axes + middle, np.column_stack([x, y, np.ones(len(x))]) @ fit, n @ axes, i, np.full(len(i), shape.skin[0]), np.ones(len(i))))
        keep[piece[shape.faces[:, 0]] == k] = False
    return joined([picked(shape, keep), *made])


def plain(shape):
    """Every leaf as two triangles from its stem to its tip. From further away that is all one sees of it."""
    piece = pieces(shape)
    order = np.argsort(piece, kind="stable")
    cuts = np.r_[0, np.cumsum(np.bincount(piece))]
    own = piece[shape.faces[:, 0]]
    count = np.bincount(own, minlength=len(cuts) - 1)
    leafy = np.bincount(own, shape.leaf, minlength=len(cuts) - 1) > 0
    skins = np.zeros(len(count), int)
    skins[own] = shape.skin
    some = np.flatnonzero(leafy & (count > 2))
    points, uvs, normals = np.empty((len(some), 4, 3)), np.empty((len(some), 4, 2)), np.empty((len(some), 4, 3))
    for i, k in enumerate(some):
        at = order[cuts[k] : cuts[k + 1]]
        p, uv = shape.points[at], shape.uv[at]
        middle = p.mean(0)
        axes = np.linalg.eigh((p - middle).T @ (p - middle))[1][:, ::-1].T  # the longest way first
        q = (p - middle) @ axes.T
        low, high = q[:, :2].min(0), q[:, :2].max(0)
        long = max(1e-9, high[0] - low[0])
        ends = [q[q[:, 0] <= low[0] + 0.12 * long].mean(0), q[q[:, 0] >= high[0] - 0.12 * long].mean(0)]
        belly = q[np.abs(q[:, 0] - (low[0] + high[0]) / 2) <= 0.2 * long]
        bend = belly[:, 2].mean() if len(belly) else 0.0
        corners = np.array([[low[0], ends[0][1], ends[0][2]], [(low[0] + high[0]) / 2, low[1], bend], [high[0], ends[1][1], ends[1][2]], [(low[0] + high[0]) / 2, high[1], bend]])
        fit = np.linalg.lstsq(np.column_stack([q[:, :2], np.ones(len(q))]), uv, rcond=None)[0]
        points[i] = corners @ axes + middle
        uvs[i] = np.clip(np.column_stack([corners[:, :2], np.ones(4)]) @ fit, uv.min(0), uv.max(0))
        way = np.cross(points[i, 2] - points[i, 0], points[i, 3] - points[i, 1])
        mean = shape.normals[at].mean(0)
        normals[i] = way / max(1e-9, np.linalg.norm(way)) * (1 if way @ mean >= 0 else -1)
    index = (np.arange(len(some))[:, None, None] * 4 + np.array([[0, 1, 2], [0, 2, 3]])).reshape(-1, 3)
    cards = Shape(points.reshape(-1, 3), uvs.reshape(-1, 2), normals.reshape(-1, 3), index, np.repeat(skins[some], 2), np.ones(len(index)))
    gone = np.zeros(len(count), bool)
    gone[some] = True
    return joined([picked(shape, ~gone[own]), cards])


def picked(shape, keep):
    faces = shape.faces[keep]
    used, new = np.unique(faces, return_inverse=True)
    return Shape(shape.points[used], shape.uv[used], shape.normals[used], new.reshape(-1, 3), shape.skin[keep], shape.leaf[keep])


def simpler(shape, count, error=0.006):
    """The stems of a plant with about so many faces: each simpler, and only the largest. The points that stay keep
    their place in the picture. error: as a share of the plant's size. With more, round stems turn into broad straps."""
    import meshoptimizer

    if len(shape.faces) <= count:
        return shape
    index = shape.faces.astype(np.uint32).ravel()
    out = np.empty_like(index)
    n = meshoptimizer.simplify(out, index, shape.points.astype(np.float32), target_index_count=3 * count, target_error=error)
    faces = out[:n].reshape(-1, 3).astype(np.int64)
    whole = picked(replace(shape, faces=faces, skin=np.full(len(faces), shape.skin[0]), leaf=np.full(len(faces), shape.leaf[0])), np.ones(len(faces), bool))
    if len(whole.faces) > 1.1 * count:
        piece = pieces(whole)
        middle = boughs.middles(whole.points, piece)
        size = np.sqrt(np.bincount(piece, ((whole.points - middle[piece]) ** 2).sum(1)) / np.bincount(piece))
        own = piece[whole.faces[:, 0]]
        order = np.argsort(-size)
        stay = np.zeros(len(size), bool)
        stay[order[: max(1, np.searchsorted(np.cumsum(np.bincount(own, minlength=len(size))[order]), count))]] = True
        whole = picked(whole, stay[own])
    return whole


def reduced(shape, count, rng, woody=0.3, widest=1.5, large=1):
    """A plant with fewer faces: fewer but larger leaves, and simpler stems. large: how much more often a large leaf stays."""
    leaf = shape.leaf > 0
    green, wood = picked(shape, leaf), picked(shape, ~leaf) if (~leaf).any() else None
    if wood is not None:
        budget = int(min(len(wood.faces), max(woody * count, count - len(green.faces))))
        wood = simpler(wood, budget)
        count = max(count - len(wood.faces), int(0.4 * count))
    if len(green.faces) > count:
        piece = pieces(green)
        own = piece[green.faces[:, 0]]
        per = np.bincount(own)
        # Large pieces are likelier to stay, and those that show much for few faces.
        middle = boughs.middles(green.points, piece)
        size = np.sqrt(np.bincount(piece, ((green.points - middle[piece]) ** 2).sum(1)) / np.bincount(piece))
        worth = (size / size.mean()) ** large * (np.median(per) / per).clip(0.02, 2) ** 1.5
        luck = rng.random(len(per)) ** (1 / worth)
        order = np.argsort(-luck)
        stay = np.zeros(len(per), bool)
        stay[order[: np.searchsorted(np.cumsum(per[order]), count)]] = True
        share = (size**2)[stay].sum() / (size**2).sum()
        grow = min(widest, share**-0.5)
        near = cKDTree(wood.points).query(green.points)[0] if wood is not None else green.points[:, 1]
        root = np.full(len(per), -1)
        order = np.lexsort((near, piece))
        root[piece[order][::-1]] = order[::-1]  # the point of each leaf that sits closest to a stem
        at = green.points[root[piece]]
        green = picked(replace(green, points=at + (green.points - at) * grow), stay[own])
    return joined([green, wood]) if wood is not None else green


def grouped(rng, sources, count, reach, lean, scale):
    """A shrub made of several scanned ones that lean away from its middle. scale: (in the middle, at the rim)"""
    out = []
    for k in range(count):
        t = math.sqrt((k + 0.35) / count)
        turn = k * 2.399963 + rng.normal(0, 0.3)
        place = np.array([math.cos(turn), 0, math.sin(turn)]) * reach * t
        size = (scale[0] + (scale[1] - scale[0]) * t) * rng.uniform(0.88, 1.12)
        way = plants.spin(math.degrees(turn), 90 - lean * t * rng.uniform(0.75, 1.2))
        own = way @ np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1.0]]) @ plants.spin(rng.uniform(0, 360), 0)  # +y of the plant points along the way
        out.append(sources[k % len(sources)].moved(own, size, place + [0, -0.02 - 0.03 * t, 0]))
    return joined(out)


# ---------------------------------------------------------------------------------------------------------------------
# Plants that are grown here


def grid(rows, points, uv, skin, leaf, flip=False):
    """A sheet of points: `rows` along its length. points: [row, column, xyz]"""
    points, uv = np.asarray(points, float), np.asarray(uv, float)
    r, c = points.shape[:2]
    along, across = np.gradient(points, axis=0) if r > 1 else None, np.gradient(points, axis=1)
    n = np.cross(across, along)
    n /= np.maximum(1e-9, np.linalg.norm(n, axis=-1, keepdims=True))
    i, j = np.meshgrid(np.arange(r - 1), np.arange(c - 1), indexing="ij")
    k = (i * c + j).ravel()
    faces = np.concatenate([np.column_stack([k, k + c, k + 1]), np.column_stack([k + 1, k + c, k + c + 1])])
    if flip:
        faces, n = faces[:, ::-1], -n
    return Shape(points.reshape(-1, 3), uv.reshape(-1, 2), n.reshape(-1, 3), faces, np.full(len(faces), skin), np.full(len(faces), float(leaf)))


def stem(points, radii, skin, rect, sides, tile=None):
    """A round stem. rect: its picture (left, top, right, bottom), once round it and `tile` metres long."""
    points, radii = np.asarray(points, float), np.asarray(radii, float)
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    along = np.gradient(points, axis=0)
    along /= np.maximum(1e-9, np.linalg.norm(along, axis=1, keepdims=True))
    side = np.cross(along, [0.31, 0.2, 0.93])
    side /= np.linalg.norm(side, axis=1, keepdims=True)
    other = np.cross(along, side)
    a = np.linspace(0, 2 * np.pi, sides + 1)
    normal = side[:, None] * np.cos(a)[None, :, None] + other[:, None] * np.sin(a)[None, :, None]
    p = points[:, None] + normal * radii[:, None, None]
    left, top, right, bottom = rect
    out = []
    # A picture cannot repeat inside a sheet, so each length of it is a piece of its own.
    for k in range(len(points) - 1):
        lengths = np.array([0.0, 1.0]) if tile is None else np.array([0.0, min(1.0, (d[k + 1] - d[k]) / tile)])
        u, v = np.broadcast_arrays(left + (right - left) * a[None] / (2 * np.pi), (bottom + (top - bottom) * lengths)[:, None])
        s = grid(2, p[k : k + 2], np.stack([u, v], -1), skin, 0)
        out.append(replace(s, normals=normal[k : k + 2].reshape(-1, 3)))

    return joined(out)


FROND = [(0, 0.000, 1, 0.215), (0, 0.225, 1, 0.440), (0, 0.450, 1, 0.665)]  # half a frond each, its stem at the lower edge
TRUNK = (0.0, 0.69, 0.62, 1.0)
CUT = (0.66, 0.70, 0.98, 0.98)


def frond(rng, foot, turn, pitch, long, droop, fold, kind, fine):
    """A feather of a palm: two halves that stand in a V along a stem which bends under its weight."""
    n = 9 if fine else 5
    t = np.linspace(0, 1, n)
    a = math.radians(turn)
    slope = np.radians(pitch - droop * t**1.35)
    step = long / (n - 1)
    out, up = np.r_[0, np.cumsum(np.cos((slope[1:] + slope[:-1]) / 2))] * step, np.r_[0, np.cumsum(np.sin((slope[1:] + slope[:-1]) / 2))] * step
    drift = rng.normal(0, 0.05) * long * t**2
    flat, side = np.array([math.cos(a), 0, math.sin(a)]), np.array([-math.sin(a), 0, math.cos(a)])
    spine = foot + out[:, None] * flat + up[:, None] * [0, 1, 0] + drift[:, None] * side
    normal = -np.sin(slope)[:, None] * flat + np.cos(slope)[:, None] * [0, 1, 0]
    roll = math.radians(rng.normal(0, 14))
    left, top, right, bottom = FROND[kind]
    parts = []
    reach = 0.19 * long
    ribs = np.array([0.0, 0.5, 1.0]) if fine else np.array([0.0, 1.0])
    for way in (1, -1):
        across = math.cos(roll) * side * way + math.sin(roll) * normal * way
        rise = math.cos(roll) * normal - math.sin(roll) * side
        # The leaflets rise from the stem and hang over towards their tips.
        high = np.sin(math.radians(fold)) * ribs - (0.34 if fold > 0 else 0.1) * ribs**2
        wide = np.cos(math.radians(fold)) * ribs
        p = spine[:, None] + reach * (across[:, None] * wide[None, :, None] + rise[:, None] * high[None, :, None])
        u, v = np.broadcast_arrays((left + (right - left) * t)[:, None], (bottom + (top - bottom) * ribs)[None])
        parts.append(grid(n, p, np.stack([u, v], -1), 5, 1, flip=way < 0))
    return joined(parts)


def palm(seed, trunk, reach, fronds, fine=True, radius=0.36):
    """The date palm of the islands: a thick trunk, a lump of cut stalks below the crown, and very many feathers."""
    rng = np.random.default_rng(seed)
    lean = rng.normal(0, 0.03, 2) * trunk
    sides, parts = 14 if fine else 8, []
    y = np.linspace(-0.3, trunk, max(2, round(trunk / 0.55) + 1 if fine else 3))
    line = np.column_stack([lean[0] * (y / trunk) ** 2, y, lean[1] * (y / trunk) ** 2])
    thick = radius * (1 + 0.28 * np.exp(-np.maximum(0, y) / 0.35))
    parts.append(stem(line, thick, 5, TRUNK, sides, 0.62))
    head = line[-1]
    lump = np.linspace(0, 1, 5)
    parts.append(stem(head + np.outer(lump * 0.95 - 0.05, [0, 1, 0]), radius * np.array([1.0, 1.42, 1.6, 1.35, 0.6]), 5, CUT, sides))
    top = head + [0, 0.62, 0]
    for k in range(fronds):
        t = (k + 0.5) / fronds  # youngest first
        turn = math.degrees(k * 2.399963) + rng.normal(0, 7)
        pitch = 84 - 108 * t**0.92 + rng.normal(0, 5)
        long = reach * 1.28 * (0.62 + 0.5 * min(1, 2.2 * t)) * rng.uniform(0.9, 1.08) * (0.9 if t > 0.9 else 1)
        kind = 2 if t > 0.95 else 1 if t > 0.80 or rng.random() < 0.12 else 0
        foot = top + np.array([math.cos(math.radians(turn)), 0, math.sin(math.radians(turn))]) * radius * (0.35 + 0.75 * t) + [0, 0.16 - 0.55 * t, 0]
        parts.append(frond(rng, foot, turn, pitch, long, 46 + 34 * t + rng.normal(0, 8), 32 - 30 * t, kind, fine))
    return joined(parts)


PAD = [(0.0, 0.0, 0.34, 0.5), (0.34, 0.0, 0.68, 0.5)]
FRUIT = (0.70, 0.02, 0.80, 0.16)
AGAVE = (0.0, 0.54, 1.0, 0.70)
ALOE = (0.0, 0.74, 1.0, 0.86)
CORK = (0.70, 0.20, 0.98, 0.50)


def pad(foot, way, face, long, wide, thick, picture, fine):
    """A joint of a prickly pear: a flat body with a round rim. way: from its foot to its tip, face: at right angles."""
    side = np.cross(way, face)
    m = 14 if fine else 8
    a = np.linspace(0, 2 * np.pi, m, endpoint=False) + np.pi / m
    egg = lambda a: (0.5 * wide * np.sin(a) * (1 - 0.16 * np.cos(a)), 0.5 * long * (1 - np.cos(a)))  # noqa: E731
    x, y = egg(a)
    left, top, right, bottom = PAD[picture]
    spot = lambda x, y: ((left + right) / 2 + (right - left) * 0.94 * x / wide, bottom - (bottom - top) * (0.03 + 0.94 * y / long))  # noqa: E731
    points, uv, normals, faces = [], [], [], []
    for s in (1, -1):
        at = len(points)
        rings = ((1.0, 0.0), (0.72, 0.36), (0.0, 0.5)) if fine else ((1.0, 0.0), (0.0, 0.46))
        for f, h in rings:
            for k in range(m if f else 1):
                px, py = (x[k] * f, 0.5 * long + (y[k] - 0.5 * long) * f) if f else (0.0, 0.5 * long)
                points.append(foot + side * px + way * py + face * s * thick * h)
                uv.append(spot(px, py))
                rim = side * px / (0.5 * wide) + way * (py - 0.5 * long) / (0.5 * long)
                n = face * s * (1.15 - f * 0.75) + rim * (0.85 if f == 1 else 0.3)
                normals.append(n / np.linalg.norm(n))
        for r in range(len(rings) - 1):
            for k in range(m):
                p, q = at + r * m + k, at + r * m + (k + 1) % m
                if rings[r + 1][0]:
                    faces += [(p, q, p + m), (q, at + (r + 1) * m + (k + 1) % m, p + m)]
                else:
                    faces.append((p, q, at + (r + 1) * m))
    faces = np.array(faces)
    points, normals = np.array(points), np.array(normals)
    way_round = np.einsum("ij,ij->i", np.cross(points[faces[:, 1]] - points[faces[:, 0]], points[faces[:, 2]] - points[faces[:, 0]]), normals[faces].sum(1)) < 0
    faces[way_round] = faces[way_round][:, ::-1]
    return Shape(points, np.array(uv), normals, faces, np.full(len(faces), 6), np.zeros(len(faces)))


def pear(seed, stems, levels, long, fine=True):
    """A prickly pear: joints that grow on the rims of older joints."""
    rng = np.random.default_rng(seed)
    parts, open_ = [], []
    for k in range(stems):
        turn = k * 2.399963 + rng.normal(0, 0.4)
        out = np.array([math.cos(turn), 0, math.sin(turn)])
        way = out * rng.uniform(0.2, 0.75) + [0, 1, 0]
        open_.append((out * rng.uniform(0.02, 0.1) * stems**0.5 - [0, 0.06, 0], way / np.linalg.norm(way), 0))
    while open_:
        foot, way, level = open_.pop(0)
        face = np.cross(way, [math.cos(a := rng.uniform(0, 2 * np.pi)), 0.15, math.sin(a)])
        face /= np.linalg.norm(face)
        size = long * rng.uniform(0.8, 1.15) * (0.94**level)
        wide = size * rng.uniform(0.54, 0.68)
        parts.append(pad(foot, way, face, size, wide, size * (0.13 if level else 0.2), int(rng.random() < 0.4), fine))
        side = np.cross(way, face)
        if level < levels:
            count = rng.choice([1, 2, 3], p=[0.32, 0.5, 0.18]) if level else rng.choice([2, 3])
            spots = rng.permutation(np.linspace(-0.8, 0.8, 5))[:count]
            for s in spots:
                a = s * 1.25
                at = foot + side * 0.5 * wide * math.sin(a) * 0.96 + way * 0.5 * size * (1 + math.cos(a)) * 0.985
                turn = way * math.cos(a * 0.8) + side * math.sin(a * 0.8) + face * rng.normal(0, 0.28) + [0, 0.16, 0]
                open_.append((at, turn / np.linalg.norm(turn), level + 1))
        elif rng.random() < 0.55 and fine:
            for s in rng.permutation(np.linspace(-0.7, 0.7, 6))[: rng.integers(1, 5)]:  # fruit on the rims of the youngest
                at = foot + side * 0.5 * wide * math.sin(s) + way * 0.5 * size * (1 + math.cos(s)) * 0.99
                turn = way * math.cos(s) + side * math.sin(s)
                parts.append(stem(at + np.outer(np.linspace(0, 1, 4), turn) * 0.065, np.array([0.012, 0.021, 0.020, 0.010]), 6, FRUIT, 5))
    return joined(parts)


def rosette(seed, leaves, long, wide, spread, rect, fine=True, curl=0.25, thick=0.22):
    """An agave or an aloe: thick leaves that come to a point, the youngest upright in the middle."""
    rng = np.random.default_rng(seed)
    n, parts = 7 if fine else 4, []
    left, top, right, bottom = rect
    t = np.linspace(0, 1, n)
    body = np.minimum(1, 0.62 + 1.6 * t) * np.maximum(0.02, 1 - t**2.6) ** 0.8
    for k in range(leaves):
        f = (k + 0.5) / leaves  # youngest first
        turn = k * 2.399963 + rng.normal(0, 0.08)
        pitch = math.radians(86 - spread * f**0.8 + rng.normal(0, 4))
        own = long * (0.62 + 0.42 * min(1, 2.5 * f)) * rng.uniform(0.9, 1.08)
        bend = curl * rng.uniform(0.3, 1.5) * (0.3 + f)
        slope = pitch - bend * t**1.6
        out = np.r_[0, np.cumsum(np.cos((slope[1:] + slope[:-1]) / 2))] * own / (n - 1)
        up = np.r_[0, np.cumsum(np.sin((slope[1:] + slope[:-1]) / 2))] * own / (n - 1)
        flat, side = np.array([math.cos(turn), 0, math.sin(turn)]), np.array([-math.sin(turn), 0, math.cos(turn)])
        foot = flat * wide * (0.25 + 0.9 * f) + [0, 0.05 + 0.5 * wide * (1 - f), 0]
        spine = foot + out[:, None] * flat + up[:, None] * [0, 1, 0]
        normal = -np.sin(slope)[:, None] * flat + np.cos(slope)[:, None] * [0, 1, 0]
        half = 0.5 * wide * body
        # Seen from its end a leaf is a shallow gutter above and round below.
        above = np.stack([spine - side * half[:, None] + normal * (half * 0.42)[:, None], spine, spine + side * half[:, None] + normal * (half * 0.42)[:, None]], 1)
        below = np.stack([above[:, 0], spine - normal * (thick * wide * body)[:, None], above[:, 2]], 1)
        u, v = np.broadcast_arrays((left + (right - left) * t)[:, None], (top + (bottom - top) * np.array([0.02, 0.5, 0.98]))[None])
        parts += [grid(n, above, np.stack([u, v], -1), 6, 0, flip=True), grid(n, below, np.stack([u, v], -1), 6, 0)]
    return joined(parts)


LEAF = [(0.0, 0.0, 0.5, 0.5), (0.5, 0.0, 1.0, 0.5), (0.0, 0.5, 0.5, 1.0)]
CANE = (0.52, 0.52, 0.98, 0.98)


def blade(at, way, up, size, rect, fold, fine):
    """A vine leaf: from its stalk along `way`, folded a little along the middle."""
    side = np.cross(way, up)
    side /= np.linalg.norm(side)
    up = np.cross(side, way)
    left, top, right, bottom = rect
    v = np.array([0.0, 1.0])
    ribs = np.array([-0.5, 0.0, 0.5]) if fine else np.array([-0.5, 0.5])
    p = at + size * (v[:, None, None] * way + ribs[None, :, None] * side + (np.abs(ribs) * fold)[None, :, None] * up - (v**2)[:, None, None] * 0.16 * up)
    uu, vv = np.broadcast_arrays((left + (right - left) * (ribs + 0.5))[None], (bottom + (top - bottom) * v)[:, None])
    return grid(2, p, np.stack([uu, vv], -1), 7, 1)


def vine(seed, canes, reach, tall, fine=True):
    """A vine without a frame, as they grow in the pits of ash: a gnarled foot and canes that sprawl over the ground."""
    rng = np.random.default_rng(seed)
    parts, arms = [], []
    for k in range(4):
        a = k * np.pi / 2 + rng.uniform(-0.5, 0.5)
        t = np.linspace(0, 1, 5)
        long = reach * rng.uniform(0.22, 0.34)
        line = np.column_stack([np.cos(a) * long * t, -0.08 + tall * 0.55 * t**0.7 + rng.normal(0, 0.012, 5), np.sin(a) * long * t])
        parts.append(stem(line, np.linspace(0.045, 0.021, 5) * rng.uniform(0.9, 1.2), 7, CANE, 7 if fine else 4, 0.5))
        arms.append((a, line[-1]))
    step = 0.055 if fine else 0.13
    for k in range(canes):
        a0, foot = arms[k % 4]
        a, long = a0 + rng.uniform(-0.9, 0.9), reach * rng.uniform(0.75, 1.15)
        n = 9
        t = np.linspace(0, 1, n)
        bow = tall * rng.uniform(0.3, 1.15)
        heading = a + np.cumsum(rng.normal(0, 0.13, n))
        seg = long / (n - 1)
        x, z = foot[0] + np.r_[0, np.cumsum(np.cos(heading[1:]))] * seg, foot[2] + np.r_[0, np.cumsum(np.sin(heading[1:]))] * seg
        y = foot[1] + (bow - foot[1]) * np.sin(np.pi * np.clip(t * 1.25, 0, 1)) - (foot[1] - 0.08) * t**2 * (0.4 + 0.8 * rng.random())
        line = np.column_stack([x, np.maximum(0.05, y), z])
        parts.append(stem(line, np.linspace(0.010, 0.004, n), 7, CANE, 4 if fine else 3, 0.5))
        runs = [(line, 0.06, 1.0)]
        for _ in range(3):  # side shoots
            s = rng.integers(2, n - 1)
            b = heading[s] + rng.choice([-1, 1]) * rng.uniform(0.5, 1.2)
            d = rng.uniform(0.18, 0.42) * reach
            u = np.linspace(0, 1, 4)
            runs.append((line[s] + np.column_stack([np.cos(b) * d * u, 0.16 * u - 0.10 * u**2, np.sin(b) * d * u]), 0.05, 0.85))
        for path, start, size in runs:
            d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
            way = 1
            for s in np.arange(start, d[-1], step):
                p = np.array([np.interp(s, d, path[:, c]) for c in range(3)])
                q = np.array([np.interp(min(d[-1], s + 0.02), d, path[:, c]) for c in range(3)]) - p
                q /= max(1e-6, np.linalg.norm(q))
                side = np.cross(q, [0, 1, 0]) * way
                way = -way
                stalk = side * rng.uniform(0.02, 0.09) + [0, rng.uniform(0.02, 0.11), 0]
                young = s / d[-1] > 0.82
                own = (0.085 if young else 0.128) * rng.uniform(0.8, 1.2) * size * (1 if fine else 1.55)
                to = side * rng.uniform(0.3, 1) + q * rng.uniform(-0.2, 0.8) + [0, rng.uniform(-0.55, 0.25), 0]
                to /= np.linalg.norm(to)
                up = np.array([rng.normal(0, 0.35), 1, rng.normal(0, 0.35)])
                parts.append(blade(np.maximum(p + stalk, [-99, 0.03, -99]), to, up, own, LEAF[2 if young else int(rng.random() < 0.45)], rng.uniform(0.1, 0.5), fine))
    return joined(parts)


# ---------------------------------------------------------------------------------------------------------------------
# Pictures


def clouds(rng, shape, cells):
    """Soft noise between 0 and 1."""
    small = rng.random((max(2, round(shape[0] / cells) + 2), max(2, round(shape[1] / cells) + 2))).astype(np.float32)
    return cv2.resize(small, shape[::-1], interpolation=cv2.INTER_CUBIC).clip(0, 1)


def palm_skin():
    """Three halves of feathers, the scars on a trunk, and the cut stalks below a crown."""
    rng = np.random.default_rng(3)
    k = 3  # drawn larger
    n = SIZE * k
    colour, cover = np.zeros((n, n, 3), np.float32), np.zeros((n, n), np.float32)
    looks = (((78, 104, 44), (128, 146, 78)), ((104, 118, 52), (156, 158, 88)), ((150, 122, 78), (186, 160, 112)))
    for (left, top, right, bottom), (dark, light) in zip(FROND, looks):
        x0, y0, y1 = left * n, top * n, bottom * n
        long, wide = (right - left) * n, y1 - y0
        dead = dark[0] > 140
        for i in range(190):
            t = 0.10 + 0.895 * (i + rng.uniform(-0.3, 0.3)) / 190
            if dead and rng.random() < 0.3:
                continue
            reach = wide * 0.98 * min(1, 0.30 + 3.1 * (t - 0.08)) * max(0.02, 1 - max(0, t - 0.42) ** 1.5 * 2.2) * rng.uniform(0.86, 1.0)
            lean = math.radians(56 - 22 * t + rng.normal(0, 4))  # forwards, more so near the tip
            root = np.array([x0 + t * long * 0.97, y1 - 2 * k])
            tip = root + [reach / math.tan(lean) * 0.62, -reach]
            tip[0] = min(tip[0], x0 + long * 0.998)
            bow = root + (tip - root) * 0.5 + [reach * 0.05, 0]
            u = np.linspace(0, 1, 9)[:, None]
            line = (1 - u) ** 2 * root + 2 * u * (1 - u) * bow + u**2 * tip
            broad = k * 2.7 * (np.sin(np.pi * np.clip(0.12 + 0.88 * u[:, 0], 0, 1)) ** 0.55 + 0.05)
            d = np.gradient(line, axis=0)
            nrm = np.column_stack([-d[:, 1], d[:, 0]]) / np.linalg.norm(d, axis=1, keepdims=True)
            f = rng.random()
            c = np.array(dark) * (1 - f) + np.array(light) * f
            c = c * rng.uniform(0.82, 1.12)
            for way, tone in ((1, 1.0), (-1, 0.84)):  # a leaflet is folded: one half is darker
                shape = np.vstack([line, (line + nrm * (way * broad)[:, None])[::-1]])
                q = np.rint(shape * 16).astype(np.int32)
                cv2.fillPoly(colour, [q], tuple(float(v) * tone for v in c), cv2.LINE_8, 4)
                cv2.fillPoly(cover, [q], 1.0, cv2.LINE_8, 4)
        # The stem, thick at its foot, with thorns there.
        u = np.linspace(0, 1, 60)
        edge = np.column_stack([x0 + u * long * 0.995, y1 - k * (7.5 - 6 * u)])
        shape = np.vstack([edge, [[x0 + long * 0.995, y1], [x0, y1]]])
        c = (150, 150, 86) if not dead else (164, 132, 86)
        q = np.rint(shape * 16).astype(np.int32)
        cv2.fillPoly(colour, [q], c, cv2.LINE_8, 4)
        cv2.fillPoly(cover, [q], 1.0, cv2.LINE_8, 4)
        for i in range(14):
            t = 0.02 + 0.09 * i / 14
            a = np.array([x0 + t * long, y1 - 5 * k])
            b = a + [wide * 0.05, -wide * rng.uniform(0.12, 0.24)]
            cv2.line(colour, tuple(int(v) for v in a), tuple(int(v) for v in b), (168, 158, 98), k)
            cv2.line(cover, tuple(int(v) for v in a), tuple(int(v) for v in b), 1.0, k)
    # Scars of old leaves: flat diamonds in rows that wind round the trunk.
    left, top, right, bottom = (round(v * n) for v in TRUNK)
    h, w = bottom - top, right - left
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    cols, rows = 9, 5
    u, v = x / w * cols, y / h * rows * 2
    a, b = (u + v / 2) % 1 - 0.5, (u - v / 2) % 1 - 0.5
    row = np.floor(u + v / 2) * 7.3 + np.floor(u - v / 2) * 3.1
    rim = np.maximum(np.abs(a), np.abs(b)) * 2
    own = (np.sin(row * 12.9898) * 43758.5453) % 1
    tone = 0.66 + 0.28 * own + 0.30 * clouds(rng, (h, w), 14 * k) - 0.28 * clouds(rng, (h, w), 4 * k)
    tone *= 1 - 0.62 * np.clip((rim - 0.74) / 0.2, 0, 1) + 0.22 * np.clip(1 - np.abs(rim - 0.66) / 0.08, 0, 1)
    streak = clouds(rng, (h, w), 3 * k) * 0.18
    colour[top:bottom, left:right] = (tone + streak)[..., None] * np.array([128, 112, 92])
    cover[top:bottom, left:right] = 1
    # Cut stalks: light ends that point up and out.
    left, top, right, bottom = (round(v * n) for v in CUT)
    h, w = bottom - top, right - left
    lump = np.zeros((h, w, 3), np.float32) + np.array([74, 58, 38])
    for r in range(9):
        for c in range(11):
            cx, cy = (c + (r % 2) / 2) / 11 * w, (r + 0.5) / 9 * h
            tall, wide = h / 9 * 0.95, w / 11 * 0.42
            for dx in (0, w, -w):
                q = np.array([[cx - wide + dx, cy + tall * 0.5], [cx + wide + dx, cy + tall * 0.5], [cx + wide * 0.8 + dx, cy - tall * 0.4], [cx - wide * 0.8 + dx, cy - tall * 0.4]])
                f = rng.uniform(0.75, 1.15)
                cv2.fillConvexPoly(lump, np.rint(q).astype(np.int32), tuple(float(v * f) for v in (146, 118, 78)))
                cv2.ellipse(lump, (int(cx + dx), int(cy - tall * 0.42)), (int(wide * 0.8), int(tall * 0.16)), 0, 0, 360, tuple(float(v * f) for v in (190, 162, 116)), -1)
    colour[top:bottom, left:right] = lump * (0.8 + 0.35 * clouds(rng, (h, w), 5 * k))[..., None]
    cover[top:bottom, left:right] = 1
    return smaller(colour, cover, k)


def succulent_skin():
    rng = np.random.default_rng(4)
    k = 2
    n = SIZE * k
    colour, cover = np.zeros((n, n, 3), np.float32), np.ones((n, n), np.float32)
    for j, (left, top, right, bottom) in enumerate(PAD):
        x0, y0, x1, y1 = (round(v * n) for v in (left, top, right, bottom))
        h, w = y1 - y0, x1 - x0
        base = np.array([112, 134, 84]) if j == 0 else np.array([128, 140, 92])
        tone = 0.86 + 0.20 * clouds(rng, (h, w), 60 * k) + 0.12 * clouds(rng, (h, w), 9 * k)
        im = tone[..., None] * base + (clouds(rng, (h, w), 90 * k)[..., None] - 0.5) * np.array([26, 8, -12])
        y = np.linspace(1, 0, h)[:, None, None]
        im = im * (1 - 0.12 * y) + np.array([30, 22, 8]) * y**5  # corky near the foot
        # A cushion with spines at each crossing of a slanting grid.
        for r in range(15):
            for c in range(9):
                p = np.array([(c + (r % 2) / 2 + 0.25) / 8.6 * w, (r + 0.5) / 15 * h]) + rng.normal(0, 1.6 * k, 2)
                cv2.circle(im, tuple(int(v) for v in p), int(2.6 * k), (118, 110, 76), -1, cv2.LINE_AA)
                for _ in range(4):
                    a = rng.uniform(0, 2 * np.pi)
                    q = p + np.array([math.cos(a), math.sin(a)]) * rng.uniform(5, 11) * k
                    cv2.line(im, tuple(int(v) for v in p), tuple(int(v) for v in q), (212, 206, 172), 1, cv2.LINE_AA)
        for _ in range(16):  # old scars
            p = (int(rng.integers(0, w)), int(rng.integers(0, h)))
            f = rng.uniform(1, 4.5) * k
            cv2.ellipse(im, p, (int(f), int(f * rng.uniform(0.5, 1))), rng.uniform(0, 180), 0, 360, (150, 134, 96), -1, cv2.LINE_AA)
        colour[y0:y1, x0:x1] = im
    x0, y0, x1, y1 = (round(v * n) for v in FRUIT)
    h, w = y1 - y0, x1 - x0
    im = np.array([168, 62, 52]) * (0.8 + 0.4 * clouds(rng, (h, w), 12 * k))[..., None]
    im += np.linspace(0, 1, h)[:, None, None] * np.array([-40, 40, 10])
    colour[y0:y1, x0:x1] = im
    x0, y0, x1, y1 = (round(v * n) for v in CORK)
    colour[y0:y1, x0:x1] = np.array([132, 116, 88]) * (0.6 + 0.6 * clouds(rng, (y1 - y0, x1 - x0), 8 * k))[..., None]
    for (left, top, right, bottom), base, rim, tip in ((AGAVE, (124, 146, 132), (96, 84, 56), (70, 48, 34)), (ALOE, (116, 138, 88), (152, 150, 104), (160, 104, 70))):
        x0, y0, x1, y1 = (round(v * n) for v in (left, top, right, bottom))
        h, w = y1 - y0, x1 - x0
        t, s = np.meshgrid(np.linspace(0, 1, w), np.abs(np.linspace(-1, 1, h)))
        tone = 0.88 + 0.16 * clouds(rng, (h, w), 30 * k) + 0.10 * cv2.resize(clouds(rng, (h, 8), 3 * k), (w, h))  # streaks along the leaf
        im = tone[..., None] * np.array(base) * (1.05 - 0.13 * s[..., None])
        pale = np.clip(1 - t / 0.16, 0, 1)[..., None]
        im = im * (1 - 0.5 * pale) + np.array([186, 190, 150]) * 0.5 * pale
        teeth = (s > 0.93 - 0.05 * (np.abs((t * 46) % 1 - 0.5) < 0.2))[..., None]
        im = np.where(teeth, np.array(rim), im)
        f = np.clip((t - 0.93) / 0.05, 0, 1)[..., None]
        colour[y0:y1, x0:x1] = im * (1 - f) + np.array(tip) * f
    return smaller(colour, cover, k)


def vine_skin():
    """Three leaves of a vine and the bark of its canes. The stalk is at the lower edge."""
    rng = np.random.default_rng(5)
    k = 3
    n = SIZE * k
    colour, cover = np.zeros((n, n, 3), np.float32), np.zeros((n, n), np.float32)
    for j, (left, top, right, bottom) in enumerate(LEAF):
        x0, y0, s = round(left * n), round(top * n), round((right - left) * n)
        base = np.array([(86, 118, 44), (98, 126, 50), (132, 156, 66)][j], float)
        im = np.zeros((s, s, 3), np.float32) + base
        blot = clouds(rng, (s, s), 40 * k)[..., None]
        im = im * (0.86 + 0.28 * blot) + (clouds(rng, (s, s), 110 * k)[..., None] - 0.5) * np.array([26, 6, -8])
        foot = np.array([0.5, 0.80])  # where the stalk meets the leaf
        lobes = [(0, 0.76, 0.50), (0.86, 0.53, 0.44), (-0.86, 0.53, 0.44), (1.80, 0.42, 0.46), (-1.80, 0.42, 0.46), (2.60, 0.21, 0.34), (-2.60, 0.21, 0.34)]
        lobes = [(a + rng.normal(0, 0.05), long * rng.uniform(0.94, 1.05), wide) for a, long, wide in lobes]
        a = np.linspace(-np.pi, np.pi, 720)
        r = np.where(np.abs(a) > 2.92, 0.03, 0.24)
        for b, long, wide in lobes:
            r = np.maximum(r, long * (1 - 0.60 * (np.abs(a - b) / wide) ** 2))
        r = r * (1 + 0.05 * (np.abs((np.arange(720) * 44 / 720) % 1 - 0.5) * 4 - 1))
        at = lambda a, r: np.stack([(foot[0] + r * np.sin(a)) * s, (foot[1] - r * np.cos(a)) * s], -1)  # noqa: E731
        mask = np.zeros((s, s), np.float32)
        cv2.fillPoly(mask, [np.rint(at(a, r) * 16).astype(np.int32)], 1.0, cv2.LINE_8, 4)
        cv2.line(mask, tuple(int(v) for v in foot * s), (s // 2, s - 1), 1.0, 5 * k)
        shade, vein = np.zeros((s, s), np.float32), np.zeros((s, s), np.float32)
        for b, long, _ in lobes[:5]:
            tip = at(np.array(b), np.array(long * 0.95))
            cv2.line(shade, tuple(int(v) for v in foot * s), tuple(int(v) for v in tip), 1.0, 13 * k)
            cv2.line(vein, tuple(int(v) for v in foot * s), tuple(int(v) for v in tip), 1.0, 3 * k)
            for i in range(1, 7):
                for way in (-1, 1):
                    q = foot * s + (tip - foot * s) * i / 7.4
                    d = np.array([math.sin(b + way * 0.75), -math.cos(b + way * 0.75)]) * s * (0.36 * long * (1 - i / 7.4) + 0.03)
                    cv2.line(vein, tuple(int(v) for v in q), tuple(int(v) for v in q + d), 0.6, k)
        cv2.line(vein, tuple(int(v) for v in foot * s), (s // 2, s - 1), 1.0, 5 * k)
        im *= 1 - 0.20 * cv2.GaussianBlur(shade, (0, 0), 5 * k)[..., None]
        vein = cv2.GaussianBlur(vein, (0, 0), 0.6 * k)[..., None]
        im = im * (1 - 0.7 * vein) + np.array([176, 190, 112]) * 0.7 * vein
        colour[y0 : y0 + s, x0 : x0 + s] = im
        cover[y0 : y0 + s, x0 : x0 + s] = mask
    x0, y0, x1, y1 = (round(v * n) for v in CANE)
    h, w = y1 - y0, x1 - x0
    fibre = cv2.resize(clouds(rng, (12, w), 3 * k), (w, h)) * 0.6 + clouds(rng, (h, w), 6 * k) * 0.4
    colour[y0:y1, x0:x1] = np.array([118, 96, 74]) * (0.45 + 0.85 * fibre)[..., None]
    cover[y0:y1, x0:x1] = 1
    return smaller(colour, cover, k)


def smaller(colour, cover, k):
    """A picture drawn k times larger, as linear light."""
    light = daylight.linear(np.clip(np.rint(colour), 0, 255).astype(np.uint8)) * cover[..., None]
    n = SIZE
    light, cover = (v.reshape(n, k, n, k, -1).mean((1, 3)) for v in (light, cover))
    return (light / np.maximum(cover, 1e-4)).astype(np.float32), cover[..., 0].astype(np.float32)


def scan_skin(folder, name):
    from PIL import Image

    textures = Path(folder) / name / "textures"
    light = daylight.linear(np.asarray(Image.open(next(textures.glob("*_diff_*"))).convert("RGB")))
    cut = [*textures.glob("*_alpha.*"), *textures.glob("*_mask.*")]
    a = np.asarray(Image.open(cut[0])).astype(np.float32)
    a = a[..., 0] if a.ndim == 3 else a
    a = cv2.resize(a / a.max(), light.shape[1::-1], interpolation=cv2.INTER_AREA)
    k = light.shape[0] // SIZE
    a = np.where(a > 0.2, a, 0)
    if name == "wild_rooibos_bush":  # its needles are nearly orange, those of the shrubs on Lanzarote a pale grey green
        yellow = np.clip((light[..., :2].mean(-1) / np.maximum(light[..., 2], 1e-3) - 1.8) / 0.8, 0, 1)[..., None]
        light = light * (1 + yellow * (np.array([0.9, 1.4, 2.8]) - 1))
    whole = np.dstack([light * a[..., None], a]).reshape(SIZE, k, SIZE, k, 4).mean((1, 3))
    return (whole[..., :3] / np.maximum(whole[..., 3:], 1e-4)).astype(np.float32), whole[..., 3].astype(np.float32)


# ---------------------------------------------------------------------------------------------------------------------
# From shapes to the file


def shapes(folder):
    """{name: (whole, near, farther away, colour)}: a plant with all its leaves, and with fewer for the app. A shrub is
    small enough to become a picture where it is not near."""
    rng = np.random.default_rng(8)
    thorn, thick, broad, mat, shrub = ([carded(s) for s in scanned(folder, name, k)] for k, name in enumerate(SCANS))
    print("scans", *(len(s.faces) for group in (thorn, thick, broad, mat, shrub) for s in group), flush=True)
    out = {}

    def add(name, whole, near, tint=(1, 1, 1), woody=0.3, leafy=False, widest=1.5):
        """leafy: with so many leaves that each has to do with two triangles from close by too."""
        out[name] = (whole, reduced(plain(whole) if leafy else whole, near, rng, woody, widest, 1 + leafy), None, tint)

    add("scrub0", thorn[0].moved(np.eye(3), 1.25, [0, 0, 0]), 6500, (0.95, 0.97, 0.95))
    add("scrub1", grouped(rng, [thorn[0], thorn[1], thorn[2]], 5, 0.40, 52, (1.45, 1.3)), 15000, (1.1, 1.05, 1.1), 0.35)
    add("scrub2", grouped(rng, [thorn[0], thorn[1], thorn[0]], 8, 0.80, 58, (1.85, 1.5)), 20000, (0.9, 0.97, 1.0), 0.35)
    add("spurge0", grouped(rng, thick[4:7], 4, 0.15, 50, (0.95, 0.9)), 9000)
    add("spurge1", grouped(rng, thick[2:6], 7, 0.40, 62, (0.82, 0.95)), 14000)
    add("spurge2", grouped(rng, thick[2:5], 9, 0.68, 66, (0.8, 1.1)), 17000)
    add("fig0", grouped(rng, [broad[2], broad[1]], 6, 0.5, 58, (0.95, 0.95)), 9000, (0.86, 0.95, 0.9), 0.15, True, 2.2)
    add("fig1", grouped(rng, [broad[1], broad[0], broad[2]], 8, 0.85, 60, (0.9, 0.95)), 12000, (0.86, 0.95, 0.9), 0.15, True, 2.2)
    add("low0", grouped(rng, mat, 4, 0.35, 34, (1.0, 1.0)), 8000, woody=0.15, leafy=True, widest=2.2)
    add("low1", grouped(rng, shrub[3:6], 4, 0.22, 34, (0.8, 0.85)), 9000, woody=0.1, leafy=True, widest=2.2)
    for name, how in {
        "palm0": (1, 1.3, 2.35, 62), "palm1": (2, 3.4, 2.5, 78), "palm2": (3, 6.4, 2.6, 82),
    }.items():
        fine = palm(*how)
        out[name] = (fine, fine, palm(how[0], how[1], how[2], round(how[3] * 0.8), fine=False), (1, 1, 1))
    for name, how in {"cactus0": (4, 4, 2, 0.34), "cactus1": (5, 6, 3, 0.36), "cactus2": (6, 7, 4, 0.36)}.items():
        fine = pear(*how)
        out[name] = (fine, fine, pear(*how, fine=False), (1, 1, 1))
    for name, how in {"aloe0": (7, 26, 0.55, 0.11, 62, ALOE), "aloe1": (8, 44, 1.25, 0.21, 78, AGAVE)}.items():
        fine = rosette(*how)
        out[name] = (fine, fine, rosette(*how, fine=False), (1, 1, 1))
    for name, how in {"vine0": (9, 15, 0.95, 0.42), "vine1": (10, 26, 1.3, 0.55)}.items():
        fine = vine(*how)
        out[name] = (fine, fine, vine(*how, fine=False), (1, 1, 1))
    return out


def extent(shape):
    p = shape.points[np.unique(shape.faces)]
    return float(np.quantile(np.hypot(p[:, 0], p[:, 2]), 0.997)), float(np.quantile(p[:, 1], 0.9995))


def screens(shape, skins, wide, tall):
    """Depth of a plant from the sun and from the parts of the sky."""
    out, size = [], 700
    for way in [-daylight.RIDE] + [plants.look(a, e) for e, a in plants.SKY]:
        view = raster.View(way, (0, 1, 0.001), (0, tall / 2, 0), size / (2.1 * math.hypot(wide, tall / 2)), (size, size))
        out.append((raster.draw(view, [shape.thing()], skins, plain=True)[0], view.turn, view.centre, view.scale))
    return out


WEIGHT = np.array([math.cos(math.radians(e)) / n for e, n in ((12, 7), (38, 6), (66, 4)) for _ in range(n)])
WEIGHT = WEIGHT / WEIGHT.sum()


def lit(shape, eyes, bias):
    """Share of the sun and of the sky on every point. A leaf gets the same all over."""
    clear = np.array([raster.lit(shape.points + shape.normals * 0.004, d, t, c, s, d.shape[1], d.shape[0], bias) for d, t, c, s in eyes])
    light = np.column_stack([clear[0], WEIGHT @ clear[1:]])
    thin = np.zeros(len(shape.points), bool)
    thin[shape.faces[shape.leaf > 0]] = True
    piece = pieces(shape)
    mean = np.column_stack([np.bincount(piece, light[:, k]) / np.bincount(piece) for k in (0, 1)])
    return np.where(thin[:, None], mean[piece], light)


def packed(shape, light, high):
    """A shape as bytes: points in half millimetres... see `readShape` in trees.mjs."""
    leaf = np.zeros(len(shape.points), np.uint8)
    leaf[shape.faces[shape.leaf > 0]] = 1
    skin = np.zeros(len(shape.points), np.uint8)
    skin[shape.faces] = shape.skin[:, None]
    # Points in the order in which the faces use them pack best.
    order = np.unique(shape.faces.ravel(), return_index=True)
    rank = np.empty(len(shape.points), np.int64)
    first = order[0][np.argsort(order[1])]
    rank[first] = np.arange(len(first))
    take = lambda v: v[first]  # noqa: E731
    faces = rank[shape.faces]
    q = np.rint(take(shape.points) * 1000).astype(np.int64)
    uv = np.rint(np.clip(take(shape.uv), 0, 1) * 4095).astype(np.int64)
    n = np.rint(take(shape.normals) * 127).astype(np.int64)
    return b"".join(
        [
            *(pack.deltas(q[:, k], 2) for k in range(3)), *(pack.deltas(uv[:, k], 2) for k in range(2)),
            *(n[:, k].astype(np.int8).tobytes() for k in range(3)), take(skin * 2 + leaf).astype(np.uint8).tobytes(),
            *(np.rint(np.clip(take(light)[:, k], 0, 1) * 255).astype(np.uint8).tobytes() for k in range(2)),
            pack.planes(np.maximum.accumulate(np.r_[-1, faces.ravel()])[:-1] + 1 - faces.ravel(), 2),
        ]
    ), len(first), len(faces)


def photographs(shape, skins, eyes, wide, tall, tint):
    out, sup = [], plants.SUPER
    size = (plants.TILE[0] * sup, plants.TILE[1] * sup)
    for e in plants.HEIGHTS:
        for a in range(plants.AROUND):
            r = math.radians(e)
            w, h = 2 * wide, tall * math.cos(r) + 2 * wide * math.sin(r)
            view = raster.View(plants.look(a * 360 / plants.AROUND, e), (0, 1, 0), (0, tall / 2, 0), (size[0] / w, size[1] / h), size)
            shot = raster.draw(view, [shape.thing()], skins)
            out.append(plants.spread(plants.finish(view, *shot, eyes, tint, sup, leaves=tuple(range(len(skins.ranges))))))
    return out


def old(names):
    """Plants of plants.bin with everything the app needs to build them."""
    data = (DEST.with_name("plants.bin")).read_bytes()
    size = int.from_bytes(data[4:8], "little")
    header, start = json.loads(data[8 : 8 + size]), 8 + size
    where = header.pop("blocks")
    take = lambda n: data[start + where[n][0] : start + sum(where[n])]  # noqa: E731
    blocks = {k: take(k) for k in ("cards", "facing", "sprigs", "leaning", "seats")}
    for n in names:
        blocks |= {f"{k}-{n}": take(f"{k}-{n}") for k in ("colour", "light", "tree", "glow")}
    header["plants"] = [p for p in header["plants"] if p["name"] in names]
    return header, blocks


def main(folder, look=None):
    skins = [scan_skin(folder, name) for name in SCANS] + [palm_skin(), succulent_skin(), vine_skin()]
    pictures = raster.Skins(skins)
    header, blocks = old(TREES)
    header |= {"skins": len(skins), "skin": SIZE}
    whole = np.concatenate([np.concatenate([plants.spread(np.dstack([a, c]))[..., 1:] for c, a in skins[i : i + 4]] + [np.zeros((SIZE, SIZE, 3))] * (4 - len(skins[i : i + 4])), 1) for i in range(0, len(skins), 4)])
    cover = np.concatenate([np.concatenate([a for _, a in skins[i : i + 4]] + [np.zeros((SIZE, SIZE))] * (4 - len(skins[i : i + 4])), 1) for i in range(0, len(skins), 4)])
    blocks["skins"] = plants.avif(np.rint(daylight.display(whole) * 255).astype(np.uint8), 62)
    blocks["cover"] = plants.avif(np.repeat(np.rint(cover * 255).astype(np.uint8)[..., None], 3, 2), 60)
    print("skins", len(blocks["skins"]) // 1000, len(blocks["cover"]) // 1000, "kB", flush=True)
    seen = []
    for name, (full, near, far, tint) in shapes(folder).items():
        wide, tall = extent(full)
        eyes = screens(full, pictures, wide, tall)
        tiles = photographs(full, pictures, eyes, wide, tall, tint)
        colour, shade = plants.sheets(tiles, 8)
        blocks[f"colour-{name}"], blocks[f"light-{name}"] = plants.avif(colour, 56), plants.avif(shade, 50, "4:4:4")
        meshes = []
        for key, shape in (("near", near), ("far", far)):
            if shape is None:
                continue
            data, points, faces = packed(shape, lit(shape, eyes, 0.03), tall)
            blocks[f"{key}-{name}"] = pack.squeeze(data)
            meshes.append([points, faces])
        top = tiles[plants.AROUND :]
        weight = np.concatenate([t[..., 0].ravel() for t in top])
        light = np.concatenate([(t[..., 1:4] * (0.75 * t[..., 4:5] / daylight.RIDE[1] + 0.25 * t[..., 5:6])).reshape(-1, 3) for t in top])
        header["plants"].append({"name": name, "wide": round(wide, 3), "tall": round(tall, 3), "mesh": meshes, "mean": ((light * weight[:, None]).sum(0) / weight.sum()).round(4).tolist(), "tint": tint})
        print(name, f"{wide:.2f} x {tall:.2f} m", "faces", *(len(s.faces) for s in (full, near, far) if s), "kB", *(len(blocks[f"{k}-{name}"]) // 1000 for k in ("colour", "light", "near", "far") if f"{k}-{name}" in blocks), flush=True)
        if look:
            four = [tiles[1], tiles[plants.AROUND + 2], *(photographs(s, pictures, eyes, wide, tall, tint)[1] for s in (near, far or near))]
            seen.append([(t, wide, tall) for t in four])
    if look:
        from PIL import Image

        def shown(tile, wide, tall):
            """In its own proportions, in the light of the ride."""
            t = tile
            im = daylight.display(np.where(t[..., :1] > 0, t[..., 1:4] * (1.5 * t[..., 4:5] + 0.6 * t[..., 5:6]), 0) * t[..., :1] + 0.16 * (1 - t[..., :1]))
            k = 256 / max(2 * wide, tall * 1.05)
            small = cv2.resize(im.astype(np.float32), (max(8, round(2 * wide * k)), max(8, round(tall * k))), interpolation=cv2.INTER_AREA)
            out = np.full((262, 262, 3), 0.44, np.float32)
            y, x = 260 - small.shape[0], (262 - small.shape[1]) // 2
            out[y : y + small.shape[0], x : x + small.shape[1]] = small
            return out

        rows = [np.concatenate([shown(*t) for t in r], 1) for r in seen]
        pairs = [np.concatenate(rows[i : i + 3] + [np.zeros_like(rows[0])] * (3 - len(rows[i : i + 3])), 1) for i in range(0, len(rows), 3)]
        Image.fromarray((np.concatenate(pairs) * 255).astype(np.uint8)).save(look, quality=88)
    return header, blocks


if __name__ == "__main__":
    data = pack.container(*main(sys.argv[1], *sys.argv[2:3]))
    DEST.write_bytes(data)
    print(DEST, len(data) // 1000, "kB")
