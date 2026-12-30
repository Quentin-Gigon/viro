"""What maps know about Lanzarote, in the forms that the builder has for Switzerland.

The topographic base 1:5,000 of the Canarian government (2004 to 2006) has every house, wall, pole and wire with
heights. OpenStreetMap has the roads and what was built since. The heights of the base map differ from today's terrain
model by up to a metre, evenly over some kilometres. Its own spot heights show by how much.
"""

import collections
import gzip
import json
import math
import os
import zipfile

import numpy as np

import sources

BASE = "https://opendata.sitcan.es/upload/074/C05/shp/074_C05_LZ.zip"
CROPS = "https://opendata.sitcan.es/upload/medio-rural/gobcan_mapa-cultivos_lz_shp.zip"  # field by field, 2025
PALMS = "https://opendata.sitcan.es/upload/medio-ambiente/gobcan_medio-ambiente_mapa-palmeras.zip"  # palm by palm
NEAR = 1500  # metres from the course
HOMES = 1000  # the same for houses
KEEP = ("atributo",)
WANTED = {
    "a": (5436, 5439, 5440, 5446, 5447, 5448, 5451, 5452, 5453, 5455, 5458, 5459, 5460, 5463, 5464, 5466, 5471, 5478, 5486, 5487, 5489, 5515, 5521, 5523, 5525, 5526, 5527),
    "l": (5160, 5162, 5163, 5164, 5205, 5214, 5242, 5281, 5292, 5637, 5638, 5639),
    "p": (5015, 5229, 5284, 5285, 5288, 5329, 5343),
    "t": (5327,),
}


class Rows:
    """Objects of one kind. xyz: all their points, start: the first point of each part, of: object and ring of each part."""

    def __init__(self, path):
        with np.load(path) as f:
            self.xyz, self.start, self.of = f["xyz"], f["start"], f["of"]
            self.what = f["atributo"] if "atributo" in f.files else None
        low = np.minimum.reduceat(self.xyz[:, :2], self.start[:-1]) if len(self.xyz) else np.zeros((0, 2))
        high = np.maximum.reduceat(self.xyz[:, :2], self.start[:-1]) if len(self.xyz) else np.zeros((0, 2))
        self.box = np.hstack([low, high])

    def part(self, k):
        return self.xyz[self.start[k] : self.start[k + 1]]

    def within(self, box):
        """Numbers of the parts that reach into (left, bottom, right, top)."""
        b = self.box
        return np.flatnonzero((b[:, 0] < box[2]) & (b[:, 2] > box[0]) & (b[:, 1] < box[3]) & (b[:, 3] > box[1]))


def download(url, path):
    if not path.exists():
        part = path.with_suffix(".part")
        with sources.session().get(url, stream=True, timeout=120) as reply, open(part, "wb") as f:
            reply.raise_for_status()
            for piece in reply.iter_content(1 << 20):
                f.write(piece)
        part.replace(path)
    return path


def fields(folder, area):
    """The map of crops and the palms, cut down to what lies near the course. In the form of `Rows`."""
    import pyogrio
    import shapely

    if (folder / "crops.npz").exists():
        return
    meta, _, shapes, columns = pyogrio.raw.read(f"/vsizip/{download(CROPS, folder / 'crops.zip')}")
    columns, shapes = dict(zip(meta["fields"], columns)), shapely.from_wkb(shapes)
    xy, of, what = [], [], []
    for k in np.flatnonzero(shapely.intersects(area, shapes)):
        for shape in getattr(shapes[k], "geoms", [shapes[k]]):
            for j, ring in enumerate((shape.exterior, *shape.interiors)):
                xy.append(shapely.get_coordinates(ring))
                of.append((len(what), j))
        what.append("|".join(str(columns[name][k]) for name in ("CULTIVO_NA", "TECNICA_NA", "BORDE_NA", "DISEMI_NA", "ABANDON_NA")))
    path = f"/vsizip/{download(PALMS, folder / 'palms.zip')}"
    _, _, shapes, _ = pyogrio.raw.read(path, where="ISLA='LANZAROTE'", columns=["ISLA"])
    palms = shapely.get_coordinates(shapely.from_wkb(shapes))
    np.save(folder / "palms.npy", palms[shapely.contains_xy(area, *palms.T)])
    start = np.r_[0, np.cumsum([len(p) for p in xy])]
    np.savez(folder / "crops.npz", xyz=np.concatenate(xy), start=start, of=np.array(of), atributo=np.array(what))


