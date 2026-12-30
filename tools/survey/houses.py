"""Every house near a course, from swissBUILDINGS3D 3.0: measured walls and roofs with their overhangs.

The model comes in sheets of about 4 x 3 km. Walls are joined to whole faces here, so that the app can lay out
storeys and windows on them. Colours of roofs come from the aerial photo. No survey knows what a wall looks like, so
its material and colour follow from what the house is and where it stands.
"""

import colorsys
import pickle
import struct
from pathlib import Path

import numpy as np

import sources

PRODUCT = "ch.swisstopo.swissbuildings3d_3_0"
NEAR = 1000  # metres from the road
SKIP = ("Gebaeude unsichtbar", "Unterirdisches Gebaeude")
PLAIN, PLASTER, SHUTTERS, CHALET, MODERN, CHURCH, SHED, STONE, WALL, INDUSTRY = range(10)  # how the walls look
CUBE, TOWN = 16, 17  # a white house of the Canary Islands with a flat roof, a town house. 10 to 15 are roofs and other parts in the app


def sheets(survey, line):
    """{sheet number: address} of the newest edition of every sheet near a line."""
    lon, lat = survey.degrees(*np.asarray(line).T)
    found = {}
    margin = (NEAR / 76000, NEAR / 111000)
    for k in range(0, len(lon), 40):
        a, b = lon[k : k + 41], lat[k : k + 41]
        box = min(a) - margin[0], min(b) - margin[1], max(a) + margin[0], max(b) + margin[1]
        url = f"{sources.STAC}{PRODUCT}/items?limit=100&bbox=" + ",".join(f"{v:.5f}" for v in box)
        while url:
            page = sources.fetch(url).json()
            for item in page["features"]:
                code = item["id"].split("_")[-1]
                x0, y0, x1, y1 = item["bbox"]
                close = ((a > x0 - margin[0]) & (a < x1 + margin[0]) & (b > y0 - margin[1]) & (b < y1 + margin[1])).any()
                for name, asset in item["assets"].items():
                    if "-" in code and close and name.endswith(".gdb.zip") and asset["href"] > found.get(code, ""):
                        found[code] = asset["href"]
            url = next((k["href"] for k in page["links"] if k["rel"] == "next"), None)
    return found


def rings(wkb):
    """The triangles of a surface, n x 3 x 3. The model stores them in a form that common readers refuse."""
    out = []

    def read(at):
        order = "<" if wkb[at] == 1 else ">"
        kind = struct.unpack_from(order + "I", wkb, at + 1)[0]
        count = struct.unpack_from(order + "I", wkb, at + 5)[0]
        at += 9
        if (kind & 0x0FFFFFFF) % 1000 in (3, 17):
            for k in range(count):
                n = struct.unpack_from(order + "I", wkb, at)[0]
                points = np.frombuffer(wkb, order + "f8", 3 * n, at + 4).reshape(n, 3)
                at += 4 + 24 * n
                if k == 0 and n >= 4:
                    out.extend(np.array([points[0], points[i], points[i + 1]]) for i in range(1, n - 2))
            return at
        for _ in range(count):
            at = read(at)
        return at

    read(0)
    return np.array(out).reshape(-1, 3, 3)


def read(path):
    """The parts of one sheet, put together by house."""
    import pyogrio

    units, loose = {}, []
    for layer, part in (("Wall", "walls"), ("Floor", "floor"), ("Roof_solid", "roofs")):
        for key in ("GEBAEUDEEINHEIT", "UUID"):  # the first editions did not say which house a roof belongs to
            query = f"SELECT {key}, OBJEKTART, CAST(shape AS GEOMETRY(MULTIPOLYGONZ)) FROM {layer}"
            try:
                _, _, shapes, (unit, kind) = pyogrio.raw.read(f"/vsizip/{path}", sql=query)
                break
            except pyogrio.errors.DataLayerError:
                continue
        for shape, u, k in zip(shapes, unit, kind):
            if shape is None or k in SKIP:
                continue
            triangles = rings(bytes(shape))
            if not len(triangles):
                continue
            if part == "roofs" and key == "UUID" and (u not in units or not over(triangles, units[u])):
                loose.append((triangles, k))
                continue
            units.setdefault(u, {"kind": k, "walls": [], "floor": [], "roofs": []})[part].append(triangles)
    if loose:
        from shapely import STRtree

        names = [u for u, h in units.items() if h["floor"]]
        areas = [outline(np.concatenate(units[u]["floor"])) for u in names]
        tree = STRtree(areas)
        for n, (triangles, k) in enumerate(loose):
            here = outline(triangles)
            best = max(tree.query(here), key=lambda i: areas[i].intersection(here).area, default=None)
            if best is not None and areas[best].intersection(here).area > 0.4 * min(here.area, areas[best].area):
                units[names[best]]["roofs"].append(triangles)
            else:
                units[f"roof {n}"] = {"kind": k, "walls": [], "floor": [], "roofs": [triangles]}
    for u in list(units):
        some = split(units[u])
        if len(some) > 1:
            del units[u]
            units.update({f"{u} {k}": h for k, h in enumerate(some)})
    return units


def split(house):
    """Two houses far from each other can share one number. Returns them as houses of their own."""
    from scipy.cluster.hierarchy import fcluster, linkage

    rows = [(part, t) for part in ("walls", "floor", "roofs") for some in house[part] for t in some]
    middle = np.array([t[:, :2].mean(0) for _, t in rows])
    if not len(middle) or np.ptp(middle, axis=0).max() < 250:
        return [house]
    grid, of = np.unique(np.floor(middle / 10), axis=0, return_inverse=True)
    label = fcluster(linkage(grid * 10, "single"), 80, "distance")[of.ravel()] if len(grid) > 1 else np.ones(len(rows))
    out = []
    for k in np.unique(label):
        mine = [rows[i] for i in np.flatnonzero(label == k)]
        pick = lambda part: [np.array([t for p, t in mine if p == part])] if any(p == part for p, _ in mine) else []  # noqa: E731,B023
        out.append({**house, "walls": pick("walls"), "floor": pick("floor"), "roofs": pick("roofs")})
    return out


