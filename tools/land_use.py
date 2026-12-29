"""What lies beside a course, for the drawn scenery: vineyards, villages, woods, and on Lanzarote lava, sand and sea.

Reads map tiles around the frozen road lines and prints the LAND entries of build_routes.py. In Switzerland they come
from swisstopo's base map, on Lanzarote from OpenStreetMap, served by OpenFreeMap.
Needs pyproj, shapely and mapbox-vector-tile. See studio/routes/SOURCES.md.

    python tools/land_use.py leman bielersee
"""
import argparse
import bisect
import gzip
import json
import math
import urllib.request
from collections import Counter
from pathlib import Path

import mapbox_vector_tile
from pyproj import Geod, Transformer
from shapely import transform
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

from build_routes import COURSES, ROADS, SPANISH, decode_line

SWISS = "https://vectortiles.geo.admin.ch/tiles/ch.swisstopo.base.vt/v1.0.0/{z}/{x}/{y}.pbf"
WORLD = "https://tiles.openfreemap.org/planet"  # says where the newest tiles are
ZOOM = 14
COVER = {"vineyard": "vines", "forest": "woods", "loose_forest": "woods", "woody_plant": "woods"}
DRY_COVER = {"vineyard": "vines", "sand": "sand", "beach": "sand", "bare_rock": "lava"}
# The young lava of Lanzarote is protected land. OpenStreetMap maps the parks, but hardly the lava itself.
LAVA = {"Parque Natural de Los Volcanes", "Parque Nacional de Timanfaya", "La Corona",
        "Monumento Natural de Las Montañas del Fuego"}
SHEDS = {"underground", "roof", "greenhouse", "construction", "storage_tank", "chimney"}
STEP, SHORT = 10, 150  # metres between samples, and the shortest stretch worth drawing
COAST = 250  # how far the sea may be from the road, in metres


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "viro-course-builder/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def read(x, y, dry, cache):
    path = cache / f"{ZOOM}-{x}-{y}.pbf"
    if not path.exists():
        tiles = json.loads(fetch(WORLD))["tiles"][0] if dry else SWISS
        path.write_bytes(fetch(tiles.format(z=ZOOM, x=x, y=y)))
    data = path.read_bytes()
    return mapbox_vector_tile.decode(gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data,
                                     default_options={"y_coord_down": True})


def surroundings(line, dry, cache):
    """What covers the land as polygons and houses as points, in the metres of the national grid."""
    from_tiles = Transformer.from_crs(3857, 4083 if dry else 2056, always_xy=True).transform
    side = 2 ** ZOOM
    tiles = set()
    wide, high = (.0028, .0025) if dry else (.0016, .0011)
    for (a, b), (c, d) in zip(line, line[1:]):
        for t in range(21):
            for east in (-wide, 0, wide):
                for north in (-high, 0, high):
                    lon, lat = a + (c - a) * t / 20 + east, b + (d - b) * t / 20 + north
                    tiles.add((int((lon + 180) / 360 * side),
                               int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * side)))
    areas, kinds, houses = [], [], []
    for x, y in sorted(tiles):
        width = 2 * 20037508.342789244 / side
        for name, layer in read(x, y, dry, cache).items():
            extent = layer["extent"]

            def place(points):
                east, north = (points[:, 0] / extent + x) * width, (points[:, 1] / extent + y) * width
                return list(zip(*from_tiles(east - 20037508.342789244, 20037508.342789244 - north)))

            for feature in layer["features"]:
                properties = feature["properties"]
                kind = None
                if name == "landcover":
                    kind = (DRY_COVER if dry else COVER).get(properties.get("subclass"))
                elif dry and name == "park" and properties.get("name") in LAVA:
                    kind = "lava"
                elif dry and name == "landuse" and properties.get("class") == "residential":
                    kind = "homes"
                elif dry and name == "water" and properties.get("class") == "ocean":
                    kind = "sea"
                elif name == "building" and properties.get("class") not in SHEDS:
                    outline = shape(feature["geometry"])
                    for house in getattr(outline, "geoms", [outline]):
                        middle = house.centroid
                        # Tiles overlap. Each house counts in the one that holds its middle.
                        if 0 <= middle.x < extent and 0 <= middle.y < extent:
                            house = transform(house, place)
                            if house.area > 45:
                                houses.append(house.centroid)
                if kind and "Polygon" in feature["geometry"]["type"]:  # parks also have a point for their name
                    areas.append(transform(shape(feature["geometry"]), place).buffer(0))
                    kinds.append(kind)
    return areas, kinds, houses