def prepare(cache, line):
    """Read the maps once, and keep what lies near the course."""
    folder = cache / "canary-base"
    if (folder / "done").exists() and (folder / "crops.npz").exists():
        return folder
    os.environ["OGR_GEOMETRY_ACCEPT_UNCLOSED_RING"] = "YES"
    import pyogrio
    import shapely

    folder.mkdir(exist_ok=True)
    area = shapely.LineString(line[::10]).buffer(NEAR)
    shapely.prepare(area)
    fields(folder, area)
    if (folder / "done").exists():
        return folder
    source = download(BASE, folder / "C05_LZ.zip")
    found = collections.defaultdict(lambda: {"xyz": [], "of": [], "count": 0, "what": []})
    for name in zipfile.ZipFile(source).namelist():
        kind = name[:-4][-1:]
        if not name.endswith(".zip") or kind not in WANTED:
            continue
        path = f"/vsizip//vsizip/{source}/{name}"
        try:
            info = pyogrio.read_info(path)
        except pyogrio.errors.DataSourceError:
            continue
        if not info["features"] or not area.intersects(shapely.box(*info["total_bounds"])):
            continue
        meta, _, shapes, columns = pyogrio.raw.read(path)
        columns = dict(zip(meta["fields"], columns))
        shapes = shapely.from_wkb(shapes)
        code = columns["enticodi"].astype(int)
        for k in np.flatnonzero(np.isin(code, WANTED[kind]) & shapely.intersects(area, shapes)):
            rows = found[kind, int(code[k])]
            for shape in getattr(shapes[k], "geoms", [shapes[k]]):
                rings = [shape.exterior, *shape.interiors] if shape.geom_type == "Polygon" else [shape]
                for j, ring in enumerate(rings):
                    rows["xyz"].append(shapely.get_coordinates(ring, include_z=True))
                    rows["of"].append((rows["count"], j))
            rows["count"] += 1
            if "atributo" in columns:
                rows["what"].append(str(columns["atributo"][k] or ""))
    for (kind, code), rows in found.items():
        extra = {"atributo": np.array(rows["what"])} if len(rows["what"]) == rows["count"] else {}
        start = np.r_[0, np.cumsum([len(p) for p in rows["xyz"]])]
        np.savez(folder / f"{kind}-{code}.npz", xyz=np.concatenate(rows["xyz"]), start=start, of=np.array(rows["of"]), **extra)
    (folder / "done").touch()
    return folder


class Lift:
    """How much higher the base map is than the terrain model, everywhere. From its spot heights on the ground."""

    CELL = 500

    def __init__(self, survey, folder):
        from scipy.ndimage import gaussian_filter, map_coordinates

        path = survey.cache / "canary-lift.npz"
        if not path.exists():
            p = Rows(folder / "p-5015.npz").xyz
            low, high = np.floor(p[:, :2].min(0) / 1000) * 1000, np.ceil(p[:, :2].max(0) / 1000) * 1000
            cols, rows = ((high - low) / 10).astype(int)
            z = survey.far_heights((*low, *high), (rows, cols))
            at = map_coordinates(z, [(high[1] - p[:, 1]) / 10 - 0.5, (p[:, 0] - low[0]) / 10 - 0.5], order=1, mode="nearest")
            shape = tuple(((high - low) / self.CELL).astype(int)[::-1])
            cell = np.floor((p[:, :2] - low) / self.CELL).astype(int)
            total, weight = np.zeros(shape), np.zeros(shape)
            for i in range(shape[0]):
                for j in range(shape[1]):
                    on = (np.abs(cell[:, 1] - i) <= 1) & (np.abs(cell[:, 0] - j) <= 1)
                    if on.sum() > 8:
                        total[i, j], weight[i, j] = np.median((p[:, 2] - at)[on]) * min(60, on.sum()), min(60, on.sum())
            even = gaussian_filter(total, 0.8) / np.maximum(gaussian_filter(weight, 0.8), 1e-9)
            wide = gaussian_filter(total, 6) / np.maximum(gaussian_filter(weight, 6), 1e-9)
            np.savez(path, grid=np.where(gaussian_filter(weight, 0.8) > 1, even, wide), low=low)
        with np.load(path) as f:
            self.grid, self.low = f["grid"], f["low"]

    def at(self, p):
        from scipy.ndimage import map_coordinates

        q = (np.asarray(p, float)[:, :2] - self.low) / self.CELL - 0.5
        return map_coordinates(self.grid, [q[:, 1], q[:, 0]], order=1, mode="nearest")