def outline(triangles):
    """The ground below some triangles as one shape."""
    import shapely

    flat = triangles[..., :2]
    a, b = flat[:, 1] - flat[:, 0], flat[:, 2] - flat[:, 0]
    flat = flat[np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) > 0.002]
    return shapely.union_all(shapely.polygons(flat).tolist(), grid_size=0.01) if len(flat) else shapely.Polygon()


def over(roof, house):
    """Whether a roof lies above a house. In one sheet the roofs carry the numbers of other houses."""
    parts = house["floor"] + house["walls"]
    if not parts:
        return False
    own = np.concatenate(parts)[..., :2].reshape(-1, 2)
    flat = roof[..., :2].reshape(-1, 2)
    shared = np.minimum(own.max(0), flat.max(0)) - np.maximum(own.min(0), flat.min(0))
    return bool((shared > 0).all() and shared.prod() > 0.4 * min(np.ptp(own, axis=0).prod(), np.ptp(flat, axis=0).prod()))


def load(survey, line):
    """[{kind, roofs: [triangles], walls: triangles, floor: triangles}] for one course, read once and then kept."""
    folder = survey.cache / "houses"
    folder.mkdir(exist_ok=True)
    out = []
    for code, url in sorted(sheets(survey, line).items()):
        kept = folder / (Path(url).name.removesuffix(".gdb.zip") + ".pickle")
        if not kept.exists():
            path = kept.with_suffix(".gdb.zip")
            path.write_bytes(sources.fetch(url).content)
            units = read(path)
            for house in units.values():
                for part in ("walls", "floor"):
                    house[part] = np.concatenate(house[part]) if house[part] else np.zeros((0, 3, 3))
            kept.write_bytes(pickle.dumps(list(units.values())))
            path.unlink()
            print("houses", code, len(units), flush=True)
        out += pickle.loads(kept.read_bytes())
    # The model's corners run clockwise when seen from outside. Here and in the app they run the other way.
    turned = lambda triangles: triangles[:, ::-1]  # noqa: E731
    return [{**h, "walls": turned(h["walls"]), "floor": turned(h["floor"]), "roofs": [turned(r) for r in h["roofs"]]} for h in out]


