"""Pavements, gardens, traffic islands, walls and hedges from the official cadastral survey (AV).

Surveyors measured these outlines to a few centimetres. Only some cantons give the survey away for free use. The others
want a contract, and are left out here.
"""

import json
import pickle

import numpy as np

import sources

URL = "https://geodienste.ch/db/av_0/deu"
FREE = ("BE", "TI", "UR")  # "Freie Nutzung. Quellenangabe ist Pflicht."
COURSES = ("tremola", "scheidegg", "chasseral", "bielersee", "alpine")  # those that run through these cantons
NEAR = 320  # metres from the road
BOX = 500
SURFACES = {  # what lies on the ground, and what stands on it
    "LCSF": None,
    "SOSF": ("Mauer", "schmale_bestockte_Flaeche", "wichtige_Treppe", "Brunnen", "Bahnsteig", "massiver_Sockel"),
    "SOLI": ("Mauer", "wichtige_Treppe", "Bahngeleise", "schmale_bestockte_Flaeche"),
    "SOPT": ("Brunnen", "einzelner_Fels", "wichtiger_Einzelbaum", "Denkmal", "Bildstock_Kruzifix"),
}


def load(survey, course, line):
    """{layer: [(kind, [rings or lines or a point], thickness hint)]} near a course."""
    from scipy.spatial import cKDTree

    if course not in COURSES:
        return {name: [] for name in SURFACES}
    path = survey.cache / f"cadastre-{course}.pickle"
    if path.exists():
        return pickle.loads(path.read_bytes())
    line = np.asarray(line)[::10]
    road = cKDTree(line)
    cells = {(int(a) + i, int(b) + j) for a, b in np.floor(line / BOX) for i in (-1, 0, 1) for j in (-1, 0, 1)}
    cells = [c for c in sorted(cells) if road.query([(c[0] + 0.5) * BOX, (c[1] + 0.5) * BOX])[0] < NEAR + 0.7 * BOX]
    out = {}
    for layer, wanted in SURFACES.items():
        found = {}
        for e, n in cells:
            box = f"{e * BOX},{n * BOX},{(e + 1) * BOX},{(n + 1) * BOX}"
            reply = sources.fetch(URL, params={
                "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": f"ms:{layer}",
                "SRSNAME": "urn:ogc:def:crs:EPSG::2056", "BBOX": box, "OUTPUTFORMAT": "geojson",
            })
            for f in json.loads(reply.content)["features"]:
                info, shape = f["properties"], f["geometry"]
                kind = info.get("Art")
                if info.get("Kanton") not in FREE or not shape or info.get("Gueltigkeit", "gueltig") != "gueltig":
                    continue
                if wanted and kind not in wanted:
                    continue
                parts = shape["coordinates"]
                parts = {"Polygon": [parts], "MultiPolygon": parts, "LineString": [[parts]], "MultiLineString": [[p] for p in parts], "Point": [[[parts]]], "MultiPoint": [[[p]] for p in parts]}[shape["type"]]
                for rings in parts:
                    rings = [np.array(r, float)[:, :2] for r in rings]
                    if road.query(rings[0])[0].min() < NEAR + (200 if layer == "LCSF" else 0):
                        found[(kind, rings[0].round(2).tobytes())] = (kind, rings)
        out[layer] = list(found.values())
        print("cadastre", layer, len(out[layer]), flush=True)
    path.write_bytes(pickle.dumps(out))
    return out


def middle_line(ring, widest=1.4):
    """The line along the middle of a long thin shape, and how thick it is. None when the shape is not thin."""
    ring = ring[:-1] if np.abs(ring[0] - ring[-1]).max() < 1e-6 else ring
    side = np.linalg.norm(np.roll(ring, -1, 0) - ring, axis=1)
    total = side.sum()
    if total < 2 or len(ring) < 4:
        return None
    n = int(np.clip(total / 0.25, 24, 1600)) // 2 * 2
    at = np.r_[0, np.cumsum(side)]
    closed = np.vstack([ring, ring[:1]])
    walk = np.arange(n) / n * total
    p = np.column_stack([np.interp(walk, at, closed[:, k]) for k in (0, 1)])
    # Walk from one end along both sides at once. From the right end the two sides stay close to each other.
    half = n // 2
    step = np.arange(1, half, max(1, half // 60))
    start = np.arange(0, half, max(1, half // 200))
    gap = np.linalg.norm(p[(start[:, None] + step) % n] - p[(start[:, None] - step) % n], axis=2)
    best = start[gap.mean(1).argmin()]
    a, b = p[(best + np.arange(half + 1)) % n], p[(best - np.arange(half + 1)) % n]
    wide = np.linalg.norm(a - b, axis=1)
    thick = float(np.median(wide[2:-2])) if half > 6 else float(wide.mean())
    if thick > widest or np.quantile(wide, 0.95) > max(2.2 * thick, thick + 0.6):
        return None
    line = (a + b) / 2
    keep = np.r_[True, np.linalg.norm(np.diff(line, axis=0), axis=1) > 0.02]
    return line[keep], thick


def thin(ring, widest=1.4):
    """Walls that branch or run in a circle are cut into pieces that do not. [(line, thickness)]"""
    import shapely

    first = middle_line(ring, widest)
    if first:
        return [first]
    shape = shapely.Polygon(ring).buffer(0)
    out = []
    for size in (9.0, 3.5):
        rest = []
        for part in getattr(shape, "geoms", [shape]):
            if part.is_empty or part.geom_type != "Polygon":
                continue
            a, b, c, d = part.bounds
            for x in np.arange(a, c, size):
                for y in np.arange(b, d, size):
                    piece = part.intersection(shapely.box(x, y, x + size, y + size))
                    for q in getattr(piece, "geoms", [piece]):
                        if q.geom_type == "Polygon" and q.area > 0.05:
                            found = middle_line(np.array(q.exterior.coords), widest)
                            if found and np.linalg.norm(np.diff(found[0], axis=0), axis=1).sum() > 1.2 * found[1]:
                                out.append(found)
                            elif not found:
                                rest.append(q)
        shape = shapely.MultiPolygon(rest)
        if not rest:
            break
    return out