# -- houses


def cleaned(ring):
    """A ring without its last point, double points and points on a straight line at the same height."""
    p = ring[:-1] if np.allclose(ring[0, :2], ring[-1, :2]) else ring
    keep = np.linalg.norm(p[:, :2] - np.roll(p[:, :2], 1, 0), axis=1) > 0.12
    p = p[keep]
    if len(p) < 3:
        return p
    a, b = p[:, :2] - np.roll(p[:, :2], 1, 0), np.roll(p[:, :2], -1, 0) - p[:, :2]
    turn = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / np.maximum(1e-9, np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))
    level = np.maximum(np.abs(p[:, 2] - np.roll(p[:, 2], 1)), np.abs(p[:, 2] - np.roll(p[:, 2], -1))) < 0.4
    return p[(turn > 0.03) | ~level]


def blocks(ring, holes):
    """Cut a house with roofs at several heights into parts with one each. Returns [(polygon, height)].

    Every corner in the map has the height of the roof edge there. The outline is cut along the walls that meet in its
    inner corners. A part takes the height of its own corners, and equal neighbours are put together again.
    """
    import shapely
    from shapely.ops import polygonize, unary_union

    outline = shapely.Polygon(ring[:, :2], [h[:, :2] for h in holes])
    if not outline.is_valid:
        outline = outline.buffer(0)
        if outline.geom_type != "Polygon":
            outline = max(outline.geoms, key=lambda g: g.area)
    corners = np.vstack([ring, *holes])
    usual = float(np.median(corners[:, 2]))
    if outline.area < 3:
        return []
    if np.quantile(corners[:, 2], 0.95) - np.quantile(corners[:, 2], 0.05) < 0.9 or len(ring) > 60:
        return [(outline, usual)]
    cuts, sharp = [], []
    for p, side in ((ring, 1), *((h, -1) for h in holes)):
        q = p[:, :2]
        area = (q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1]).sum()
        a, b = q - np.roll(q, 1, 0), np.roll(q, -1, 0) - q
        inner = (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) * np.sign(area) * side < -1e-3
        sharp.append(~inner)
        for k in np.flatnonzero(inner):
            for way in (a[k], -b[k]):
                way = way / max(1e-9, np.linalg.norm(way))
                ray = shapely.LineString([q[k] + way * 0.02, q[k] + way * 60]).intersection(outline)
                first = min(getattr(ray, "geoms", [ray]), key=lambda g: g.distance(shapely.Point(q[k])), default=None)
                if first is not None and not first.is_empty and first.geom_type == "LineString":
                    cuts.append(shapely.LineString([q[k], first.coords[-1]]))
    sharp = np.concatenate(sharp)
    net = unary_union([shapely.set_precision(g, 0.02) for g in (outline.boundary, *cuts)])
    cells = [c for c in polygonize(net) if c.area > 0.3 and outline.contains(c.representative_point())]
    if len(cells) < 2:
        return [(outline, usual)]
    points = shapely.points(corners[:, :2])
    height, sure = np.zeros(len(cells)), np.zeros(len(cells))
    for i, c in enumerate(cells):
        near = shapely.distance(c, points) < 0.12
        weight = np.where(sharp, 1.0, 0.15)[near]
        if weight.sum() > 0.1:
            z = corners[near, 2]
            order = np.argsort(z)
            height[i], sure[i] = z[order][np.searchsorted(np.cumsum(weight[order]), weight.sum() / 2)], weight.sum()
    touch = np.zeros((len(cells), len(cells)))
    for i in range(len(cells)):
        for j in range(i):
            if cells[i].intersects(cells[j]):
                touch[i, j] = touch[j, i] = cells[i].intersection(cells[j]).length
    for _ in range(len(cells)):  # parts in the middle have no corner of their own
        open_ = np.flatnonzero(sure == 0)
        if not len(open_):
            break
        for i in open_:
            j = int(np.argmax(touch[i] * (sure > 0)))
            if touch[i, j] > 0 and sure[j] > 0:
                height[i], sure[i] = height[j], 0.1
    height[sure == 0] = usual
    group = list(range(len(cells)))
    for i, j in sorted(zip(*np.nonzero(touch > 0.5)), key=lambda t: abs(height[t[0]] - height[t[1]])):
        a, b = group[i], group[j]
        if a == b:
            continue
        mean = lambda g: np.average([height[k] for k in range(len(cells)) if group[k] == g], weights=[cells[k].area for k in range(len(cells)) if group[k] == g])  # noqa: E731,B023
        if abs(mean(a) - mean(b)) < 0.75:
            group = [a if g == b else g for g in group]
    out = []
    for g in sorted(set(group)):
        mine = [k for k in range(len(cells)) if group[k] == g]
        shape = unary_union([cells[k].buffer(0.02, join_style="mitre") for k in mine]).buffer(-0.02, join_style="mitre").simplify(0.05)
        z = float(np.average(height[mine], weights=[cells[k].area for k in mine]))
        out += [(s, z) for s in getattr(shape, "geoms", [shape]) if s.geom_type == "Polygon" and s.area > 1.5]
    return out or [(outline, usual)]


