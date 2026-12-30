"""The ground of Lanzarote and what grows on it: what each spot is made of, the pits of the vines, and every plant with
its kind, height and colour.

The black ash and the lava are told apart by how rough the photo is there. Fields, towns and beaches come from the maps.
Nobody has measured how deep a pit is or how tall a plant. Both follow from how wide they are.
"""

import cv2
import numba
import numpy as np

import daylight
import kinds
import pack
import stand
from canary_fields import ALOE, CACTI, CACTUS, ALOES, FALLOW, FIG, FIGS, GREENS, KINDS, LOW, NONE, OLIVES, PALM, SCRUB, SPURGE, TREE, TREES, VINE, VINES

# What the base map says about a surface. None: the photo knows better.
TOWN = {
    "Pavimento": kinds.CONCRETE, "Acera": kinds.CONCRETE, "Asfalto": kinds.PAVED, "Arcén": kinds.PAVED,
    "Playa de arena": kinds.SAND, "Playa de callado": kinds.SCREE, "Cantera": kinds.SCREE, "Escombrera": kinds.SCREE,
}
BLOCK = "Viario urbano (5.000)"  # called streets, but these are the blocks between them
LOOSE = ("No pavimentado", "Zona Ajardinada", "Suelo no urbano", "Zona en obras", "Zona nueva construcción")
STILL = (5436, 5439, 5440)  # lagoons and reservoirs
POOLS = 5463


def areas(rows, square, cells, value, out):
    """Draw areas with their holes. value(what): the number of an area, None to leave it out."""
    left, bottom, side = square
    scale = cells / side
    done = set()
    for k in rows.within((left, bottom, left + side, bottom + side)):
        thing, first = int(rows.of[k, 0]), int(k - rows.of[k, 1])
        if first in done:
            continue
        done.add(first)
        number = value(str(rows.what[thing]) if rows.what is not None else "")
        if number is None:
            continue
        rings = [first]
        while rings[-1] + 1 < len(rows.of) and rows.of[rings[-1] + 1, 0] == thing and rows.of[rings[-1] + 1, 1] > 0:
            rings.append(rings[-1] + 1)
        spots = [np.rint(((rows.part(r)[:, :2] - (left, bottom + side)) * (1, -1) * scale - 0.5) * 16).astype(np.int32) for r in rings]
        cv2.fillPoly(out, spots, int(number), cv2.LINE_8, 4)
    return out