def beside(at, distance):
    """A function for the point this many metres right of the road, and the direction of the road."""
    (x, y), (x0, y0), (x1, y1) = at(distance), at(distance - 8), at(distance + 8)
    size = math.hypot(x1 - x0, y1 - y0)
    u, v = (x1 - x0) / size, (y1 - y0) / size
    return lambda off: Point(x + v * off, y - u * off), u, v


def label(at, distance, sides, land, homes):
    """What a rider sees beside the road here: vines, town, sand, lava, woods or nothing in particular."""
    (areas, kinds, houses), (x, y), (spot, u, v) = land, at(distance), beside(at, distance)
    seen, count = Counter(), 0
    for off in (9, 14, 20, 27, 35, 44):
        for side in sides:
            count += 1
            seen.update({kinds[i] for i in areas.query(spot(off * side), predicate="intersects")})
    near = 0
    for i in homes.query(Point(x, y).buffer(75)):
        dx, dy = houses[i].x - x, houses[i].y - y
        across = dx * v - dy * u
        near += abs(dx * u + dy * v) < 55 and 3 < (across if len(sides) == 1 else abs(across)) < 45
    if (near >= 2 + len(sides) or near and seen["homes"] >= count / 2) and seen["vines"] < count / 2:
        return "town"
    if seen["vines"] > count / 3:
        return "vines"
    return next((kind for kind in ("sand", "lava", "woods") if seen[kind] >= count / 2), "")


def shore(at, distance, side, land):
    """Whether the sea is near on this side of the road."""
    spot, areas, kinds = beside(at, distance)[0], land[0], land[1]
    return any(kinds[i] == "sea" for off in range(10, COAST, 15)
               for i in areas.query(spot(off * side), predicate="intersects"))


def stretches(labels, short=SHORT):
    """Smooth the samples, then hand short stretches to their longer neighbour."""
    for reach in (3, 6, 8):
        views = [Counter(labels[max(0, i - reach):i + reach + 1]) for i in range(len(labels))]
        labels = [own if view[own] == max(view.values()) else view.most_common(1)[0][0]
                  for own, view in zip(labels, views)]
    runs = []
    for i, kind in enumerate(labels):
        if runs and runs[-1][0] == kind:
            runs[-1][2] = i + 1
        else:
            runs.append([kind, i, i + 1])
    while len(runs) > 1:
        i = min(range(len(runs)), key=lambda k: runs[k][2] - runs[k][1])
        if (runs[i][2] - runs[i][1]) * STEP >= short:
            break
        neighbours = runs[max(0, i - 1):i] + runs[i + 1:i + 2]
        runs[i][0] = max(neighbours, key=lambda run: run[2] - run[1])[0]
        joined = []
        for kind, a, b in runs:
            if joined and joined[-1][0] == kind:
                joined[-1][2] = b
            else:
                joined.append([kind, a, b])
        runs = joined
    return runs


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("courses", nargs="+", choices=list(ROADS))
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache/golden-hour-ride/basemap")
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    geod = Geod(ellps="WGS84")
    for key in args.courses:
        dry = key in SPANISH
        line = decode_line(ROADS[key])
        to_grid = Transformer.from_crs(4326, 4083 if dry else 2056, always_xy=True).transform
        grid = [to_grid(*p) for p in line]
        chain = [0]
        for a, b in zip(line, line[1:]):
            chain.append(chain[-1] + geod.inv(*a, *b)[2])
        length = chain[-1]

        def at(d):
            d = min(length, max(0, d))
            i = min(len(chain) - 1, max(1, bisect.bisect_left(chain, d)))
            t = (d - chain[i - 1]) / (chain[i] - chain[i - 1])
            return tuple(p + t * (q - p) for p, q in zip(grid[i - 1], grid[i]))

        land = surroundings(line, dry, args.cache)
        homes, land = STRtree(land[2]), (STRtree(land[0]), land[1], land[2])
        # The lake is always on the left. Everywhere else both sides count.
        sides = (1,) if COURSES[key].get("scenery") == "lake" else (1, -1)
        samples = [(i + .5) * STEP for i in range(int(length // STEP))]
        runs = stretches([label(at, d, sides, land, homes) for d in samples])
        if dry:
            for kind, side in (("seaLeft", -1), ("seaRight", 1)):
                runs += stretches([kind if shore(at, d, side, land) else "" for d in samples], 2 * SHORT)
        found = {}
        for kind, a, b in runs:
            if kind:
                end = round(length, 1) if b == int(length // STEP) else b * STEP
                found.setdefault(kind, []).append([a * STEP, end])
        print(f'    "{key}": {found},')


if __name__ == "__main__":
    main()