def triangles(shape):
    """A shape as triangles. Holes that touch the outline are more than the exact way can take."""
    import shapely

    ways = (
        lambda: shape, lambda: shapely.make_valid(shape), lambda: shapely.set_precision(shapely.make_valid(shape), 0.01),
        lambda: shape.buffer(-0.03, join_style="mitre"), lambda: shape.simplify(0.1).buffer(-0.08).buffer(0.05),
    )
    for way in ways:
        try:
            some = way()
            cut = [t for part in getattr(some, "geoms", [some]) if part.geom_type == "Polygon" and part.area > 0.01 for t in shapely.constrained_delaunay_triangles(part).geoms]
            return np.array([np.array(t.exterior.coords)[:3, :2] for t in cut]).reshape(-1, 3, 2)
        except shapely.errors.GEOSException:
            continue
    whole = shape.buffer(0)
    cut = [t for t in shapely.delaunay_triangles(whole).geoms if whole.contains(t.representative_point())]
    return np.array([np.array(t.exterior.coords)[:3, :2] for t in cut]).reshape(-1, 3, 2)


def standing(shape, foot, top, kind, roof=True, parapet=0.3):
    """A house in the builder's form: walls around a shape, and a flat roof a little below their top."""
    import shapely

    rings = [np.array(r.coords)[:-1] for r in (shapely.geometry.polygon.orient(shape).exterior, *shapely.geometry.polygon.orient(shape).interiors)]
    walls = []
    for r in rings:
        a, b = r, np.roll(r, -1, 0)
        low, high = (np.column_stack([v, np.full(len(v), z)]) for v, z in ((a, foot), (b, foot)))
        up_a, up_b = np.column_stack([a, np.full(len(a), top)]), np.column_stack([b, np.full(len(b), top)])
        walls += [np.stack([low, high, up_b], 1), np.stack([low, up_b, up_a], 1)]
    flat = triangles(shape)
    if not len(flat):
        return None
    turned = np.cross(np.pad(flat[:, 1] - flat[:, 0], ((0, 0), (0, 1))), np.pad(flat[:, 2] - flat[:, 0], ((0, 0), (0, 1))))[:, 2] < 0
    flat[turned] = flat[turned][:, ::-1]
    at = lambda z: np.dstack([flat, np.full(flat.shape[:2], z)])  # noqa: E731
    return {"kind": kind, "walls": np.concatenate(walls), "floor": at(foot), "roofs": [at(top - (parapet if roof else 1.2))] if roof else []}