def materials(survey, square, light, z, homes, data, osm, own, away):
    """The kind of ground in every half-metre cell of a square. light: evened photo, z: heights, homes: metres to a
    house. own(points): True for lines that are the course's own road. away: metres to that road."""
    n = kinds.CELLS
    f = survey.fields
    lab = cv2.GaussianBlur(stand.to_lab(light), (0, 0), 0.9)
    bright, red, yellow = lab[..., 0], lab[..., 1], lab[..., 2]
    value = np.log(light @ daylight.WEIGHT + 0.004)
    fine = value - cv2.GaussianBlur(value, (0, 0), 2.5)
    rough = np.sqrt(cv2.GaussianBlur(fine * fine, (0, 0), 4))
    field = f.map(square, n, np.ones(len(f.group), np.uint8)) > 0
    ash = f.map(square, n, f.ash) > 0
    green = cv2.GaussianBlur(survey.infrared((square[0], square[1], square[0] + square[2], square[1] + square[2]), (n, n)), (0, 0), 2)
    out = np.full((n, n), kinds.SOIL, np.uint8)
    out[(bright > 40) & (rough > 0.13)] = kinds.SCREE
    out[(bright > 64) & (rough < 0.1) & (yellow > 5)] = kinds.SAND
    lichen = (bright >= 40) & (bright < 56) & (rough > 0.17) & ~field & (homes > 20) & (np.abs(red) < 4)
    out[lichen] = kinds.LAVA
    dark = (bright < 43) & (yellow < 4.5) & (np.abs(red) < 3.5)
    out[dark] = np.where((rough < 0.13) | ash | (homes < 12), kinds.ASH, kinds.LAVA)[dark]
    out[(red > 4.5) & (yellow > 4) & ~lichen] = kinds.SOIL
    out = cv2.medianBlur(out, 7)
    # Lichen makes some lava brown. What lies in the middle of a lava field and is as rough belongs to it.
    black = cv2.blur(np.isin(out, (kinds.LAVA, kinds.ASH)).astype(np.float32), (61, 61))
    out[(out == kinds.SOIL) & (black > 0.45) & (np.abs(red) < 5) & (rough > 0.12) & ~field & (homes > 20)] = kinds.LAVA
    zone = np.full((n, n), 255, np.uint8)
    for rows in f.town:
        areas(rows, square, n, TOWN.get, zone)
    out = np.where(zone < 255, zone, out)
    # The map leaves the streets of a town out. Cars, kerbs and paint there look like stones in the photo, and so do
    # the yards round the houses.
    block, loose = np.zeros((n, n), np.uint8), np.zeros((n, n), np.uint8)
    for rows in f.town:
        areas(rows, square, n, lambda what: 1 if what == BLOCK else None, block)
        areas(rows, square, n, lambda what: 1 if what in LOOSE else None, loose)
    built = (block > 0) | np.isin(zone, (kinds.CONCRETE, kinds.PAVED))
    if built.any():
        beside = cv2.distanceTransform((~built).astype(np.uint8), cv2.DIST_L2, 5) / 2
        out[(zone == 255) & (block == 0) & (loose == 0) & (homes < 60) & (beside < np.where(away < 14, 20, 6))] = kinds.PAVED
        out[(zone == 255) & (loose == 0) & (block > 0) & (homes < 9) & np.isin(out, (kinds.SCREE, kinds.SAND, kinds.LAVA))] = kinds.CONCRETE
    # Lawns, golf greens and pitches: green all over, not in spots, and smoother than the crowns of trees.
    turf = cv2.morphologyEx((green > 0.17).astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    count, label, stats, _ = cv2.connectedComponentsWithStats(turf, connectivity=4)
    if count > 1:
        area = stats[:, cv2.CC_STAT_AREA]
        even = np.bincount(label.ravel(), rough.ravel(), count) / area
        large = (area / 4 > 130) & (even < 0.15)
        large[0] = False
        out[large[label] & (out != kinds.PAVED)] = kinds.LAWN
    m = kinds.Map(square, 0)
    m.cells = out
    kinds.streets(m, data["STRASSE"], osm, own)
    for rows in f.still:
        areas(rows, square, n, lambda what: kinds.WATER, m.cells)
    areas(f.pools, square, n, lambda what: kinds.CONCRETE, m.cells)
    m.cells[cv2.morphologyEx((z <= 0.02).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)) > 0] = kinds.WATER
    return m.cells


@numba.njit(cache=True)
def _dig(z, row, col, radius, deep):
    rows, cols = z.shape
    for n in range(len(row)):
        r = radius[n]
        for i in range(max(0, int(row[n] - r)), min(rows, int(row[n] + r) + 2)):
            for j in range(max(0, int(col[n] - r)), min(cols, int(col[n] + r) + 2)):
                d = ((i - row[n]) ** 2 + (j - col[n]) ** 2) / (r * r)
                if d < 1:
                    z[i, j] = min(z[i, j], z[i, j] - deep[n] * (1 - d))


def dug(z, square, pits):
    """The ground with the pits of the vines in it. pits: x, y, radius."""
    if not len(pits):
        return z
    left, bottom, side = square
    row, col = (bottom + side - pits[:, 1]) * 2 - 0.5, (pits[:, 0] - left) * 2 - 0.5
    out = z.copy()
    # The terrain model has cells of 2 m and knows a part of the hollow already.
    _dig(out, row, col, pits[:, 2] * 2 * 0.96, np.minimum(0.46 * pits[:, 2], 0.95))
    return out


@numba.njit(cache=True)
def _domes(top, low, row, col, radius, tall, edge):
    rows, cols = top.shape
    for n in range(len(row)):
        r = max(radius[n], 0.7)
        foot = low[min(rows - 1, max(0, int(row[n]))), min(cols - 1, max(0, int(col[n])))]
        for i in range(max(0, int(row[n] - r)), min(rows, int(row[n] + r) + 2)):
            for j in range(max(0, int(col[n] - r)), min(cols, int(col[n] + r) + 2)):
                d = ((i - row[n]) ** 2 + (j - col[n]) ** 2) / (r * r)
                if d < 1:
                    top[i, j] = max(top[i, j], foot + tall[n] * (1 - d * edge[n]))


