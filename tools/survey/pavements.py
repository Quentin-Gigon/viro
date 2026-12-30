"""Pavements, traffic islands and platforms beside the road, with the kerbs around them.

The cadastral survey has their outlines where its canton gives it away (cadastre.py). In towns elsewhere a pavement runs
along the houses as far as the photo shows no grass there.
"""

import numpy as np

import cadastre
import road as roads

UP, PLATFORM = 0.10, 0.36  # metres above the street
NEAR = 110  # metres from the course


class Pavements:
    def __init__(self, shapes=(), kerbs=()):
        """shapes: [(rings, height)]. kerbs: [(line, height)], with the raised ground to the right of the line."""
        import shapely
        from scipy.spatial import cKDTree

        self.shapes, self.kerbs = list(shapes), list(kerbs)
        self.up = np.array([u for _, u in self.shapes])
        self.tree = shapely.STRtree([shapely.Polygon(r[0], r[1:]).buffer(0) for r, _ in self.shapes]) if self.shapes else None
        rows = [np.column_stack([walk(line, 1.0), side(walk(line, 1.0))]) for line, _ in self.kerbs]
        self.rows_ = np.vstack(rows) if rows else np.zeros((0, 4))
        self.near = cKDTree(self.rows_[:, :2]) if len(self.rows_) else None

    def lift(self, p):
        """How far each place is raised above the street, 0 for places that are not. And how far it is raised above the
        measured ground: a pavement falls back to it behind its kerb, a platform is as high everywhere."""
        import shapely

        out = np.zeros(len(p))
        if self.tree is None or not len(p):
            return out, out
        of, shape = self.tree.query(shapely.points(p), predicate="intersects")
        np.maximum.at(out, of, self.up[shape])
        if self.near is None:
            return out, out * 0.2
        in_ = self.near.query(p, distance_upper_bound=2.5)[0]
        return out, np.where(out > 0.2, out, out * (0.12 + 0.6 * np.clip((2.0 - in_) / 1.6, 0, 1)))

    def rows(self, box):
        """Points on both sides of every kerb inside (left, bottom, side)."""
        left, bottom, wide = box
        q = self.rows_
        q = q[((q[:, :2] > (left - 1, bottom - 1)) & (q[:, :2] < (left + wide + 1, bottom + wide + 1))).all(1)]
        return np.vstack([q[:, :2] - q[:, 2:] * 0.03, q[:, :2] + q[:, 2:] * 0.13])

    def crowded(self, p):
        return self.near.query(p, distance_upper_bound=0.45)[0] < 0.45 if self.near is not None else np.zeros(len(p), bool)


def walk(line, step):
    """Points about every `step` metres along a line, corners included."""
    out = [line[:1]]
    for a, b in zip(line[:-1], line[1:]):
        n = max(1, int(np.ceil(np.linalg.norm(b - a) / step)))
        out.append(a + (b - a) * (np.arange(1, n + 1) / n)[:, None])
    return np.vstack(out)


def side(line):
    """Unit vectors to the right of a line."""
    t = np.zeros_like(line)
    t[1:-1] = line[2:] - line[:-2]
    t[0], t[-1] = line[1] - line[0], line[-1] - line[-2]
    t /= np.maximum(1e-9, np.linalg.norm(t, axis=1, keepdims=True))
    return np.column_stack([t[:, 1], -t[:, 0]])