def homes(survey, line, base, lift):
    """All buildings near the course: those of the base map, and newer ones from OpenStreetMap."""
    import shapely
    from scipy.ndimage import map_coordinates

    from scipy.spatial import cKDTree

    out = []
    road = cKDTree(line[::10])

    def ground(p):
        """Lowest and highest ground under some points."""
        e, n = np.floor(p.mean(0) / 1000).astype(int)
        box = np.r_[np.floor(p.min(0)) - 2, np.ceil(p.max(0)) + 2]
        z = survey.bare(*box)
        at = map_coordinates(z, [(box[3] - p[:, 1]) * 2 - 0.5, (p[:, 0] - box[0]) * 2 - 0.5], order=1, mode="nearest")
        return float(at.min()), float(at.max()), float(at.mean())

    def add(shape, top, kind, least, most, roof=True, parapet=0.3, tags=None):
        p = np.array(shape.exterior.coords)[:, :2]
        low, high, middle = ground(p)
        top = float(np.clip(top, max(middle + least, high + least * 0.7), middle + most))
        house = standing(shape, low - 0.6, top, kind, roof, parapet)
        if house:
            house["tags"] = tags or {}
            out.append(house)

    kinds = {  # code: name, height at least and at most, whether it has a roof, parapet
        5446: ("canary", 2.6, 45, True, 0.3), 5448: ("canary church", 3.2, 20, True, 0.35), 5486: ("canary", 2.6, 30, True, 0.1),
        5455: ("shed", 1.9, 6, True, 0.0), 5453: ("shed", 2.2, 6, True, 0.0), 5452: ("greenhouse", 2.2, 5, True, 0.0),
        5451: ("hall", 3.5, 16, True, 0.4), 5487: ("ruin", 0.8, 5, False, 0), 5460: ("tank", 0.8, 6, True, 0.05),
        5458: ("tank", 0.8, 6, True, 0.05), 5459: ("tank", 1.5, 14, True, 0.05), 5471: ("canary", 0.8, 9, True, 0.1),
        5489: ("canary", 2.4, 30, True, 0.3), 5478: ("wall", 0.5, 5, True, 0.0),
    }
    shapes = []
    for code, (kind, least, most, roof, parapet) in kinds.items():
        path = base / f"a-{code}.npz"
        if not path.exists():
            continue
        rows = Rows(path)
        first = np.flatnonzero(rows.of[:, 1] == 0)
        for a, b in zip(first, np.r_[first[1:], len(rows.of)]):
            rings = [cleaned(rows.part(k)) for k in range(a, b)]
            rings = [r for r in rings if len(r) > 2]
            if not rings or road.query(rings[0][:, :2])[0].min() > HOMES or kind == "tank" and shapely.Polygon(rings[0][:, :2]).area < 6:
                continue
            rings = [r - np.column_stack([r[:, 0] * 0, r[:, 0] * 0, lift.at(r)]) for r in rings]
            shapes.append(shapely.Polygon(rings[0][:, :2]).buffer(0))
            for shape, top in blocks(rings[0], rings[1:]) if kind.startswith("canary") else [(shapes[-1], float(np.median(rings[0][:, 2])))]:
                for s in getattr(shape, "geoms", [shape]):
                    if s.area > 1:
                        add(s, top, kind, least, most, roof, parapet)
    known = shapely.STRtree(shapes)
    fresh = 0
    import osm

    for number, tags, p in osm.load(survey.cache, "lanzarote"):
        if tags.get("building", "no") == "no" or len(p) < 4 or tags.get("layer", "0").startswith("-"):
            continue
        shape = shapely.Polygon(p[:, :2]).buffer(0)
        if shape.geom_type != "Polygon" or shape.area < 8 or road.query(p[:, :2])[0].min() > HOMES:
            continue
        shared = sum(shapes[k].intersection(shape).area for k in known.query(shape, predicate="intersects"))
        if shared > 0.25 * shape.area:
            continue
        use = tags["building"]
        try:
            tall = float(tags.get("height", "").split()[0])
        except (ValueError, IndexError):
            tall = 0
        if not 2 < tall < 60:
            tall = 3.0 if shape.area < 70 or use in ("garage", "shed", "roof", "hut") else 7.5 if use in ("industrial", "warehouse", "retail", "supermarket") else 6.6 if use in ("apartments", "hotel", "residential") or number % 3 == 0 else 3.6
        middle = ground(np.array(shape.exterior.coords)[:, :2])[2]
        add(shape.simplify(0.1), middle + tall, "shed" if use in ("roof", "shed", "hut", "greenhouse") else "canary", 2.3, 60, tags=tags)
        fresh += 1
    print("houses", len(shapes), "in the base map,", len(out), "blocks with", fresh, "newer ones", flush=True)
    return out


# -- roads and wires in the form of swissTLM3D