def faces(triangles):
    """Join wall triangles that lie in one plane and touch. Returns lists of triangle numbers."""
    normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    size = np.linalg.norm(normal, axis=1)
    normal /= np.maximum(size, 1e-9)[:, None]
    parent = list(range(len(triangles)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen = {}
    corners = np.rint(triangles * 100).astype(np.int64)
    for i in range(len(triangles)):
        if size[i] < 1e-4:
            continue
        for k in range(3):
            a, b = tuple(corners[i, k]), tuple(corners[i, (k + 1) % 3])
            key = (min(a, b), max(a, b))
            for j in seen.get(key, ()):
                if normal[i] @ normal[j] > 0.9985:
                    parent[root(i)] = root(j)
            seen.setdefault(key, []).append(i)
    groups = {}
    for i in range(len(triangles)):
        if size[i] >= 1e-4:
            groups.setdefault(root(i), []).append(i)
    return [(g, normal[g].T @ size[g] / size[g].sum()) for g in groups.values()]


OPEN = ("Offenes Gebaeude", "Flugdach")  # halls without walls, shelters and canopies


def below(roofs, x, y):
    """Height of the underside of a roof at some places. NaN where there is none."""
    a, b, c = roofs[:, 0], roofs[:, 1], roofs[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    fair = np.abs(area) > 0.002
    a, b, c, area = a[fair], b[fair], c[fair], area[fair]
    out = np.full(len(x), np.nan)
    for i, (u, v) in enumerate(zip(x, y)):
        s = ((u - a[:, 0]) * (c[:, 1] - a[:, 1]) - (v - a[:, 1]) * (c[:, 0] - a[:, 0])) / area
        t = ((b[:, 0] - a[:, 0]) * (v - a[:, 1]) - (b[:, 1] - a[:, 1]) * (u - a[:, 0])) / area
        here = (s >= -0.001) & (t >= -0.001) & (s + t <= 1.001)
        if here.any():
            out[i] = (a[here, 2] + s[here] * (b[here, 2] - a[here, 2]) + t[here] * (c[here, 2] - a[here, 2])).min()
    return out


def bearing(house, ground, free=None):
    """What carries a roof that the model has without walls: whole walls for a house, posts for a canopy.

    ground(x, y): height of the ground. free(x, y): where a post may stand. Returns triangles like the walls of the model.
    """
    import shapely

    roofs = np.concatenate(house["roofs"])
    canopy = house["kind"] in OPEN
    area = outline(roofs).buffer(0.03).buffer(-0.03)
    out = []
    for part in getattr(area, "geoms", [area]):
        if part.is_empty or part.area < 4:
            continue
        inset = 0.35 if canopy else min(0.45, 0.04 * np.sqrt(part.area))
        inner = part.buffer(-inset, join_style="mitre").simplify(0.12)
        for shape in getattr(inner, "geoms", [inner]):
            if shape.is_empty or shape.area < 2:
                continue
            shape = shapely.geometry.polygon.orient(shape, 1.0)
            for ring in [shape.exterior, *shape.interiors]:
                corners = np.array(ring.coords)[:, :2]
                out += posts(roofs, corners, ground, free, part.area) if canopy else walls_below(roofs, corners, ground)
    return np.array(out).reshape(-1, 3, 3)


def walls_below(roofs, corners, ground):
    out = []
    for p, q in zip(corners[:-1], corners[1:]):
        long = np.hypot(*(q - p))
        if long < 0.15:
            continue
        t = np.linspace(0, 1, max(2, int(long / 0.5) + 1))
        x, y = (p[:, None] + (q - p)[:, None] * np.clip(t, 0.02 / long, 1 - 0.02 / long))
        top = below(roofs, x, y)
        known = np.isfinite(top)
        if not known.any():
            continue
        top = np.interp(t, t[known], top[known]) + 0.06
        # Only the places where the edge of the roof bends.
        kept, stack = {0, len(t) - 1}, [(0, len(t) - 1)]
        while stack:
            a, b = stack.pop()
            if b - a < 2:
                continue
            line = np.interp(t[a : b + 1], [t[a], t[b]], [top[a], top[b]])
            k = int(np.argmax(np.abs(top[a : b + 1] - line)))
            if abs(top[a + k] - line[k]) > 0.08:
                kept.add(a + k)
                stack += [(a, a + k), (a + k, b)]
        k = sorted(kept)
        x, y = p[:, None] + (q - p)[:, None] * t[k]
        foot = np.minimum(ground(x, y) - 0.3, top[k] - 0.05)
        low, high = np.column_stack([x, y, foot]), np.column_stack([x, y, top[k]])
        for i in range(len(k) - 1):
            out += [[low[i], low[i + 1], high[i + 1]], [low[i], high[i + 1], high[i]]]
    return out


def posts(roofs, corners, ground, free, area):
    """Upright posts at the corners and along the edges."""
    apart = 5.2 if area < 400 else 8.0
    places = []
    for p, q in zip(corners[:-1], corners[1:]):
        long = np.hypot(*(q - p))
        for t in np.arange(0, 1 - 1e-6, 1 / max(1, round(long / apart))):
            spot = p + (q - p) * t
            if all(np.hypot(*(spot - o)) > 1.6 for o in places):
                places.append(spot)
    if not places:
        return []
    x, y = np.array(places).T
    top, foot = below(roofs, x, y), ground(x, y)
    fine = np.isfinite(top) & (top - foot > 1.4)
    if free is not None:
        fine &= free(x, y)
    out = []
    for u, v, high, low in zip(x[fine], y[fine], top[fine] + 0.05, foot[fine] - 0.2):
        e = 0.07 if high - low < 3.5 else 0.11 if high - low < 7 else 0.2
        square = np.array([[-e, -e], [e, -e], [e, e], [-e, e]]) + (u, v)
        for a, b in zip(square, np.roll(square, -1, 0)):
            out += [[[*a, low], [*b, low], [*b, high]], [[*a, low], [*b, high], [*a, high]]]
    return out


def reaching(house, ground, free=None):
    """Posts below the corners of a roof that reaches far out beyond the walls. The model leaves them out."""
    import shapely

    if not house["roofs"] or not len(house["floor"]):
        return np.zeros((0, 3, 3))
    roofs = np.concatenate(house["roofs"])
    area, base = outline(roofs).buffer(0.03).buffer(-0.03), outline(house["floor"])
    if base.is_empty or area.difference(base.buffer(2.6)).area < 5:
        return np.zeros((0, 3, 3))
    wide = shapely.buffer(base, 2.3)
    shapely.prepare(wide)
    clear = lambda x, y: ~shapely.contains_xy(wide, x, y) & (below(roofs, x, y) - ground(x, y) < 7.5) & (free(x, y) if free else True)  # noqa: E731
    out = []
    for part in getattr(area, "geoms", [area]):
        inner = part.buffer(-0.4, join_style="mitre").simplify(0.12)
        for shape in getattr(inner, "geoms", [inner]):
            if not shape.is_empty and shape.area > 4:
                shape = shapely.geometry.polygon.orient(shape, 1.0)
                out += posts(roofs, np.array(shape.exterior.coords)[:, :2], ground, clear, part.area)
    return np.array(out).reshape(-1, 3, 3)


def footprint(house):
    """The ground a house covers, as triangles (n x 3 x 2)."""
    flat = house["floor"] if len(house["floor"]) else np.concatenate(house["roofs"] or [np.zeros((0, 3, 3))])
    return flat[..., :2]


# Colours of walls, in display RGB: what one sees most in Swiss towns, villages and on the alps.
PLASTERS = {
    "lake": ["efe6d2", "e8dcc0", "f3eee2", "e2cfae", "ddd6c6", "eedfbe", "d9c2a0", "f1ece4", "e7d8c4", "cfc8bb", "e4c9a8", "f4f1ea"],
    "land": ["f0ebdf", "eae2d0", "f4f2ec", "dfd8c9", "ece4d8", "e5d9c3", "f2efe8", "d8d2c6", "e9dfcf", "f0e8d6"],
    "jura": ["f0ebdf", "eae2d0", "f4f2ec", "dfd8c9", "e8dcc0", "e5d9c3", "f2efe8", "d8d2c6", "ddd6c6", "f0e8d6"],
    "canary": ["fbfaf6", "f8f6f0", "f9f8f3", "f5f2ea", "f3efe5", "fbf9f4", "f7f4ec", "f1ece0", "faf7f1", "ecdfc4"],
    "town": ["ece2c9", "e6d8b8", "dccfb2", "f0e9d8", "d8c9a8", "e9dcc6", "cfc4ac", "efe4cf", "e3cdb0", "d9d3c4", "f2ede0", "d5c6b0"],
    "south": ["e9dcc3", "e6d3ae", "efe7d8", "d9bfa0", "e2c6a4", "d8cbb8", "e9d9bd", "cfc3b2", "e0b998", "efe9dd"],
}
WOODS = ["6b4a33", "7a5438", "5a3d2b", "8a6345", "4d3728", "755845", "6a5140", "86674d"]
STONES = ["8f897d", "9a9285", "858075", "a39a8a", "7e7a72"]
WOODWORK = ["2f5d46", "37684c", "2b5540", "3f7253", "6b4a33", "7a5538", "5b3f2c", "2f5f86", "3a6d94", "f2f1ec", "8a6a48"]  # on Lanzarote
SHUTTER = ["2f4a3a", "3c5a48", "5b3527", "6d3a2a", "4b5a66", "7c8a86", "33475a", "8b8f8a", "4a3a2c", "6a7f74", "a03a2e", "dcd8cc"]


def rgb(code):
    return [int(code[i : i + 2], 16) for i in (0, 2, 4)]


def era(year, rng):
    """0: before 1919, 1: to 1945, 2: to 1970, 3: to 2000, 4: newer. A guess where the register does not say."""
    if not year:
        return int(rng.choice(5, p=[0.3, 0.12, 0.24, 0.24, 0.1]))
    return sum(year >= y for y in (1919, 1946, 1971, 2001))


# Houses that riders know, with their look after photos: east, north, style, wall, shutters or awnings, age.
KNOWN = (
    (2560708, 1140446, STONE, "cbb994", "6d3a2a", 0),  # Château de Chillon
    (2559161, 1143138, TOWN, "f1e2bd", "e8b92e", 0),  # Montreux Palace with its yellow awnings
    (2559349, 1142461, PLAIN, "7d827f", "7d827f", 0),  # the covered market of Montreux, a roof on iron columns
    (2553619, 1146300, MODERN, "b9c2c0", "8b8f8a", 4),  # the seat of Nestlé, glass and aluminium
    (2549280, 1147390, SHUTTERS, "c8b08c", "7a3b2c", 0),  # Château de Glérolles
    (2537738, 1150924, TOWN, "d8cdb8", "8c3b2e", 0),  # Château d'Ouchy
    (2537950, 1151054, TOWN, "f0e6cf", "e3d9c0", 0),  # Beau-Rivage Palace
    (2576844, 1214755, SHUTTERS, "ece4d0", "6d3a2a", 0),  # Hof, Ligerz
    (2570182, 1219626, PLASTER, "ebe6da", "5b3f2c", 9),  # Hôtel de Chasseral, white below dark boards
    (2654685, 1170134, TOWN, "f3f0e6", "4c9499", 0),  # Hotel Rosenlaui
    (2654666, 1170118, SHUTTERS, "f0ebe0", "8c2a24", 0),  # its older wing
    (2654687, 1170112, PLASTER, "ddd5a8", "5f7f35", 1),
    (2653189, 1169634, CHALET, "d3b283", "c22a1e", 2),  # Chalet-Hotel Schwarzwaldalp
    (2653195, 1169728, SHED, "5a4a3c", "4a3a2c", 0),  # the old saw mill there
    (2654853, 1169924, CHALET, "6b4a33", "6d3a2a", 1),  # at the glacier gorge
    (2650783, 1167363, CHALET, "7e7b82", "7a2c24", 3),  # Berghotel Grosse Scheidegg, grey shingles
    (2686550, 1156642, SHUTTERS, "d4957f", "5a3a2c", 1),  # Albergo San Gottardo
    (2686505, 1156608, SHUTTERS, "c9a28c", "5a3a2c", 1),  # the museum on the pass
    (2686552, 1156664, PLASTER, "ad9a86", "4a3a2c", 0),
    (2686599, 1156633, PLASTER, "a8927d", "5a4a3c", 0),  # the old hospice under its roof of lead
)
BOARDS = 8  # added to the age: the gable is clad with boards


def known(house):
    """The row of a house that riders know, or None."""
    east, north = footprint(house).reshape(-1, 2).mean(0)
    return next((row for row in KNOWN if abs(row[0] - east) < 2 and abs(row[1] - north) < 2), None)


def dress(house, tags, region, altitude, rng):
    """Style, wall colour, colour of the shutters and age, from what is known about a house."""
    row = known(house)
    if row:
        return row[2], rgb(row[3]), rgb(row[4]), row[5]
    style, wall, shutter, age = usual(house, tags, region, altitude, rng)
    # In the country the upper part of many a gable is boarded, above all in the Jura.
    boarded = {"jura": 0.42, "land": 0.26, "lake": 0.10}.get(region, 0) * (0.3 if age > 2 else 1)
    if style in (SHUTTERS, PLASTER) and rng.random() < boarded:
        age |= BOARDS
    return style, wall, shutter, age


def usual(house, tags, region, altitude, rng):
    import register as reg

    a, b = np.diff(footprint(house), axis=1).transpose(1, 0, 2)
    area = float(np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum() / 2) if len(house["floor"]) else 0
    walls = house["walls"]
    tall = float(np.ptp(walls[..., 2])) if len(walls) else 3.0
    tags = tags or {}
    kind, use = house["kind"], tags.get("building", "")
    purpose, year, storeys = house.get("known", (0, 0, 0))
    age = era(year, rng)
    pick = lambda options: rgb(options[int(rng.integers(len(options)))])  # noqa: E731
    shutter = pick(SHUTTER)
    plaster = pick(PLASTERS[region])
    if region == "canary":
        # Nearly everything there is white, with green woodwork inland and blue or brown at the coast.
        shutter = rgb(WOODWORK[int(rng.integers(len(WOODWORK)))])
        if kind == "canary church" or use in ("church", "chapel"):
            return CHURCH, rgb("faf8f2"), rgb("5b3f2c"), age
        if kind in ("ruin", "wall"):
            return (STONE if kind == "ruin" else WALL), pick(["5f5850", "6b635a", "766c60"]), shutter, age
        if kind in ("tank", "greenhouse"):
            return PLAIN, pick(["d9d6cd", "e6e3da", "c8c4ba"]), shutter, age
        if kind == "hall" or use in ("industrial", "warehouse", "retail", "supermarket", "hangar", "commercial"):
            return (INDUSTRY if area > 500 else MODERN), pick(["eceae4", "dcd9d0", "f4f2ec", "cfd2d2"]), shutter, age
        if kind == "shed":
            return PLAIN, plaster if rng.random() < 0.6 else pick(["8f8a82", "a7a198", "c9c3b7"]), shutter, age
        return (MODERN if tall > 10.5 or area > 900 else CUBE), plaster, shutter, age
    if kind in OPEN and not len(house["floor"]):
        return PLAIN, pick(["8a8d8e", "6b5a48", "a5a7a5", "7d6a55", "5f6466", "74614c"]), shutter, age
    if kind in ("Kapelle", "Sakrales Gebaeude", "Sakraler Turm") or use in ("church", "chapel", "cathedral") or purpose == reg.CHURCH and tall > 7:
        return CHURCH, rgb("ece5d6"), shutter, age
    if kind == "Mauer gross":
        return WALL, rgb("a39d92"), shutter, age
    if kind in ("Lagertank", "Hochkamin", "Kuehlturm", "Lueftungsschacht"):
        return PLAIN, rgb("b9b8b2"), shutter, age
    lived = purpose in (reg.ONE, reg.TWO, reg.FLATS, reg.HOME)
    if tags.get("historic") in ("castle", "city_gate", "tower", "ruins", "fort", "monument", "city_wall"):
        if tags["historic"] == "castle" and year > 1700 and year != 1890:  # a country house more than a castle
            return TOWN if tall > 10 else SHUTTERS, pick(PLASTERS["town"]), shutter, age
        return STONE, pick(["b3a78f", "aea38d", "b9ad95"]), shutter, 0
    if 0 < year < 1800 and kind == "Turm" or 0 < year < 1700 and area > 200 and not lived and altitude < 1000:
        return STONE, pick(["b3a78f", "aea38d", "b9ad95"]), shutter, 0
    works = purpose in (reg.WORKS, reg.STORE) or not purpose and use in ("industrial", "warehouse", "supermarket", "hangar")
    hall = purpose in (reg.SPORT, reg.SHOP) or not purpose and use in ("retail", "commercial", "sports_hall")
    if works and 0 < year < 1900 and altitude > 900 and area < 400:
        return SHED, pick(WOODS), shutter, age  # old saw mills and forges
    if use == "service" and area > 45 and not lived:
        return PLAIN, rgb("b5b1a6"), shutter, age
    if works or hall and age > 1 and area > 600 and tall < 14 or not purpose and area > 1400 and tall < 10:
        return INDUSTRY if area > 350 else MODERN, pick(["c9cbca", "d8d6cf", "b7bcbf", "e3e0d8", "a9afb1"]), shutter, max(age, 2)
    barn = purpose in (reg.FARM, reg.STABLE, reg.BARN) or use in ("barn", "farm_auxiliary", "stable", "cowshed", "shed", "hut", "cabin", "sty")
    barn |= not purpose and not use and tall < 7 and altitude > 1500 and area < 260
    garage = purpose == reg.GARAGE and area < 160 or not purpose and use in ("garage", "garages", "carport")
    small = area < 45 and not lived or not purpose and use in ("roof", "greenhouse", "service")
    if garage:
        return PLAIN, plaster, shutter, age
    if small and tall > 8 and not barn and use not in ("roof", "greenhouse"):  # narrow and high: a tower
        return (STONE, pick(["b3a78f", "aea38d", "b9ad95"]), shutter, 0) if 0 < year < 1900 else (PLASTER, plaster, shutter, age)
    if small and altitude < 1000 and not barn:
        wooden = rng.random() < 0.4
        return (SHED if wooden else PLAIN), pick(WOODS) if wooden else plaster, shutter, age
    if altitude > 1750:
        if (area > 130 and tall > 6.5 or lived or purpose in (reg.HOTEL, reg.LODGE, reg.INN)) and not barn:  # inns and hospices on the passes
            return (SHUTTERS if age < 3 else PLASTER), pick(["ece7db", "e3ddcf", "dcd6c8", "f0ece2", "d6cfc0"]), shutter, age
        return (STONE if rng.random() < 0.6 else SHED), pick(STONES), shutter, age
    if barn or small:
        return SHED, pick(WOODS), shutter, age
    grand = purpose in (reg.HOTEL, reg.SCHOOL, reg.OFFICE, reg.CULTURE, reg.MUSEUM, reg.CLINIC, reg.INN, reg.STATION, reg.SHOP) or tags.get("tourism") == "hotel"
    grand |= use in ("hotel", "school", "office", "hospital", "university", "train_station", "government", "civic", "college")
    many = storeys > 3 or not storeys and tall > 14
    wooden = {"land": 0.12, "jura": 0.05, "lake": 0.02, "south": 0.10}[region] + np.clip((altitude - 560) / 420, 0, 0.12 if region == "jura" else 0.72) * (1.0 if age != 1 else 0.7)
    if not many and area < 700 and not (grand and area > 350) and rng.random() < wooden:
        return CHALET, pick(WOODS), shutter, age
    if age < 2 and (many or grand and tall > 8.5):
        return TOWN, pick(PLASTERS["town"]), shutter, age
    if age == 4 or age == 3 and (many or rng.random() < 0.3) or age == 2 and many and rng.random() < 0.6 or area > 1400 and age > 1:
        return MODERN, plaster, shutter, max(age, 2)
    return (SHUTTERS if age < 2 or age == 2 and rng.random() < 0.7 else PLASTER), plaster, shutter, age


def storey(house, plans):
    """Height of one storey in metres, from the eaves and the number of storeys in the register."""
    rows = [(min(l, r) - max(ga, gb), width) for _, (_, _, _, width, l, r, _, _, ga, gb) in plans if width > 2.5]
    if not rows:
        return 0
    tall, wide = np.array(rows).T
    order = np.argsort(tall)
    eaves = tall[order][np.searchsorted(np.cumsum(wide[order]), wide.sum() / 2)] - 0.12
    known = house.get("known", (0, 0, 0))
    usual = 3.05 if known[1] and known[1] < 1920 else 2.8
    n = known[2]
    options = [k for k in ((n, n - 1, n - 2, n + 1) if n else (round(eaves / usual), round(eaves / usual) + 1)) if k > 0]
    heights = [(abs(np.log(eaves / k / usual)) + 0.04 * i, eaves / k) for i, k in enumerate(options) if 2.35 < eaves / k < 4.8] if eaves > 2 else []
    return min(heights)[1] if heights else 0


def roof_colour(light, shape):
    """Middle colour of a roof in the photo, without its darkest spots."""
    inside = light[shape]
    if len(inside) < 4:
        return None
    value = inside.sum(1)
    clear = inside[value >= np.quantile(value, 0.35)]
    return np.median(clear, 0)


def calm(colour, most=0.72):
    """Roofs in a photo can have a cast. Pull odd hues back, and keep the brightness believable."""
    import daylight

    r, g, b = daylight.display(np.asarray(colour, float))
    h, light, s = colorsys.rgb_to_hls(float(r), float(g), float(b))
    warm = h < 0.13 or h > 0.93
    s = min(s, 0.5 if warm else 0.12)
    light = float(np.clip(light, 0.2, most))
    return [round(255 * v) for v in colorsys.hls_to_rgb(h, light, s)]


def skyline(u, z, spots):
    """The upper edge of a wall at some places along it. u, z: corners of its triangles, n x 3."""
    top = np.full(len(spots), -np.inf)
    for i, j in ((0, 1), (1, 2), (2, 0)):
        a, b = u[:, i, None], u[:, j, None]
        wide = b - a
        t = (spots - a) / np.where(np.abs(wide) > 1e-6, wide, 1)
        on = (t >= 0) & (t <= 1) & (np.abs(wide) > 1e-6)
        top = np.maximum(top, np.where(on, z[:, i, None] + t * (z[:, j, None] - z[:, i, None]), -np.inf).max(0))
    return top


def eaves(u, z):
    """Height of the eaves at both ends of a wall, and where along it the ridge is and how high.

    Most walls are a rectangle or have one gable. Others have notches, steps and pieces of lower houses. There the line
    is taken that fits most of the upper edge.
    """
    spots = np.linspace(0.02, 0.98, 25)
    top = skyline(u, z, spots)
    known = np.isfinite(top)
    corner = u.ravel()
    left, right = z.ravel()[corner < 0.03].max(), z.ravel()[corner > 0.97].max()
    k = int(np.argmax(z))
    top_, bend = z.ravel()[k], corner[k]
    if not 0.03 < bend < 0.97 or top_ <= max(left, right) + 0.15:
        top_, bend = 0.0, -1.0
    if known.sum() < 5:
        return left, right, top_, bend
    spots, top = spots[known], top[known]

    def off(l, r, peak=0.0, at=-1.0):
        line = np.interp(spots, [0, at, 1], [l, peak, r]) if at > 0 else l + (r - l) * spots
        return np.minimum(np.abs(top - line), 1.5).mean()

    best = off(left, right, top_, bend), (left, right, top_, bend)
    if best[0] < 0.12:
        return best[1]
    middle = float(np.median(top))
    ends = float(np.median(top[spots < 0.2])), float(np.median(top[spots > 0.8]))
    j = int(np.argmax(top))
    tries = [(middle, middle, 0.0, -1.0), (*ends, 0.0, -1.0)]
    if 0.1 < spots[j] < 0.9:
        tries += [(top[0], top[-1], float(top[j]), float(spots[j])), (min(ends), min(ends), float(top[j]), float(spots[j]))]
    for t in tries:
        if t[3] > 0 and t[2] <= max(t[0], t[1]) + 0.15:
            continue
        much = off(*t)
        if much < best[0] - 0.05:
            best = much, t
    return tuple(float(v) for v in best[1])


def plan(house, ground):
    """The faces of the walls with what the app needs to lay windows on them.

    ground(x, y): height of the ground. Returns [(triangle numbers, numbers)], numbers being: way along (east, north),
    start, width, eaves at both ends, how the edge rises from both ends to the ridge, ground at both ends.
    """
    out = []
    walls = house["walls"]
    for group, normal in faces(walls):
        flat = np.hypot(normal[0], normal[1])
        if flat < 0.3:
            continue
        along = np.array([-normal[1], normal[0]]) / flat  # to the right when seen from outside
        p = walls[group].reshape(-1, 3)
        u = p[:, :2] @ along
        start, width = u.min(), np.ptp(u)
        t = (u - start) / max(width, 1e-6)
        if width < 0.05:
            continue
        left, right, top, bend = eaves(t.reshape(-1, 3), p[:, 2].reshape(-1, 3))
        gable = bend > 0
        rise = (top - left) / bend if gable else right - left
        fall = (top - right) / (1 - bend) if gable else left - right
        a, b = p[np.argmin(u), :2], p[np.argmax(u), :2]
        out.append((group, [*along, start, width, left, right, rise, fall, *(float(v) for v in ground(np.array([a[0], b[0]]) + normal[0] * 0.4, np.array([a[1], b[1]]) + normal[1] * 0.4))]))
    return out


def box(house):
    """The house as a simple block for the distance: centre, way along, half sizes, eaves, ridge, foot."""
    import cv2

    flat = footprint(house).reshape(-1, 2)
    middle = flat.mean(0)
    (cx, cy), (w, h), angle = cv2.minAreaRect((flat - middle).astype(np.float32))
    a = np.radians(angle)
    if h > w:
        w, h, a = h, w, a + np.pi / 2
    roofs = np.concatenate(house["roofs"]) if house["roofs"] else house["walls"]
    top, foot = roofs[..., 2].max(), min(roofs[..., 2].min(), house["walls"][..., 2].min() if len(house["walls"]) else np.inf)
    normal = np.cross(roofs[:, 1] - roofs[:, 0], roofs[:, 2] - roofs[:, 0])
    up = normal[:, 2] > 0
    slope = np.abs(normal[up, 2]).sum() / max(1e-6, np.linalg.norm(normal[up], axis=1).sum()) if up.any() else 1
    corners = roofs[up][..., 2] if up.any() else roofs[..., 2]
    eave = top if slope > 0.985 else float(np.quantile(corners, 0.12))
    return [cx + middle[0], cy + middle[1], np.cos(a), np.sin(a), w / 2, h / 2, eave, top, foot]


def front(plans, ahead):
    """Which wall looks at the road. ahead: from the house to the road, east and north."""
    best, found = 0.35, 255
    length = max(1e-6, np.hypot(*ahead))
    for i, (_, (ex, ny, _, width, l, r, _, _, ga, gb)) in enumerate(plans[:255]):
        out = np.array([ny, -ex]) @ ahead / length  # the wall runs to the right when seen from outside
        if width > 3 and min(l, r) - max(ga, gb) > 2.2 and out * min(1, width / 9) ** 0.5 > best:
            best, found = out * min(1, width / 9) ** 0.5, i
    return found


TRADES = (
    "restaurant", "cafe", "bar", "pub", "fast_food", "ice_cream", "bank", "pharmacy", "post_office", "cinema", "nightclub", "driving_school",
    "bureau_de_change", "car_rental", "bicycle_rental", "internet_cafe", "food_court",
)


class Trades:
    """Shops, restaurants and banks from OpenStreetMap, and the streets their windows look at."""

    def __init__(self, rows, streets):
        """rows: as osm.load gives them. streets: points along all streets."""
        from scipy.spatial import cKDTree

        known = lambda tags: "shop" in tags and tags["shop"] not in ("no", "vacant") or tags.get("amenity") in TRADES or "office" in tags or "craft" in tags  # noqa: E731
        self.spots = np.array([p.mean(0) for _, tags, p in rows if known(tags) and tags.get("level", "0")[:1] == "0"]).reshape(-1, 2)
        self.tree = cKDTree(self.spots) if len(self.spots) else None
        self.streets = cKDTree(streets)

    def windows(self, walls, plans, area, front, sure):
        """Which part of each wall has shop windows, as {number of the wall: (from, to)} in metres along it. area: the
        ground below the house. front: number of the wall at the course. sure: a shop or an inn for the register."""
        import shapely

        out = {}

        def add(i, middle, half):
            width = plans[i][1][3]
            a, b = max(0.3, middle - half), min(width - 0.3, middle + half)
            if b - a > 2.2:
                c, d = out.get(i, (a, b))
                out[i] = min(a, c), max(b, d)

        spots = np.zeros((0, 2))
        if self.tree is not None and not area.is_empty:
            (x0, y0, x1, y1), wide = area.bounds, area.buffer(2.5)
            near = self.tree.query_ball_point(((x0 + x1) / 2, (y0 + y1) / 2), np.hypot(x1 - x0, y1 - y0) / 2 + 3)
            spots = self.spots[[k for k in near if wide.contains(shapely.Point(self.spots[k]))]]
        for p in spots:
            way = self.streets.data[self.streets.query(p)[1]] - p
            best = None
            for i, (group, (ex, ny, start, width, l, r, _, _, ga, gb)) in enumerate(plans):
                if width < 2.8 or min(l, r) - max(ga, gb) < 2.9:
                    continue
                along, ahead = np.array([ex, ny]), np.array([ny, -ex])
                gap, faster = (walls[group].reshape(-1, 3)[:, :2] @ ahead).mean() - p @ ahead, way @ ahead
                if faster < 0.2 * np.hypot(*way):
                    continue
                # The last wall on the way from the shop to the street. A spot in front of the house belongs to the nearest one.
                u = (p + way * np.clip(gap / faster, 0, 1)) @ along - start
                off = np.hypot(max(0, -u, u - width), max(0, -gap))
                score = off - 0.05 * max(0, gap)
                if best is None or score < best[0]:
                    best = score, i, float(np.clip(u, 0, width))
            if best is not None and best[0] < 3:
                add(best[1], best[2], 3.6)
        if not out and sure and front < 255:
            add(front, plans[front][1][3] / 2, 5.0)
        return out


def block(houses, square, base, light, ground, region, altitude, free=None, road=None, trades=None):
    """The houses of a square as bytes, and how many there are of everything.

    light: evened photo of the square in linear RGB. ground(x, y): heights of the ground. free(x, y): where posts may stand.
    road(x, y): from a place to the nearest point of the course, east and north. trades: `Trades` of the course.
    """
    from scipy.spatial import cKDTree

    import register as reg
    import cv2

    import daylight
    import pack

    left, bottom, side = square
    size = light.shape[0]
    heads, spots, roofs, walls, sides, far = [], [], [], [], [], []
    flats = [footprint(h) for h in houses]
    middles = np.array([f.reshape(-1, 2).mean(0) for f in flats]).reshape(-1, 2)
    covers = np.array([np.abs((f[:, 1, 0] - f[:, 0, 0]) * (f[:, 2, 1] - f[:, 0, 1]) - (f[:, 1, 1] - f[:, 0, 1]) * (f[:, 2, 0] - f[:, 0, 0])).sum() / 2 for f in flats])
    near = cKDTree(middles) if len(middles) else None
    for house in houses:
        flat = footprint(house)
        middle = flat.reshape(-1, 2).mean(0)
        rng = np.random.default_rng(int(abs(middle[0] * 10) + abs(middle[1] * 1000)) % 2**32)
        row = known(house)
        if row and row[2] == PLAIN and house["roofs"]:  # a hall open on all sides, which the model closes
            house = {**house, "kind": OPEN[0], "walls": bearing({**house, "kind": OPEN[0]}, ground, free)}
        elif house["roofs"] and not len(house["walls"]):
            house = {**house, "walls": bearing(house, ground, free)}
        elif len(house["walls"]) and road is not None and np.hypot(*road(*middle)) < 250:
            extra = reaching(house, ground, free)
            if len(extra):
                house = {**house, "walls": np.concatenate([house["walls"], extra])}
        style, wall, shutter, age = dress(house, house.get("tags"), region, altitude, rng)
        # The middle colour of the roof in the photo.
        tops = np.concatenate(house["roofs"]) if house["roofs"] else np.zeros((0, 3, 3))
        q = np.rint(((tops[..., :2] if len(tops) else flat) - (left, bottom + side)) * (1, -1) / side * size).astype(np.int32)
        low, high = np.clip(q.reshape(-1, 2).min(0), 0, size - 1), np.clip(q.reshape(-1, 2).max(0) + 1, 1, size)
        colour = None
        if (high > low).all():
            shape = np.zeros((high[1] - low[1], high[0] - low[0]), np.uint8)
            for t in q:
                cv2.fillConvexPoly(shape, t - low, 1)
            colour = roof_colour(light[low[1] : high[1], low[0] : high[0]], shape > 0)
        roof = calm(colour if colour is not None else [0.2, 0.17, 0.15], 0.93 if region == "canary" else 0.72)
        plans = plan(house, ground)
        # How tightly the place is built up: the share of ground under houses within 45 m.
        dense = float(np.clip(sum(min(covers[k], 1500) for k in near.query_ball_point(middle, 45)) / 6360 / 0.42, 0, 1))
        info = age | round(dense * 15) << 4
        high = int(np.clip(round((storey(house, plans) - 2) / 0.02), 0, 255)) if style not in (WALL, INDUSTRY, SHED) else 0
        looks = front(plans, road(*middle)) if road is not None else 255
        shops = trades.windows(house["walls"], plans, outline(footprint(house)), looks, house.get("known", (0, 0, 0))[0] in (reg.SHOP, reg.INN)) if trades and style not in (WALL, INDUSTRY, SHED, CHURCH) else {}
        kept = [house["walls"][k] for k, _ in plans]
        parts = np.concatenate([tops, *kept]).reshape(-1, 3) if len(tops) or kept else np.zeros((0, 3))
        if not len(parts):
            continue
        foot = float(ground(middle[:1], middle[1:2])[0])
        anchor = np.rint(np.array([middle[0] - left, foot - base, bottom + side - middle[1]]) * 100)
        cm = np.rint(np.column_stack([parts[:, 0] - left, parts[:, 2] - base, bottom + side - parts[:, 1]]) * 100) - anchor
        points, index = np.unique(cm.astype(np.int64), axis=0, return_inverse=True)
        index = index.ravel()
        nr = 3 * len(tops)
        seed = 150 if row else int(rng.integers(256))  # known houses have their shutters
        heads.append([len(points), len(tops), len(plans), *anchor, style, seed, *wall, *roof, *shutter, high, info, looks])
        spots.append(points)
        roofs.append(index[:nr])
        walls.append(index[nr:])
        z = lambda v: (v - base) * 100 - anchor[1]  # noqa: E731
        for i, (k, n) in enumerate(plans):
            ex, ny, start, width, l, r, rise, fall, ga, gb = n
            # From the anchor, in centimetres. Rises are per whole width.
            begin = start - (middle[0] * ex + middle[1] * ny)
            sides.append([len(k), ex * 10000, -ny * 10000, begin * 100, width * 100, z(l), z(r), rise * 100, fall * 100, z(ga), z(gb), *(v * 100 for v in shops.get(i, (0, 0)))])
        b = box(house)
        far.append([(b[0] - left) * 100, (b[6] - base) * 100, (bottom + side - b[1]) * 100, b[2] * 10000, -b[3] * 10000, b[4] * 100, b[5] * 100, (b[7] - b[6]) * 100, (b[6] - min(b[8], foot)) * 100])
    if not heads:
        return None, None
    heads, sides, far = np.array(heads, float), np.array(sides, float).reshape(-1, 13), np.array(far, float)
    whole = lambda v: np.rint(v).astype(np.int64)  # noqa: E731
    out = b"".join(pack.deltas(whole(heads[:, k]), 3) for k in range(6))
    out += b"".join(pack.planes(whole(heads[:, k]), 1) for k in range(6, 20))
    points = np.concatenate(spots)
    out += b"".join(pack.deltas(points[:, k], 3) for k in range(3))
    out += pack.deltas(np.concatenate(roofs), 2) + pack.deltas(np.concatenate(walls), 2)
    out += b"".join(pack.deltas(whole(sides[:, k]), 3) for k in range(13))
    out += b"".join(pack.deltas(whole(far[:, k]), 3) for k in range(9))
    count = {"houses": len(heads), "points": len(points), "roofs": sum(map(len, roofs)) // 3, "walls": sum(map(len, walls)) // 3, "sides": len(sides)}
    return pack.squeeze(out), count