def surveyed(c):
    """Pavements, islands and platforms of the cadastral survey."""
    import shapely
    from shapely.ops import linemerge

    data = cadastre.load(c.survey, c.key, c.xy)
    streets = [shapely.Polygon(r[0], r[1:]).buffer(0) for kind, r in data["LCSF"] if kind == "Strasse_Weg"]
    tree = shapely.STRtree(streets)
    shapes, kerbs = [], []
    raised = [(r, UP) for kind, r in data["LCSF"] if kind in ("Trottoir", "Verkehrsinsel")] + [(r, PLATFORM) for kind, r in data["SOSF"] if kind == "Bahnsteig"]
    for rings, up in raised:
        if c.bed.tree.query(rings[0])[0].min() > NEAR:
            continue
        shape = shapely.Polygon(rings[0], rings[1:]).buffer(0)
        if shape.is_empty or shape.area < 1.5:
            continue
        shapes.append((rings, up))
        near = tree.query(shape, predicate="dwithin", distance=0.3)
        if up == UP and not len(near):
            continue
        edge = shape.boundary if up != UP else shape.boundary.intersection(shapely.union_all([streets[k] for k in near]).buffer(0.1))
        lines = [g for g in getattr(edge, "geoms", [edge]) if g.geom_type in ("LineString", "LinearRing") and g.length > 0.05]
        if not lines:
            continue
        joined = linemerge([shapely.LineString(g.coords) for g in lines])
        for g in getattr(joined, "geoms", [joined]):
            if g.length < 0.8:
                continue
            line = np.array(g.simplify(0.03).coords)[:, :2]
            middle = line[:-1] + (line[1:] - line[:-1]) / 2
            right = side(line)
            on = shapely.contains_xy(shape, *(middle + right[:-1] * 0.2).T)
            kerbs.append((line if on.mean() > 0.5 else line[::-1], up))
    return shapes, kerbs


def edges(c, edge, step):
    """Where a surveyed kerb runs along the course, it is the edge of the asphalt. edge: left and right, every `step` metres."""
    import shapely

    shapes, _ = surveyed(c)
    if not shapes:
        return edge
    tree = shapely.STRtree([shapely.Polygon(r[0], r[1:]).buffer(0) for r, _ in shapes])
    parts = tree.geometries
    at = np.arange(0, len(c.d))
    found = np.full((2, len(at)), np.nan)
    for i in at:
        p, r = c.xy[i], c.bed.right[i]
        for hand in (0, 1):
            ray = shapely.LineString([p, p + r * (2 * hand - 1) * 8.5])
            near = tree.query(ray, predicate="intersects")
            gaps = [shapely.Point(p).distance(parts[k].intersection(ray)) for k in near]
            gaps = [g for g in gaps if g > 1.2]
            if gaps:
                found[hand, i] = min(gaps)
    out = edge.copy()
    rows = np.arange(edge.shape[1]) * step
    for hand in (0, 1):
        photo = np.interp(c.d, rows, edge[hand])
        v = found[hand]
        ok = np.isfinite(v) & (v < photo + 2.6) & (v > photo - 1.8)
        share = roads.gaussian_filter1d(roads.median_filter(ok * 1.0, 5), 1.5)
        filled = np.interp(np.arange(len(v)), np.flatnonzero(ok), v[ok]) if ok.any() else photo
        mixed = photo + (filled - photo) * np.clip(share * 1.6 - 0.3, 0, 1)
        mixed = mixed + 0.10 * np.clip(share * 1.6 - 0.3, 0, 1)  # the asphalt ends below the stones
        gap = np.interp(rows, c.d, mixed) - np.interp(rows, c.d, photo)
        out[hand] = edge[hand] + gap
        print("kerbs along the", ("left", "right")[hand], round(float(ok.mean()), 2), "of the way, moved by", np.quantile(np.abs((v - photo)[ok]), [0.5, 0.9]).round(2) if ok.any() else "", flush=True)
    return out


def faces(c, walls, hand, d):
    """How far from the road's middle a wall that holds the ground beside it stands, 99 where there is none.
    hand: 0 for the left side, 1 for the right. d: every metre of the course."""
    from scipy.ndimage import minimum_filter1d

    out = np.full(len(d), 99.0)
    if walls.tree is None:
        return out
    beyond, _, _, i = c.bed.nearest(walls.xy)
    away = (walls.way * c.bed.right[i]).sum(1) * (2 * hand - 1) > 0.3
    on = (c.bed.hand(walls.xy, i) == hand) & away & (beyond < 6) & (walls.top - walls.foot > 0.3)
    at = np.clip(np.rint(c.d[i[on]]).astype(int), 0, len(d) - 1)
    np.minimum.at(out, at, beyond[on] + c.wide[hand][i[on]])
    return minimum_filter1d(out, 3)