def raised(z, square, found, roofs):
    """The top of whatever stands there: roofs, walls and plants. found: lists of `Fields.square`."""
    left, bottom, side = square
    top = z.copy()
    n = len(z)
    over = np.zeros(z.shape, np.float32)
    spots = lambda p: np.rint(((p - (left, bottom + side)) * (2, -2) - 0.5) * 16).astype(np.int32)  # noqa: E731
    for part in found:
        for p, _, tall, thick, _ in part["walls"]:
            if (p[:, 0].max() > left) and (p[:, 0].min() < left + side) and (p[:, 1].max() > bottom) and (p[:, 1].min() < bottom + side):
                cv2.polylines(over, [spots(p)], False, float(tall), 2 if thick > 0.45 else 1, cv2.LINE_8, 4)
        p = part["plants"]
        p = p[(p[:, 0] > left - 6) & (p[:, 0] < left + side + 6) & (p[:, 1] > bottom - 6) & (p[:, 1] < bottom + side + 6)] if len(p) else p
        if len(p):
            _domes(top, z, (bottom + side - p[:, 1]) * 2 - 0.5, (p[:, 0] - left) * 2 - 0.5, p[:, 2] * 2, p[:, 4], np.where(p[:, 5] == PALM, 0.35, 0.8))
    top = np.maximum(top, z + over)
    triangles, tall = roofs
    if len(triangles):
        plate = np.full((n, n), -1e4, np.float32)
        for k in np.argsort(tall, kind="stable"):
            cv2.fillConvexPoly(plate, spots(triangles[k]), float(tall[k]), cv2.LINE_8, 4)
        top = np.maximum(top, plate)
    return top


def named(survey, e, n, plants, fields):
    """Adds the height and the kind to the plants of a square: x, y, radius, strength, height, kind."""
    left, bottom = e * 1000, n * 1000
    if not len(plants):
        return np.zeros((0, 6))
    x, y, r, strong = plants.T
    i, j = np.clip(((bottom + 1000 - y)).astype(int), 0, 999), np.clip((x - left).astype(int), 0, 999)
    crop = fields.map((left, bottom, 1000), 1000, fields.group)[i, j]
    grown = fields.map((left, bottom, 1000), 1000, fields.garden)[i, j] > 0  # figs, cacti or trees in the field or round it
    rng = np.random.default_rng(e * 7919 + n)
    dice = rng.random(len(x))
    kind = np.full(len(x), SCRUB)
    kind[(dice < 0.3) & (strong > 14)] = SPURGE  # greener than the thorny ones
    kind[crop == VINES] = np.where(r > 1.7, np.where(dice < 0.5, FIG, SCRUB), VINE)[crop == VINES]
    kind[(crop == CACTI)] = CACTUS
    kind[crop == ALOES] = ALOE
    kind[crop == FIGS] = FIG
    kind[np.isin(crop, (OLIVES, TREES)) & (r > 0.7)] = TREE
    kind[crop == GREENS] = np.where(r > 1.3, TREE, LOW)[crop == GREENS]
    kind[(crop == FALLOW) & grown & (r > 1.0) & (dice < 0.6)] = FIG
    # Gardens and streets.
    home = survey.town_near(np.column_stack([x, y])) < 14
    kind[home & np.isin(crop, (NONE, FALLOW))] = np.where(r > 1.5, TREE, np.where(dice < 0.3, CACTUS, np.where(dice < 0.65, SPURGE, LOW)))[home & np.isin(crop, (NONE, FALLOW))]
    palms = fields.palm_tree
    out = np.column_stack([x, y, r, strong, np.zeros(len(x)), kind])
    here = fields.palms[(fields.palms[:, 0] >= left) & (fields.palms[:, 0] < left + 1000) & (fields.palms[:, 1] >= bottom) & (fields.palms[:, 1] < bottom + 1000)]
    if len(here):
        from scipy.spatial import cKDTree

        gap, k = palms.query(np.column_stack([x, y]))
        crown = (gap < np.maximum(1.6, 0.8 * r)) & (r > 0.6)
        out[crown, 5] = PALM
        out[crown, 2] = np.clip(out[crown, 2] * 1.1, 1.3, 3.6)
        # The map has some that the infrared photo hides below others.
        lost = cKDTree(np.column_stack([x, y])[crown]).query(here)[0] > 2.2 if crown.any() else np.ones(len(here), bool)
        lost &= fields.line.query(here)[0] < 640
        more = here[lost]
        out = np.vstack([out, np.column_stack([more, np.full(len(more), 2.3), np.full(len(more), 20.0), np.zeros(len(more)), np.full(len(more), PALM)])])
        # Small spots inside a crown are its own fronds.
        big = out[out[:, 5] == PALM]
        if len(big):
            gap, k = cKDTree(big[:, :2]).query(out[:, :2])
            out = out[(out[:, 5] == PALM) | (gap > 0.8 * big[k, 2])]
    kind, r, luck = out[:, 5].astype(int), out[:, 2], rng.random(len(out))
    tall = np.select(
        [kind == k for k in range(len(KINDS))],
        [
            np.clip(0.55 * r + 0.2 * luck, 0.3, 0.95), np.clip(r * (0.65 + 0.3 * luck), 0.25, 1.5), np.clip(r * (0.6 + 0.3 * luck), 0.25, 1.3),
            1.6 + 1.25 * r + 3.4 * luck**1.6, np.clip(r * (0.7 + 0.3 * luck), 0.6, 2.6), np.clip(r * (1.0 + 0.6 * luck), 0.5, 2.3),
            np.clip(r * (1.5 + 0.9 * luck), 1.2, 7.5), np.clip(r * (0.7 + 0.4 * luck), 0.2, 0.9), np.clip(r * (0.8 + 0.3 * luck), 0.25, 0.8),
        ],
    )
    out[:, 4] = tall
    return out