WAYS = {
    "motorway": ("Autobahn", 5.5), "trunk": ("Autostrasse", 4.6), "motorway_link": ("Ausfahrt", 3.0), "trunk_link": ("Ausfahrt", 3.0),
    "primary": ("10m Strasse", 5.3), "secondary": ("8m Strasse", 4.5), "tertiary": ("8m Strasse", 4.5), "primary_link": ("6m Strasse", 3.4),
    "secondary_link": ("6m Strasse", 3.4), "tertiary_link": ("6m Strasse", 3.4), "unclassified": ("6m Strasse", 3.4), "residential": ("6m Strasse", 3.4),
    "living_street": ("6m Strasse", 3.4), "service": ("4m Strasse", 2.7), "track": ("3m Strasse", 1.8), "cycleway": ("2m Weg", 1.1),
    "pedestrian": ("4m Strasse", 2.7), "footway": ("2m Weg", 1.1), "path": ("1m Weg", 0.6), "steps": ("2m Weg", 1.1),
}


def layers(survey, course, line, base, lift):
    """Write the layers of swissTLM3D that the builder reads, with what these maps know."""
    import osm

    done = survey.cache / f"tlm-{course}-STRASSE.json.gz"
    if done.exists():
        return
    from scipy.ndimage import map_coordinates
    from scipy.spatial import cKDTree

    tree = cKDTree(line)
    km = np.floor(line / 1000).astype(int)
    low, high = (km.min(0) - 3) * 1000, (km.max(0) + 4) * 1000
    cols, rows = ((high - low) / 10).astype(int)
    grid = survey.far_heights((*low, *high), (rows, cols))
    ground = lambda p: map_coordinates(grid, [(high[1] - p[:, 1]) / 10 - 0.5, (p[:, 0] - low[0]) / 10 - 0.5], order=1, mode="nearest")  # noqa: E731
    write = lambda name, rows_: gzip.open(survey.cache / f"tlm-{course}-{name}.json.gz", "wt").write(json.dumps(rows_, separators=(",", ":")))  # noqa: E731
    ways, wires, marks = [], [], []
    for _, tags, p in osm.load(survey.cache, course):
        name = tags.get("highway")
        if name in WAYS and len(p) > 1 and tags.get("area") != "yes":
            kind, _ = WAYS[name]
            info = {"OBJEKTART": kind, "STUFE": tags.get("layer", "0"), "BELAGSART": "Natur" if tags.get("surface") in ("gravel", "unpaved", "ground", "dirt", "compacted", "sand", "fine_gravel") or name == "track" and not tags.get("surface") else "Hart"}
            if tags.get("bridge", "no") != "no":
                info["KUNSTBAUTE"] = "Bruecke"
            elif tags.get("tunnel", "no") != "no":
                info["STUFE"] = "-1"
            z = ground(p[:, :2])
            if "KUNSTBAUTE" in info:  # from one end to the other
                d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1))]
                z = np.interp(d, [0, max(d[-1], 1e-6)], z[[0, -1]])
            ways.append([info, [np.round(np.column_stack([p[:, :2], z]), 2).tolist()]])
    # Wires hang from towers of steel, or from poles of wood and concrete.
    towers = cKDTree(Rows(base / "p-5284.npz").xyz[:, :2])
    for code, kind, tall in ((5281, "Stromleitung", None), (5292, "Telefonleitung", 6.5)):
        rows_ = Rows(base / f"l-{code}.npz")
        for k in range(len(rows_.start) - 1):
            p = rows_.part(k)[:, :2]
            if len(p) < 2 or tree.query(p)[0].min() > 1400:
                continue
            high_ = np.where(towers.query(p)[0] < 6, 16.0, 9.0) if tall is None else np.full(len(p), tall)
            wires.append([{"OBJEKTART": kind}, [np.round(np.column_stack([p, ground(p) + high_]), 2).tolist()]])
    turbines = Rows(base / "a-5466.npz")
    for k in range(len(turbines.start) - 1):
        p = turbines.part(k)[:, :2].mean(0)
        marks.append([{"OBJEKTART": "Windturbine"}, [[[*np.round(p, 2).tolist(), float(ground(p[None])[0]) + 46]]]])
    for p in Rows(base / "p-5288.npz").xyz:
        marks.append([{"OBJEKTART": "Antenne klein"}, [[[*np.round(p[:2], 2).tolist(), float(ground(p[None, :2])[0]) + 18]]]])
    write("LEITUNG", wires)
    write("VERSORGUNGSBAUTE_PKT", marks)
    write("STRASSE", ways)
    print("maps", len(ways), "ways", len(wires), "wires", len(marks), "marks", flush=True)