def guessed(c, town, ways, walls):
    """Pavements along the houses of towns that the survey is not open for. town: metres to the nearest house, per point.
    walls: what holds the ground beside the road. A pavement ends there."""
    import shapely

    import daylight
    import rims

    d = np.arange(0, c.d[-1], 1.0)
    house = np.interp(d, c.d, town)
    deck = np.interp(d, c.d, c.deck) > 0.5
    covered = np.zeros(len(d), bool)
    known = [shapely.Polygon(r[0], r[1:]).buffer(0) for kind, r in cadastre.load(c.survey, c.key, c.xy)["LCSF"] if kind == "Strasse_Weg"]
    line = np.column_stack([np.interp(d, c.d, c.xy[:, k]) for k in (0, 1)])
    right = np.column_stack([np.interp(d, c.d, c.bed.right[:, k]) for k in (0, 1)])
    right /= np.maximum(1e-6, np.linalg.norm(right, axis=1, keepdims=True))
    if known:
        covered[np.unique(shapely.STRtree(known).query(shapely.points(line), predicate="intersects")[0])] = True
    shapes, kerbs = [], []
    others = shapely.STRtree(ways) if ways else None
    for hand in (0, 1):
        sign = 2 * hand - 1
        edge = np.interp(d, c.d, c.wide[hand])
        face = faces(c, walls, hand, d)
        gap = np.minimum(np.interp(d, c.d, np.minimum(c.room[hand], 9.0)), face) - edge
        at = rims.spots(c, sign, d, np.arange(0.4, 1.7, 0.2))
        light = daylight.linear(roads.sample(c.survey, at))
        green = np.median(light[..., 1] / np.maximum(np.maximum(light[..., 0], light[..., 2]), 1e-3), 1)
        green = roads.gaussian_filter1d(np.clip((green - 1.0) / 0.12, 0, 1), 5) > 0.5
        on = (house < 17) & ~deck & ~covered & ~green & (gap > 0.85)
        on = rims.closed(on, 15) & (gap > 0.6) & ~deck
        off = np.where(gap < 3.4, edge + np.maximum(-0.08, gap - 2.2), edge - 0.08)  # the asphalt ends below the stones
        off = roads.gaussian_filter1d(roads.median_filter(off, 15), 3)
        off = np.maximum(off, edge - 0.08)
        wide = np.where(gap < 3.6, np.maximum(0.6, edge + gap - 0.05 - off), 1.9)
        wide = roads.gaussian_filter1d(roads.median_filter(wide, 9), 2)
        off = np.minimum(off, np.maximum(edge - 0.08, face - 0.65))
        wide = np.minimum(wide, np.maximum(0.3, face - 0.04 - off))
        kerb, back = line + right * (sign * off)[:, None], line + right * (sign * (off + wide))[:, None]
        if others is not None:  # it opens where another street comes in
            strip = shapely.linestrings(np.stack([line + right * (sign * (edge + 0.5))[:, None], line + right * (sign * (edge + 3.0))[:, None]], 1))
            on[np.unique(others.query(strip, predicate="intersects")[0])] = False
        for a, b in rims.runs(on, 24):
            k = np.arange(a, b + 1)
            ring = np.vstack([kerb[k], back[k][::-1], kerb[k][:1]])
            shape = shapely.Polygon(ring).buffer(0)
            for part in getattr(shape, "geoms", [shape]):
                if part.area > 4:
                    shapes.append(([np.array(part.exterior.coords)], UP))
            kerbs.append((kerb[k] if hand else kerb[k][::-1], UP))
    return shapes, kerbs