def rows(square, found, light, away):
    """Plants of a square as rows of [row, column, height, radius, kind, r, g, b] in half-metre cells, without those that
    nobody can make out from the road. light: evened photo in cells of half a metre."""
    left, bottom, side = square
    if not len(found):
        return np.zeros((0, 8))
    i, j = (bottom + side - found[:, 1]) * 2 - 0.5, (found[:, 0] - left) * 2 - 0.5
    keep = (i >= 0) & (j >= 0) & (i < 2 * side) & (j < 2 * side) & (found[:, 2] > np.interp(away, [60, 160, 320, 640], [0.0, 0.35, 0.75, 1.15]))
    found, i, j = found[keep], i[keep], j[keep]
    soft = cv2.GaussianBlur(light, (0, 0), 1.0)
    colour = soft[np.clip(np.rint(i).astype(int), 0, 2 * side - 1), np.clip(np.rint(j).astype(int), 0, 2 * side - 1)]
    return np.column_stack([i, j, found[:, 4], found[:, 2], found[:, 5], colour])


def parapets(found, bed, ground):
    """Walls beside the road where the land falls away behind them are parapets. The map knows how high their top lies, but
    measured from the slope below they would stand far too tall over the road."""
    out = []
    for p, kind, tall, thick, colour in found:
        q = np.asarray(p, float)[:, :2]
        if bed.tree.query(q)[0].min() < 9:
            beyond, road, _, i = bed.nearest(q)
            if beyond.min() < 2.2:
                far = q + bed.right[i] * ((bed.hand(q, i) * 2 - 1) * 2.0)[:, None]
                fall = float(np.median(road - ground(*far.T)))
                if fall > 0.6:
                    most = 0.8 + max(0.0, 1.5 - fall) + float(np.median(road - ground(*q.T)))
                    tall = min(tall, max(0.5, most))
        out.append((p, kind, tall, thick, colour))
    return out


def walls(found, square, base, ground):
    """The block of walls of a square: loose lava stones, plastered and plain ones. ground(x, y): height of the ground."""
    left, bottom, side = square
    heads, points = [], []
    for p, kind, tall, thick, colour in found:
        middle = p[len(p) // 2]
        if not (left <= middle[0] < left + side and bottom <= middle[1] < bottom + side):
            continue
        q = p[np.r_[True, np.linalg.norm(np.diff(p, axis=0), axis=1) > 0.05]]
        if len(q) < 2:
            continue
        q = q[:250]
        shade = np.clip(np.rint(daylight.display(np.asarray(colour, float)) * 255), 0, 255)
        heads.append([kind, min(255, round(tall * 50)), min(255, round(thick * 100)), *shade, len(q)])
        points.append(np.column_stack([q[:, 0] - left, ground(q[:, 0], q[:, 1]) - base, bottom + side - q[:, 1]]))
    if not heads:
        return None, 0
    order = np.lexsort(([p[0, 0] for p in points], [p[0, 2] // 40 for p in points]))
    heads, points = np.array(heads, int)[order], [points[k] for k in order]
    q = np.rint(np.vstack(points) * 50).astype(np.int64)
    data = b"".join(pack.planes(heads[:, k], 1) for k in range(7)) + b"".join(pack.deltas(q[:, k], 3) for k in range(3))
    return pack.squeeze(data), {"walls": len(heads), "points": len(q)}
