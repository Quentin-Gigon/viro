"""Rebuild the course JSONs from frozen road lines and national height models: swissALTI3D, and MDT05 for Spain.

Python 3.9+ for --check, plus pyproj for rebuilding. See studio/routes/SOURCES.md.
"""
import argparse
import bisect
import hashlib
import io
import json
import math
import statistics
import urllib.request
from array import array
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

DEST = Path(__file__).resolve().parents[1] / "studio" / "routes"
ROAD_SOURCE = "Roads © OpenStreetMap contributors (ODbL 1.0) via BRouter · Elevation "
SOURCE = ROAD_SOURCE + "©swisstopo (swissALTI3D)"
SPANISH_SOURCE = ROAD_SOURCE + "Obra derivada de MDT05-cob1 2008-2015 CC-BY 4.0 scne.es"
COURSES = {
    "zurich": {
        "name": "Zürich Lakefront",
        "subtitle": "Bürkliplatz to Küsnacht and back",
        "description": "Cross the Quaibrücke and follow the eastern shore of Lake Zürich to Küsnacht. "
                       "This easy out-and-back has a short rise on the return through Zollikon.",
    },
    "buchenegg": {
        "name": "Buchenegg",
        "subtitle": "Adliswil to Buchenegg",
        "description": "Climb Waldistrasse from Adliswil and take the bends of Bucheneggstrasse to the pass. "
                       "The steepest pitch of this one-way climb comes in the first 200 m.",
    },
    "alpine": {
        "name": "Furka Pass",
        "subtitle": "Realp to Furka Pass",
        "description": "Wind through the hairpins above Realp on the eastern side of the Furka Pass. "
                       "The gradient eases near the summit of this one-way climb.",
    },
    "leman": {
        "name": "Lake Geneva",
        "subtitle": "Château de Chillon to Lausanne",
        "description": "Start at the castle and take the lake road through Montreux and Vevey. "
                       "It rolls gently below the vineyard terraces of Lavaux to the harbour at Ouchy.",
        "scenery": "lake",
    },
    "bielersee": {
        "name": "Lake Biel",
        "subtitle": "Biel, La Neuveville, Erlach and back",
        "description": "A full lap of the lake. The north shore is flat, below the vineyards of Twann. "
                       "The south side has two short climbs after Lüscherz.",
        "scenery": "lake",
    },
    "chasseral": {
        "name": "Chasseral",
        "subtitle": "La Neuveville to Hôtel Chasseral",
        "description": "Climb from Lake Biel to the highest ridge of the Bernese Jura. After the steep ramps "
                       "above La Neuveville the road eases towards Nods. Near the top, three kilometres average 10%.",
        "scenery": "hills",
    },
    "tremola": {
        "name": "Gotthard Tremola",
        "subtitle": "Airolo to the Gotthard Pass",
        "description": "Climb the old Gotthard road from Airolo. The last five kilometres are granite cobbles, "
                       "with 24 hairpins stacked above the Val Tremola.",
        "scenery": "alpine",
    },
    "scheidegg": {
        "name": "Grosse Scheidegg",
        "subtitle": "Meiringen to Grosse Scheidegg",
        "description": "Climb from Meiringen past Rosenlaui to the pass below the Wetterhorn. Above Schwarzwaldalp, "
                       "where the road is closed to private cars, one kilometre averages 13%.",
        "scenery": "alpine",
    },
    "lanzarote": {
        "name": "Lanzarote",
        "subtitle": "Puerto del Carmen, Timanfaya, Haría and back",
        "description": "The bike course of the island’s Ironman triathlon, as mapped in 2020. It crosses the lava of "
                       "Timanfaya, passes the beach of Famara and climbs to Haría and the Mirador del Río.",
        "scenery": "volcanic",
    },
}
SPANISH = {"lanzarote"}  # heights from MDT05, in REGCAN95 / UTM zone 28N
SPACING = {"lanzarote": 30}  # metres between points, 18 elsewhere

# BRouter's rounded length (m), expected smoothed ascent (m), max absolute grade (%).
CHECKS = {"zurich": (12913, 36, 6.5), "buchenegg": (3841, 290, 12.5), "alpine": (12311, 890, 11),
          "leman": (28850, 185, 9), "bielersee": (40881, 223, 8.5), "chasseral": (18505, 1119, 14),
          "tremola": (12422, 936, 14), "scheidegg": (17828, 1374, 18), "lanzarote": (175245, 2480, 17)}
# Spot checks (distance, LN02 height) from geo.admin.ch's height service, 2026-12-13 and 2026-12-29. On Lanzarote
# from the newer 2 m model behind Spain's elevation map service (servicios.idee.es/wms-inspire/mdt), 2026-12-29.
HEIGHT_CHECKS = {
    "zurich": [(0, 407.9), (6427.7, 409.7), (12917.8, 407.9)],
    "buchenegg": [(0, 497.0), (2148.2, 653.8), (3846.1, 785.8)],
    "alpine": [(0, 1538.9), (5368.0, 1984.8), (12308.1, 2428.7)],
    "leman": [(0, 382.3), (14700, 382.3), (28859.4, 377.5)],
    "bielersee": [(0, 433.7), (10000, 433.4), (26000, 433.0)],
    "chasseral": [(0, 445.4), (7500, 837.1), (18505.2, 1548.1)],
    "tremola": [(0, 1157.9), (6200, 1631.0), (12422.4, 2093.4)],
    "scheidegg": [(0, 594.2), (9000, 1297.7), (17827.5, 1962.4)],
    "lanzarote": [(0, 5.7), (55000, 297.9), (104900, 568.5), (150000, 175.9)],
}
# Chainages refer only to the frozen geometry below. The survey shows the water or the
# road under a bridge. Interpolate between the intact road surfaces at each end.
# On the Chasseral the stretch at 10.5 km is mapped up to 14 m beside the surveyed road.
# On Lanzarote the terrain has pits beside the road at 103.5 km, up to 10 m deep, that are not there.
GAPS = {
    "zurich": [(120, 256), (-256, -120)],
    "alpine": [(1144, 1156), (7506, 7522), (7594, 7604), (9716, 9736), (11232, 11246)],
    "leman": [(10224, 10252), (15622, 15638), (25326, 25350)],
    "bielersee": [(3442, 3556), (4238, 4366), (16170, 16260), (18212, 18372), (29498, 29592),
                  (38714, 38864), (39640, 39672), (40354, 40374), (40418, 40430)],
    "chasseral": [(10470, 10764)],
    "tremola": [(498, 510), (1348, 1362), (3394, 3508), (7372, 7416), (11476, 11498)],
    "scheidegg": [(1060, 1102), (4970, 5002), (5476, 5496), (7624, 7638), (8200, 8212),
                  (8754, 8768), (10422, 10440), (11826, 11862), (12476, 12486), (14154, 14164)],
    "lanzarote": [(5906, 5956), (6244, 6304), (7980, 8044), (9134, 9196), (10274, 10340), (10868, 10926), (24410,
                  24466), (28256, 28292), (42736, 42796), (96992, 97026), (103440, 103574)],
}

# What the drawn scenery shows beside the road, in metres along the frozen line. Vineyards, villages and woods come
# from swisstopo's base map (land_use.py, 29 December 2026), the cobbles from OpenStreetMap's surface=sett.
# Everything on Lanzarote comes from OpenStreetMap, in OpenFreeMap's tiles of 27 December 2026.
LAND = {
    "leman": {
        "vines": [[12550, 14000], [14310, 15080], [15240, 19250], [19480, 19770], [20630, 21760], [22090, 23060]],
        "town": [[0, 570], [950, 4930], [5150, 5360], [5740, 6040], [6650, 7180], [7400, 7640], [8000, 10850],
                 [11030, 11840], [12010, 12550], [14000, 14310], [15080, 15240], [19250, 19480], [19770, 20350],
                 [21760, 22090], [23390, 23580], [23900, 24180], [24660, 24900], [25150, 27240], [28640, 28859.4]],
        "woods": [[27520, 27690]],
    },
    "bielersee": {
        "vines": [[1230, 1520], [3100, 3410], [3890, 4050], [4810, 7770], [8670, 9110], [10240, 10680], [10980, 12460],
                  [12700, 12890]],
        "town": [[0, 440], [1520, 2110], [3580, 3890], [4400, 4810], [7770, 8670], [9370, 9530], [9730, 10240],
                 [10680, 10980], [12890, 13230], [14020, 15120], [15300, 15870], [16200, 16700], [17450, 17600],
                 [21040, 21750], [22560, 22750], [25650, 26680], [29710, 29950], [30180, 31260], [31450, 32880],
                 [33150, 34050], [34860, 36030], [36560, 38110], [38270, 38500], [38870, 39370], [39540, 39700],
                 [40150, 40892.1]],
        "woods": [[2110, 3100], [4050, 4210], [12460, 12700], [19100, 20170], [20400, 20800], [23010, 23560],
                  [24180, 25320], [25480, 25650], [26680, 28250], [28800, 29340]],
    },
    "chasseral": {
        "town": [[0, 1480], [8700, 9750], [10190, 10480]],
        "woods": [[1720, 3850], [10480, 15860]],
    },
    "scheidegg": {
        "town": [[0, 930], [1230, 1990], [4780, 4970], [9160, 9340]],
        "woods": [[1990, 2380], [2550, 2780], [3600, 4780], [5420, 5940], [6090, 6510], [6750, 7440], [7860, 8570],
                  [9340, 10370], [13160, 13920]],
    },
    "tremola": {
        "town": [[0, 490], [12200, 12422.4]],
        "woods": [[2150, 4370], [5110, 5290]],
        "cobbles": [[6880, 12422.4]],
    },
    "lanzarote": {
        "town": [[0, 3040], [3350, 4080], [12570, 12720], [22280, 22800], [59960, 64400], [67950, 68870],
                 [73520, 75460], [80400, 80730], [92640, 94180], [99560, 100340], [109480, 110670], [111430, 112410],
                 [144900, 146190], [148720, 149040], [160090, 160560], [166930, 167790], [172840, 175244.8]],
        "vines": [[108020, 108270], [120460, 121900], [122370, 122750], [123720, 124860], [125110, 125760],
                  [156330, 157480], [158160, 158560], [160560, 161210], [162300, 162560], [164040, 165750]],
        "lava": [[24340, 25810], [26220, 27430], [27670, 27920], [28160, 40090], [43370, 44530], [44770, 45820],
                 [46230, 58510], [114400, 115480], [121900, 122370], [122750, 123720], [124860, 125110],
                 [125760, 126230], [163450, 164040]],
        "sand": [[80950, 81620]],
        "seaLeft": [[68640, 69810], [80440, 81430], [129730, 131230]],
        "seaRight": [[0, 3590], [35650, 38510], [174700, 175244.8]],
    },
}


def decode_line(encoded):
    """Decode polyline6 into WGS84 (lon, lat) tuples. BRouter heights are excluded."""
    deltas = []
    value = shift = 0
    for char in encoded:
        bits = ord(char) - 63
        value |= (bits & 31) << shift
        shift += 5
        if bits < 32:
            deltas.append((value >> 1) ^ -(value & 1))
            value = shift = 0
    if shift or len(deltas) % 2:
        raise ValueError("Truncated road geometry")
    lat = lon = 0
    line = []
    for north, east in zip(deltas[::2], deltas[1::2]):
        lat += north
        lon += east
        line.append((lon / 1e6, lat / 1e6))
    return line


def read_tile(key, cache):
    year, digest = TILES[key]
    item = f"swissalti3d_{year}_{key}"
    filename = f"{item}_2_2056_5728.xyz.zip"
    path = cache / filename
    if path.exists():
        data = path.read_bytes()
    else:
        url = f"https://data.geo.admin.ch/ch.swisstopo.swissalti3d/{item}/{filename}"
        req = urllib.request.Request(url, headers={"User-Agent": "viro-course-builder/1.0"})
        with urllib.request.urlopen(req, timeout=60) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected swissALTI3D checksum for {filename}")
    if not path.exists():
        path.write_bytes(data)
    with ZipFile(io.BytesIO(data)) as archive:
        rows = archive.read(archive.namelist()[0]).splitlines()
    # The pinned XYZ grids are north-first, west to east, with odd metre centres.
    heights = array("d", (float(row.split()[-1]) for row in rows[1:]))
    if len(heights) != 500 * 500:
        raise ValueError(f"Unexpected grid size for {filename}")
    return heights


def read_square(key, cache):
    """A 2 km square of MDT05. Its rows run north to south, and it shares its outer cells with the next squares."""
    path = cache / f"mdt05_4083_{key}.asc"
    if path.exists():
        data = path.read_bytes()
    else:
        x, y = (1000 * int(k) for k in key.split("-"))
        url = ("https://servicios.idee.es/wcs-inspire/mdt?service=WCS&version=2.0.1&request=GetCoverage"
               "&coverageId=Elevacion4083_5&format=application/asc"
               f"&subset=x({x - 2.5},{x + 2002.5})&subset=y({y - 2.5},{y + 2002.5})")
        req = urllib.request.Request(url, headers={"User-Agent": "viro-course-builder/1.0"})
        with urllib.request.urlopen(req, timeout=120) as response:
            data = response.read()
        # The grid is the first part of a multipart answer.
        data = data[data.index(b"ncols"):]
        data = data[:data.index(b"--wcs")].rstrip() + b"\n"
    if hashlib.sha256(data).hexdigest() != SQUARES[key]:
        raise ValueError(f"Unexpected MDT05 checksum for {path.name}")
    if not path.exists():
        path.write_bytes(data)
    heights = array("d", map(float, data.split()[10:]))
    if len(heights) != 401 * 401:
        raise ValueError(f"Unexpected grid size for {path.name}")
    return heights


def island(cache):
    @lru_cache(maxsize=8)
    def square(key):
        return read_square(key, cache)

    def cell(i, j):
        x, y = i // 400, j // 400
        return square(f"{2 * x}-{2 * y}")[(400 - (j - 400 * y)) * 401 + i - 400 * x]

    def height(east, north):
        # Bilinear interpolation. The cells are centred on multiples of 5 m.
        i, j = math.floor(east / 5), math.floor(north / 5)
        u, v = east / 5 - i, north / 5 - j
        lower = (1 - u) * cell(i, j) + u * cell(i + 1, j)
        upper = (1 - u) * cell(i, j + 1) + u * cell(i + 1, j + 1)
        return (1 - v) * lower + v * upper

    return height


def terrain(cache):
    @lru_cache(maxsize=8)
    def tile(key):
        return read_tile(key, cache)

    def cell(x, y):
        grid = tile(f"{x // 1000}-{y // 1000}")
        return grid[(499 - y % 1000 // 2) * 500 + x % 1000 // 2]

    def height(east, north):
        # Bilinear interpolation in LV95, including across 1 km tile boundaries.
        x = math.floor((east - 1) / 2) * 2 + 1
        y = math.floor((north - 1) / 2) * 2 + 1
        u, v = (east - x) / 2, (north - y) / 2
        lower = (1 - u) * cell(x, y) + u * cell(x + 2, y)
        upper = (1 - u) * cell(x, y + 2) + u * cell(x + 2, y + 2)
        return (1 - v) * lower + v * upper

    return height


def filtered(values, radius, function):
    # Odd reflection continues the local slope and preserves both end heights.
    left = [2 * values[0] - x for x in values[radius:0:-1]]
    right = [2 * values[-1] - x for x in values[-2:-radius-2:-1]]
    data = left + values + right
    return [function(data[i:i + 2 * radius + 1]) for i in range(len(values))]


def profile(key, length, at, height):
    count = round(length / 2)
    step = length / count
    heights = [height(*at(i * step)) for i in range(count + 1)]
    low, high = (0, 700) if key in SPANISH else (350, 2500)
    if not all(low < h < high for h in heights):
        raise ValueError(f"{key}: missing or implausible terrain")
    for start, end in GAPS.get(key, []):
        a = round((length + start if start < 0 else start) / step)
        b = round((length + end if end < 0 else end) / step)
        for i in range(a + 1, b):
            heights[i] = heights[a] + (heights[b] - heights[a]) * (i - a) / (b - a)
    heights = filtered(heights, 2, statistics.median)
    for _ in range(2):
        heights = filtered(heights, 10, statistics.fmean)

    def altitude(distance):
        i = min(count - 1, int(distance / step))
        return heights[i] + (heights[i + 1] - heights[i]) * (distance / step - i)

    return altitude


def stations(chain, at, spacing):
    """Keep the apexes of tight bends and the exact Küsnacht turnaround."""
    bends = []
    for d in chain[1:-1]:
        x, y = at(d)
        x0, y0 = at(max(0, d - 12))
        x1, y1 = at(min(chain[-1], d + 12))
        angle = math.atan2(y - y0, x - x0) - math.atan2(y1 - y, x1 - x)
        turn = abs((math.degrees(angle) + 180) % 360 - 180)
        if turn >= 35:
            bends.append((turn, d))
    anchors = [0, chain[-1]]
    for _, d in sorted(bends, reverse=True):
        if min(abs(d - a) for a in anchors) > 32:
            anchors.append(d)
    anchors.sort()
    for a, b in zip(anchors, anchors[1:]):
        count = min(round((b - a) / spacing), math.floor((b - a) / 15))
        for k in range(count):
            yield a + (b - a) * k / count
    yield chain[-1]


def about(key):
    """Everything in a course file but its points."""
    return {"id": key, **COURSES[key], **({"land": LAND[key]} if key in LAND else {}),
            "source": SPANISH_SOURCE if key in SPANISH else SOURCE}


def build(key, height):
    from pyproj import Geod, Transformer

    coords = decode_line(ROADS[key])
    geod = Geod(ellps="WGS84")
    projection = Transformer.from_crs(4326, 4083 if key in SPANISH else 2056, always_xy=True)
    grid = [projection.transform(*p) for p in coords]
    chain = [0]
    for a, b in zip(coords, coords[1:]):
        segment = geod.inv(*a, *b)[2]
        if not 0 < segment < 1400:  # the road through Timanfaya runs straight for 1.3 km
            raise ValueError(f"{key}: bad source segment {a} to {b}")
        chain.append(chain[-1] + segment)

    def at(d, vertices=grid):
        i = min(len(chain) - 1, max(1, bisect.bisect_left(chain, d)))
        t = (d - chain[i - 1]) / (chain[i] - chain[i - 1])
        a, b = vertices[i - 1], vertices[i]
        return a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])

    altitude = profile(key, chain[-1], at, height)
    points = []
    for d in stations(chain, at, SPACING.get(key, 18)):
        lon, lat = at(d, coords)
        points.append([round(d, 1), round(altitude(d), 2), round(lat, 6), round(lon, 6)])
    return {**about(key), "points": points}


def validate(key, route):
    def check(condition, message):
        if not condition:
            raise ValueError(f"{key}: {message}")

    points = route["points"]
    check(route == {**about(key), "points": points}, "metadata")
    check(isinstance(points, list) and len(points) > 2 and all(
        isinstance(p, list) and len(p) == 4
        and all(type(v) in (float, int) and math.isfinite(v) for v in p)
        for p in points), "point format")
    coords = decode_line(ROADS[key])
    check(points[0][0] == 0, "start distance")
    for point, (lon, lat) in ((points[0], coords[0]), (points[-1], coords[-1])):
        check(point[2:] == [lat, lon], "endpoint coordinates")
    if key == "zurich":
        check(points[0][1:] == points[-1][1:] and
              sum(p[2:] == [47.31934, 8.579116] for p in points) == 1, "turnaround")
    expected_length, expected_gain, limit = CHECKS[key]
    length = points[-1][0]
    check(abs(length - expected_length) < 0.002 * expected_length, "distance vs BRouter")
    for kind, stretches in LAND.get(key, {}).items():
        ends = [d for stretch in stretches for d in stretch]
        check(ends == sorted(ends) and 0 <= ends[0] and ends[-1] <= length, f"{kind} along the road")
    gain = chords = 0
    grades = []
    for a, b in zip(points, points[1:]):
        d = b[0] - a[0]
        check(15 <= d <= (45 if key in SPACING else 40), f"spacing at {a[0]} m")
        dx = (b[3] - a[3]) * math.cos(math.radians((a[2] + b[2]) / 2))
        chord = 111195 * math.hypot(dx, b[2] - a[2])
        check(0.7 * d <= chord <= 1.015 * d, f"geometry at {a[0]} m")
        chords += chord
        gain += max(b[1] - a[1], 0)
        grades.append(100 * (b[1] - a[1]) / d)
    check(chords > 0.98 * length, "chord length")
    distances = [p[0] for p in points]
    for d, expected in HEIGHT_CHECKS[key]:
        i = max(1, bisect.bisect_left(distances, d))
        check(i < len(points), f"missing height check at {d} m")
        a, b = points[i - 1], points[i]
        h = a[1] + (b[1] - a[1]) * (d - a[0]) / (b[0] - a[0])
        check(abs(h - expected) < (1.2 if key in SPANISH else 0.5), f"height at {d} m")
    check(abs(gain - expected_gain) < 1, "ascent")
    check(max(map(abs, grades)) <= limit, "grade")
    # Lanzarote's road goes over a sharp crest above the Mirador del Río, from +10% to -11% within 20 m.
    check(max(abs(b - a) for a, b in zip(grades, grades[1:])) < (13 if key in SPACING else 5), "grade change")
    print(f"{key}: {len(points)} points, {length:.1f} m, +{gain:.2f} m, "
          f"{min(grades):.2f}% to {max(grades):.2f}%")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate the shipped JSON offline")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache/golden-hour-ride/swissalti3d",
                        help="directory for the swissALTI3D archives and MDT05 squares")
    args = parser.parse_args()
    if args.check:
        for key in COURSES:
            validate(key, json.loads((DEST / f"{key}.json").read_text(encoding="utf-8")))
        return
    args.cache.mkdir(parents=True, exist_ok=True)
    swiss, spanish = terrain(args.cache), island(args.cache)
    routes = {key: build(key, spanish if key in SPANISH else swiss) for key in COURSES}
    for key, route in routes.items():
        validate(key, route)
    DEST.mkdir(parents=True, exist_ok=True)
    for key, route in routes.items():
        data = json.dumps(route, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        (DEST / f"{key}.json").write_text(data + "\n", encoding="utf-8")


# swissALTI3D edition and SHA-256 from the swisstopo STAC file:checksum entries.
TILES = {
    "2675-1159": (2022, "4a4d8acf6a5b44e8fa2d61836698d67d506e5e8233eed93cc46677b9066f6619"),
    "2676-1159": (2022, "a19dac273b0ff89377ea0a9b0d3e4a565d4f9ce4fce33634ea2e462e9c538f82"),
    "2676-1160": (2022, "2f99961a32fa2df841add53403f22823937989bb6a94c0d6c9b1236713ce2318"),
    "2677-1160": (2022, "3893eb642380e03fea2bc2800f41ed46bc4622bf2c83ef95c246e5b8ac2ea8a0"),
    "2678-1160": (2022, "b413edad14638b400b68569030f9abd840be201463bbe1b1095f3f69f66476a5"),
    "2679-1160": (2022, "b4f3134dc7d47d348b99988c33f0f20e61b0b31c4852328b4aac95ae8c6d3122"),
    "2680-1160": (2022, "640dcb3517af1c25bb3b24d116c9bed8d9d88ee1aeed414663cfdc34d7a4dd60"),
    "2681-1160": (2022, "b3f03230548cdcabb88c89091c2154a612ff82c0df3b06cce3b39aff315ec81a"),
    "2681-1161": (2022, "562562170ca2ec86a2cdc2c3cc30a97adf2b2a076257dfd967d9b6a4142257d0"),
    "2674-1158": (2024, "23513cc693578a26e932a96c37f9dafb18c6ae6dc7b09aecab7eed84cd679431"),
    "2675-1158": (2024, "fe378887a187486eae77853be9938c9441c04d433f2ddf320eaa9dedfce02398"),
    "2680-1238": (2026, "02755f7aa916b42791d55e1bf9df29077e07c75a9427aa6e0e38d29016bacf28"),
    "2681-1238": (2026, "994a111137cdcae0bc8f378628752e147893cecc0ca129dc71174b67f5f1b36c"),
    "2681-1239": (2026, "c80b0370c6353eabc2e5c8c0a2c0bcd6f5e77c0b3779cc1366172747cfadcaf6"),
    "2682-1238": (2026, "51a0ec169a508db69a59651a4155883cccabda081cd1b6a51fcb577ca932c53e"),
    "2682-1239": (2026, "a063cc17de7f32b6f53b7dd3e5e1e39d9c6a399ea68daa88c754f5d2c39c8a0d"),
    "2683-1246": (2026, "bb5f390741b52f34ec6d260a6cf6cf64523812aca5aafd1d882d211c636e985a"),
    "2684-1244": (2026, "8c1daf9a4eb2d1a8c383df3d7bed57ec0c8fdd46ad0d3e6aa9b7801c08435ad6"),
    "2684-1245": (2026, "dce32796525404267ed7bfd38ac9535a4c578d2c8be3c68504dc53ec0425981c"),
    "2684-1246": (2026, "7d23cffdd2a19b98c4509064d3f0887d317c51663d148d556ff3dc3f42e989bb"),
    "2685-1242": (2026, "74900de2b57c4ec6695aa53dc5cdc3e7ca33b2e60cc9f27414498919ce6dd719"),
    "2685-1243": (2026, "a0d6673909658c4cbdd2fa93e1446447d4f1ad95ecf4684f9e613adc8fea20ea"),
    "2685-1244": (2026, "be5168cc34bc06a685f093b120acbaebc98c1e8eb5eba84b244ec9aaeb8336d3"),
    "2686-1241": (2026, "3ef64bb2dccd72c77cce3c099371bbd8c971ef6f75d8b2e3765247cfef368442"),
    "2686-1242": (2026, "67b3be6a4a6dcb4aa92413505bbbd638eca75d7df4f7ac5d190ab381ed5e8441"),
    "2537-1150": (2021, "ee70461b9bc4777d09b0461717ed3ee93e6bd6cf6aa2edee944f5ecb10a2ca30"),
    "2537-1151": (2021, "96306575927c81c5f803b1de102c48091840f6c055bfb7fe055eec8e1d6f595a"),
    "2538-1150": (2021, "6c17a5a71de14bfc349885b4aa563afd009639eb8341a30f3acef1bee3d8aa78"),
    "2539-1150": (2021, "f85412c08efdb5b9cc9f07a61e952a3fbd6a302b71b5d61f25f3af1f52625f3d"),
    "2540-1150": (2021, "af270a82f9c82c0a5338104acfa3fe25d5861e8e0bdfb99bb400f80853075255"),
    "2541-1150": (2021, "3b2ee49482d0d04211bc758c0411fb41a975a66486fdcec3044dd91cafc48c69"),
    "2542-1150": (2021, "2d8a4c4ca721b59264ae513609586ab076c82cd5001a00815bd63a7d38bbb768"),
    "2543-1149": (2021, "64e616f9fb0f6a8688199e4a31c4c4a3daf561143db44dfb24acbacd4ba13452"),
    "2543-1150": (2021, "cc0c7f8fd2471b1ab825d398bef777442fe025b1411a50537a063ec53b15f797"),
    "2544-1148": (2021, "09aeb24bcbdd4510fe9a0c96b9ce41209f9e941adddd2ca6e7737109c1ad5ea1"),
    "2544-1149": (2021, "9a37e1bb60021b23b7f3f5e36b42b0a8c0df5fd6f141c68114708c473cde2fc7"),
    "2545-1148": (2021, "be6574b12ed1a75f5a4c6ba75eb4902981770a4da4e00f6126fbb22ea90980c7"),
    "2546-1148": (2021, "70a6a23d1186d252876d10196823ce606a495c3dc54556e4ddd0ea090205d947"),
    "2546-1149": (2021, "f361105db8b01fd6ba5ac018bbcaba20cc0e1cd36a098259a3857d584e3ecbf4"),
    "2547-1147": (2021, "91cb76771bfd4095485f1e810b24a3c6cc368bde522f0f40e0ceaf853beb45bb"),
    "2547-1148": (2021, "0f01207cef3de74563bdd44b58a4325fc9db11fc477143b143f1537e7ce65fff"),
    "2548-1147": (2021, "f245a044738ced249b73d96285fb0d64bf51a58222c96870aedc221ac0fda46c"),
    "2549-1147": (2021, "a3a52928fb3f41c0c48aa01da8f3173720eae2b9b2c511e56a8ad1adf4949009"),
    "2550-1146": (2021, "37d6b22c7c1f9be95430800afda6d61f20155abe8fbf4a6c3c79059fcf0c62df"),
    "2550-1147": (2021, "3d6a0b9616b231cf03de3199b55f22565d4346703cdbacc028a82db5eb0f6644"),
    "2551-1146": (2021, "feb0c564860a193dd36c8d92d64a85c056ddc143650d05f6670fd14fee05172c"),
    "2552-1146": (2021, "2e6dda6a9ec1bcf1f5a03c8b687ae89cf3003d47caecd4d7ae941f725a0868ee"),
    "2553-1145": (2021, "0eabfc0819d9ddc8bea882b6669d23a34c1422ec53f33613ff301bb7100198a8"),
    "2553-1146": (2021, "2ed24bf9a1123075aa5cce5788366f13b25fa3b008db731f671b368ba133b7f3"),
    "2554-1145": (2021, "5165f5739ad883ad4223667a5295ad5bc9d49360ee53a1deba239df45fac35f2"),
    "2555-1144": (2021, "0d7a55c4488cf2f6a084d59480870c3c629fc350b2f61eeda2342e387145351b"),
    "2555-1145": (2021, "9fe614d24543493daa85ebdc6beff92c45b18874af239113a24c3df927a682e9"),
    "2556-1143": (2021, "5f094c4deb19e01c8b00afa5240bdf3d104f5fb2d5841fde3c34090a4a292153"),
    "2556-1144": (2021, "087cbf207641da37863054022028a2f6c0b24567ce3f043427d350414a75bbda"),
    "2557-1143": (2021, "ef3a9a4cf830d5006e5481fd8b0f4129dba4339f4b6957297a2887029e952a5c"),
    "2558-1143": (2021, "4e373ef65a5d4987b45a72cfa157bcf13d421783e755ba8834c202ba643ea189"),
    "2559-1142": (2021, "08761386326748f258ae73ea704b296760c8db545f27283ba8939e8d885c0690"),
    "2559-1143": (2021, "5f0598eea4247f2d30ff20fad52679e1ae9586b152d44309ac8e56cbfaa67c3a"),
    "2560-1140": (2021, "52e9e06c7cadb0bcd0fa995f795848c090077d4396199cee493fe4bb6ee8673c"),
    "2560-1141": (2021, "750609d67ac2751f9c3da76665795c88d231261059062b07cb604ba7f22bdfd2"),
    "2560-1142": (2021, "d5ffab4943ccae3f81e76f63093f0d18253c76f0721f8d93d92d1dc9fdf1b415"),
    "2569-1217": (2025, "e6810469bfcd61bf1e447f0e5102c82cffbebad0331b42455b6ab6e74bb3e4ca"),
    "2569-1218": (2025, "5c03c12b9a889a8d7ed91bed96c54170a311c9b85ea1780fdbb334be86d12e8d"),
    "2569-1219": (2025, "97481f3d0ace0d780c18433ece3c3daa29fa37bec463f2bdb27dd09924712beb"),
    "2570-1218": (2025, "281a2e1611535ad8ad122390f9c3e5349837b231fd140c77b9413a306cb9012a"),
    "2570-1219": (2025, "2cded9ef0e506d5c2ece0cf286c3ec83fa8f9f9c78ef3e8ec14a802324d57b65"),
    "2571-1210": (2025, "755ea793945f25b4f18c0f2ff572e6d026215e0afde9868be66699d1ded0ea4e"),
    "2571-1211": (2021, "28807f5747bd51b982cf70022d511785d5a4c30e98a6eb5ecc42dbac3f08c424"),
    "2571-1214": (2021, "f198b6b195a8aa9d279f25e4b6426c53e9c0e1a97f3b8f182bf4497fca83c6a5"),
    "2571-1215": (2021, "5c1fc062bcd1d0b399e38719f3883412606f76df08eacdfe68c4bbc4e26ef47e"),
    "2571-1216": (2025, "8ff121b3b9f85c74f65ae1c13300734a5ff5ae9e39bc5deca7304eb2656835fb"),
    "2571-1217": (2025, "b11eb35bbf1fa910457024033b6271692bcda8aafac21ca536de024ce9399714"),
    "2571-1218": (2025, "126271735b5a8a1d8c337ce858f18daf01de6606bf743852cf4edb6551a46d66"),
    "2572-1209": (2025, "20b1db31774b735e952d3605e7de7351bed0e90eb45912ff1753238c9c1d1543"),
    "2572-1210": (2025, "c8041d1da6510efe99b583a0660b8dc49ff8f2f00b3b99730f5863daf5649278"),
    "2572-1211": (2025, "5f9cea7b3c380d92fd6e4949b2f482341ff216dbbc60d77a288d8c5db9739c88"),
    "2572-1212": (2025, "01730ad5dae09f9825c10e3b0b513e87ab0a8f1c3a809e01acbcabc0dfba9e29"),
    "2572-1213": (2025, "cafcae3732cd468801945131e55b5cf64f818823c026dedc49b6b1c2f116bc92"),
    "2572-1214": (2025, "e56d820710e59d5e8555b60368f1df6c17f6566ee6ce9751972bd327106bc76e"),
    "2572-1217": (2025, "0df323c895c2e64a65fb76874d2b99251a16f752b31fc84aeb82118705ad67be"),
    "2572-1218": (2025, "48c9d384f6b59e6841da30f64b1ec13a1f0dda3987443c3d7199e86a6ff16873"),
    "2573-1210": (2025, "d8c66a9ba1d47f52ac019f42ac5fa70d56cbf0351fbd983495dfabeb79685569"),
    "2573-1212": (2025, "17eec2b3b7f5071380cfdc641296d8bd90cc7783b9751cac1c717a3dddda0c6a"),
    "2573-1213": (2025, "f36221709192539647ccc7ccc8dd91c6c9952c6995b10d5deb25eef9df2484a8"),
    "2573-1218": (2025, "8cb0809d9da2abdcba075abe5f9e2a6c66cd14a866951c84b6173724f8ba8b67"),
    "2574-1209": (2025, "b0b4b1c54df369daa99600ee8ec9d368ed10da75bb9d266ea7ed0613961b4322"),
    "2574-1210": (2025, "1a3415dc4059c2d802da77f2ea948948672290792115bf1e6571ca18aeb0f648"),
    "2574-1212": (2025, "1a63d458d08c0133d30c176cdfec7767038438aca5d3839ca3591e1457725986"),
    "2574-1213": (2025, "8bfe542d7deb2e19e7f83445a53ed5f17bc732586a6d9627f6dc90917a0b8453"),
    "2575-1209": (2025, "5a4159c6cfe5b7a9d5723edd4846789bc3dbe89c47070628e8b58590a21efa69"),
    "2575-1213": (2025, "3f2dddf43579c0c72045b7d3a99fd7e96af9cd56e2f6a26febd2a9db4e4c63f5"),
    "2575-1214": (2025, "8e3dd207ebe734fe3bb0de1155570ed0c750b29ee6deba43c01d0d01115309ae"),
    "2576-1209": (2025, "e0350446647e4d9f3ac8643b4bd9ae0d4fd3ba6e3d87f37feffa649ed438d087"),
    "2576-1210": (2025, "a5219887e04234f56017ba39557b982bff340b0d14d746e96c3783f30c78c92a"),
    "2576-1214": (2025, "5c3366efb0ad50bf30256affdfcbd95dcefb327b8a49c6d51a44fed40f4f6192"),
    "2577-1210": (2025, "c7b8b8ff873b8779e7f35fd727caf5448733e8e623ce218a2f138f3d841e8f50"),
    "2577-1214": (2025, "aadd084b31d4517c9be83afdea77026f618f83a971749a0f8bb6b45f27a3ddb6"),
    "2577-1215": (2025, "0da09b600061703882dff51974ad2ddf5c0b56c2319eaa40dc7885726e451aa3"),
    "2578-1210": (2025, "9d65f9c4a0ea3857319d60eaea87bd18937dc2b9afa69c56ec9aacae2504afab"),
    "2578-1215": (2025, "10dc0a6d664915d3f706ec5479383de727a3b439dd9895e9bc3dbd31a61ea137"),
    "2578-1216": (2025, "44c0240e3b35d2188e2bce6bef3ff41cc8e15c850980ec0692a82f6be940190c"),
    "2579-1210": (2025, "e347303d3dbcc776590c7710c8ee577590f3a88132de4643640b32bc18747e6e"),
    "2579-1216": (2025, "56d1c7db07b45e6d4b7de87322dc321b77396bb7d648dae57a8eabdd63475a70"),
    "2580-1210": (2025, "83b4015697d236a13ce595d8782899986ad296e8f25c75c151b6e03563d42524"),
    "2580-1211": (2025, "6a2ce4acc49bc06d98c335547cbc5a14c27631b929bba5935d43c1bc733bc906"),
    "2580-1212": (2025, "f20d0319b38042740db8f4ecc5c6b92cfb36aabf2df639bc9301521c9c197357"),
    "2580-1216": (2025, "b703364f80161e8578672ed87ad893d9a2bee2583b6f1488fd7312a19dd1d4d6"),
    "2580-1217": (2025, "5a3ae6aadc6df20bbd54c62a3f7e9aec0a0c8f2255d089f6280af68a62ff01d7"),
    "2581-1212": (2025, "91c2fadadfc1164bde8af1c6b3a59c7b462b904d0398e29816bca0e2e8e40784"),
    "2581-1213": (2025, "b35b2f1e49bcd387b5a01c3c5230303f80d88e1df8e63fbede9d17db8b7b7418"),
    "2581-1217": (2025, "08107ec384188f195289c74c5558bdd229c7dc69d196bf8bc842a373b57fa9f6"),
    "2581-1218": (2025, "19e44b9a54130418dd40155089897f33d24af32a6c2481599547d1deb5cb9e2b"),
    "2582-1213": (2025, "088adc70832b3e874acaae9a19e08313069b424a9e691e76d685faa8e9a7ac3b"),
    "2582-1214": (2025, "f1dc0be85e47596d00b3f02b6a1c846a2d324f5e41548de6ab15e68e432167ad"),
    "2582-1215": (2025, "75478ae84839a70d72a92d0d1ce4307ba1098fa00430df6108c9b5edcce10dcf"),
    "2582-1216": (2025, "995cef4cd5dfd5337522d318af5d0c8ed246fe5aef31fdba96943b10e78366ec"),
    "2582-1218": (2025, "7c5fe75a8d7ff20c8ce2dff7a72370d9681bd76b8b043b028c2dced3de1bbec3"),
    "2582-1219": (2025, "750e97c684570ce139c481bb109d00fc7994fdc97a2d0ea2a367390ba2a64260"),
    "2583-1215": (2025, "0f46236aff8f46bfd8692132e96456c021aca5721f55c8ef89f777cba301439f"),
    "2583-1216": (2025, "ccb5d6cc391edb10348eb8e30211169e531168b516e822f8a69f195f7bd886a0"),
    "2583-1217": (2025, "de0562668058beeeb748d1686cda3f10c67609d1976ad1354f344a914156b523"),
    "2583-1219": (2025, "197a8a5ec88c653913556353b69e7b93c65018fd3dbbd25b7c79de8ec9224a38"),
    "2583-1220": (2025, "ea09d3e1013932ca2803a72598efb751f0ea43280b1d5819a84927dc5df291d6"),
    "2584-1217": (2025, "0dcfc1e59c9130721aa6152ba15e96f2a0829824974dd7c5afd540ad6f0f382c"),
    "2584-1218": (2025, "73d9e84b9ce9d935de8ff4750bd883b3ae8295f9c987c2793f95550190b3aeca"),
    "2584-1219": (2025, "72823f5016c98da31e14974defd252e56b59133fc4a066b5d4f548f51e00526d"),
    "2584-1220": (2025, "8060c0aebafe42c6a6d50fa20c87b58d443cae1df4badd08063490a39ed59c6d"),
    "2585-1220": (2025, "6d4890c071634f6ae2849ebab582116aff14a33222b81114838e364bcdb7269a"),
    "2650-1167": (2025, "ea3c6fa0088a4f777b5de58bad38aabe7166a21554585f4e39dbe5674d5d0f8d"),
    "2651-1167": (2025, "457f5b22c0a858052324953b9232ee6f120157b187dba5f98f776de692c489bf"),
    "2651-1168": (2025, "3ec09cbe934144a4e38fa153dbd5a410709bc4c8087deaf1e243ae6b8ac59f2d"),
    "2652-1168": (2025, "78d776e6108765759cb6180bbb631278bb2f68b3e474d7a1c79a34dfb22cb0fa"),
    "2652-1169": (2025, "ec7ed39bb3a638647811274da13546162c9e6b79d3f0e731af8040b5d8d6822b"),
    "2653-1169": (2025, "88dc440eece0513e57c13d0c03b235a9b7aec259942a17ad42105771375c709a"),
    "2654-1169": (2025, "e132ca4215851b102d8bf5746f1e9e7ff2ad8b7ffcfeeac875ba66fa6dca64c8"),
    "2654-1170": (2025, "384b9021c84f9489c04dc4484c75ef82b6a2ff5e207ccf3b66477e8a199380b2"),
    "2655-1170": (2025, "d9e23167415066f62d9208f40192bb7c6894b6488080373ba614ce295bd6242e"),
    "2655-1171": (2025, "8e1ea657d7c7b4694b2855a5588e79a73a4e997cbcb2bfcb7ddaa872c661aabc"),
    "2656-1171": (2025, "79433dfd9bd2c4f20debbe450fa042186195f9763128c03a62e64bb29459f2da"),
    "2656-1172": (2025, "212f711173476206e8052a19bb53831c5e66ae59da1b1a97379c4fdb3b38800e"),
    "2656-1173": (2025, "f92d2cd948ceac3d9f64053d3e15c28ece8ae1a0e3ebe40d37aca4971f4933b7"),
    "2656-1175": (2025, "0b846a99f55e2b0b2b4c0f38a80a3d900e1fe89a2b0c66f504c88a3af48f17aa"),
    "2657-1173": (2025, "4e408695a5b4ac5fb041cde15648ad1b24c7e7f40689b28470a9acf4529253ef"),
    "2657-1174": (2025, "c6b1d3f6841520e55ed6a4d6f8cd7fbf44608bd21daa6e0179845352ab9c69c3"),
    "2657-1175": (2025, "2585e8d419a02f390648579b02fdc5677bccc106d9d97c620ea4b38d890281da"),
    "2686-1155": (2022, "cc72ab8cfb7ce259326a1d7d56a4e14fcacdce846e21a657eaaff2fa352e515b"),
    "2686-1156": (2022, "f23c1bca552b4bb18691483ccc11b40e9ed83207e1a97bff82de13c23f200583"),
    "2687-1153": (2022, "e379b9642e3a1d9d0969b61c0da85f2847c9c1a9e4e3d105f2f66ca84f44e116"),
    "2687-1154": (2022, "48f1e719acbc8285564d30abee945eb8ce579df4bb67f60c42e2e5b50e6cadb2"),
    "2687-1155": (2022, "9b6f09805ee79590ee4525415aca2092d57c19fa6f0093b3e1cc619530dfb83c"),
    "2688-1153": (2022, "ccaa9a76ad780894446619701eb7d70b2c7c10d310e8748815e326ad8956dbdf"),
    "2688-1154": (2022, "57f61190a46b4f33870709f2c7e671c38f8827f4a01827a77440c2ab71ab5a20"),
    "2689-1153": (2022, "76a7dc7a4454111bdfb76e89a2971b90e4b8e76da40fdd0f16dfa19866d89fce"),
}

# SHA-256 of the MDT05 squares as Spain's coverage service gave them on 2026-12-29. Keys: south-west corner in km.
SQUARES = {
    "612-3200": "dda2dbed72c30ac3577abf9beec2d5c3c449b9f463c298822f4aa7ce8116e843",
    "612-3202": "4c382d5e81b10c256cc25c9e0fd9ea02dbf01c9dbdd01cc943cdf9e7aa6f3b3b",
    "612-3204": "b182e95e26384f28d0bd1799fb1757026a9e98106e1896f78ca53b067bcbf125",
    "614-3200": "fe1a0eb9b2ad539acdd834e3f62d7722864744a8fc33468151cb3b7ead8c315d",
    "614-3202": "77d70245147eece749c962ebc662a3b02049c1ebe77c49222d077dfad9eb8034",
    "614-3204": "dbbcb93ea5e4aad84566c915a5f7a9eb43a0d8254f77c63ab39794c9b370d04d",
    "614-3206": "e25c0f697ace380efca20abc982aade1272b23817237b46061ebd34a7b20e1d0",
    "616-3200": "e53da5d86ddad044630c4bf5e64a094b6bde3b0378880f9ab9d8213da0fbd723",
    "616-3202": "d80a23d0b80ac3a9ba699a991030fdca4655e0334f83c280a191d832a8ebf431",
    "616-3204": "1b7d24ea9ff63c33f382b00bdafb03c0182acfc992c0ad04d415b8dd7d2ff2bd",
    "618-3202": "24c0f56e460dc17d4b82a28b5cff87a73a2ecc01e4b181fb05d26cc661b39323",
    "618-3204": "5aeec448485064f8b966b5dc7a29bec2bde72a6c3336fe096958b134ee17b0cf",
    "620-3202": "42f97b646ca0e5990d4b9a634cb1abf720d9475bf983260ede1fbba7b646b94f",
    "620-3204": "1decc0badda46e01c956892c6548581953461da7f14bf8a8cd3f39d5dc6a921a",
    "622-3200": "4a149a27ef087358bd9e33fb80434971bae71131a0737f0ce3a4c511f4f6209d",
    "622-3202": "b176be6debbf0513ea91c54d990755ee51f70bb808cb0724a716841c45fb2905",
    "622-3204": "8a79448018e86ae79257f4669f017f8117f68b995dd368bdfbdb590ad4b97056",
    "622-3206": "c58d3c2cd030ce3c9abcf0d0d8f3ac67dc8655c276fe37b9d70a47331bcc8e32",
    "622-3208": "ee778b7aeac5eaa3445f91d20f0ade0404f69ccd83de4a52d6071579386a3129",
    "622-3210": "7e491818e91d37518fa38f9af056712148fddcfda6fea7e484b392cba1e8a5ed",
    "624-3200": "4b573748360dd280b9a4f4833c6d8e10c4d18fdbbbfbfb8f3f9ce65e44e32f47",
    "624-3202": "ce57dc00ed51d10c668b350af2c3456c9ee9c7f652db0978021a618f618146a5",
    "624-3210": "3e4a3847a74214d1ff29894a1331b40d4d6eed1d813c49fa7e654dae17c1d7d3",
    "624-3212": "c844d170d12c8ba5c044f0c913dde9948acb18de673999d877029ec332d5658e",
    "626-3198": "bce47ac555e31cac85dbe43a15f37b36d953446ac4179ebf8d3e9d6b743d85af",
    "626-3200": "26eb0ca933449586c4c6846407fc5af99250ce71bfaf62579ff6634cb4ed5969",
    "626-3202": "2690ace5f77d773119ea652c8443e838b34fec541c84d00aeb3c702982c172e8",
    "626-3204": "33ac9899008b7ab9dc85a975207ca9565331a89e567323c646b4d27dc2eb09f0",
    "626-3206": "f313213c99855063b0fd6bb58cafc2923e9c43a7c0c7e19fa2d3bd39efe19bb4",
    "626-3212": "d82e9c9629607c0f012891404dc1ed0169532840b7f1791109262148827d9d0b",
    "628-3198": "a8575e91f4357b53654703b9512cab545da6ee472f9217324a9c0ff97f978bcc",
    "628-3200": "d61c582bec57d77b827c79bfae985741852d2d092835daf8353ed532045b818e",
    "628-3202": "61dfcd9e70e0315731a62f44ebedf142016cadd79b105ef81462b4119cdad072",
    "628-3204": "8aeb525fe9a6e816b4a43e9c03e6be215ccbf773892631599d1a8b702b928818",
    "628-3206": "08799512a5263a1ece9f49ee6d439519f28f9d7a833a7788c66d500d334d67fc",
    "628-3212": "c9ae46a638f095ed137bd3629f927751e254535ede07f087f4c7a4f9e5f1dfdf",
    "628-3214": "cacfbfba4edd19dde8504a587c98517d86647dd202147398060c3c9a34d46401",
    "628-3216": "f550e4a577ffac43e161ad75acebae2208635a52dd2cecafadf68a6ba4423674",
    "628-3218": "9d2837357c0811527527162f1ee3ffb1aeca2f48aee47971cbaff2ba7b5554df",
    "628-3220": "751f446d3d76f7229faa8ed23233b31f46de6cfff6c2e9e6bd6278aecf748a5d",
    "630-3198": "73848094ff36543d6144971fe16d6d8eafb59f04ad76292f3c3ab25e5013a746",
    "630-3200": "4949990182fa2ae04de0933bef95129771dbdcceb2dc3fa8082419f3ceb6b401",
    "630-3202": "0dadcad75799948acd0dfc1d73bee2097cbbfdaa864889fee5c25c2c2e4b7e9c",
    "630-3204": "6eccb3ae2574a156166cc277ebdcb873c4b4ed6ace7d8d49ee6f310ee2e15642",
    "630-3206": "5496e1bfdcc484e73b04048ce2e7a3578509696e7e2d04c4778abe0473358385",
    "630-3208": "8235f770944ff7b9dc91db0d3170ce21bf5ebdc50830256b91ed7bcd59e978a4",
    "630-3220": "41c48da116ce8b9cbd98a4ee5f0254bb07def41b1d95a40b6794388828bf88bd",
    "632-3198": "c9f61fcb2e00d17fe8c5bff4fc5805bf4a4d423967fa23cbd3137a3e0bcb6983",
    "632-3200": "957f4e6a3066a27ea9c0929cb61145aa54d1df501affbc534f18ebbc3ffd095b",
    "632-3202": "73e894d67d8127cb4906a0f7cb53564bdf6cc34d1846181093c942e1d4a2d844",
    "632-3208": "4542b403d16db789f12d39ff36974c502ffd848cac5cc2aaced88c88f590179d",
    "632-3218": "d8eff6efa8731996eec8c17070bd4bf71d672c8fe5ca3527dcca714b42e667e9",
    "632-3220": "5c67b1e6e4abbffcf812fe0abea1eacd08169280fc4d21b8f7e582f38741b470",
    "634-3200": "1513e3df615b85b86f734a30e41107323359d6fbd14d2bdd5428b122a6cb7605",
    "634-3202": "080e5e8307244b5b5ea6f69155ad40754c5f2cc73b8d2f10e228fd27453c3c20",
    "634-3208": "ab5eefa676796c132d3279c6db044b45cbc0fa81f0e39b1ae5b83d20b738deef",
    "634-3210": "6ade885ce748cb3ab077877849c4de72b881f7a42d249549433a205dad134ad2",
    "634-3218": "0f686b5c503e96cc8e23c99017cb7d1006ec1710fe6a2f5bfa2c6197bcb95e2c",
    "634-3220": "cc1f168bb5129113b53313845f581b1a039be48cd670dcc5298ac28867c72f6e",
    "636-3210": "6bf8a932036b68ccceb4b4b3b063a1c9992b37d602e1d1710b01349e7672bfde",
    "636-3212": "9180e21827e149144a1b13440165e940b8939f1a674390844369c4d477b6855b",
    "636-3214": "f6ed2ce0b27663fe3fee54c19cbb1cc2b8d0a478f7c8a7f00a26af5d8a6a74e5",
    "636-3216": "0879eba903b696716e1ab26fe1a8537200e7209d82fb93e85bc327ee3e8669b4",
    "636-3220": "486162c862c1338ee7031979c445ffdc8d8fb8a95dac88f59fcb15fcc8fbd42d",
    "638-3212": "577c328434822343e13b7d0afc19b96a2e4353ee2feae39e50bcd534239cfadb",
    "638-3214": "baa9584e5db44ec7ba623062738325e26c4190b439d3d7f6a5f6828143790bd1",
    "638-3216": "39c9804473f92f7feb1570dedd5a6e91f28becebb1c787924598ca9a1a7860c1",
    "638-3218": "e7dff4967b55f35f0d56f466e3362c5807af2ecf34ca4c5e47fdce76b62592eb",
    "638-3220": "a4241d6f18e69758174598a4567f8879f4a0043a9b68fba4fc7032aa39768d80",
    "640-3210": "d2252b4f10cef65f82e4ce992dabb322b4bacac5954b176d00570d7b045ba660",
    "640-3212": "22a465e645c8a3bd12d90c5d26e68edf6d63605465fa6aa52d92ba475eb42a06",
    "640-3214": "5c4995006336a2badd71d1c5bcc45c89830bf25024bca3d6af67a167d6359fed",
    "640-3216": "ffc1139394292758d4afe4feb420892d55b3be8a78bbf0061527c5cf4112c598",
    "640-3218": "6b4d5c2d0da14828fc79953074a247d1387b47e4affdc5bc1c6dcdfb7796461c",
    "640-3220": "0638b16d4fef6e8839ae686c67c4a7a6ff24df765344309d0fb20f95a0b8435c",
    "642-3210": "6e97769e485c9b4c9719e3f4b5b1711241d5b2952c0d324377131ea4e75c09df",
    "642-3212": "6bd4bc5fb9a84fb9c9d075be8a0a7352401632ae2614c6a85dbb1b4bb1ae9c64",
    "642-3216": "2782e3388051c06f564ae537e5fdc064e86d4d941d3dc85b42d32ab610d77e03",
    "642-3218": "3f20696cfbd86e56b07ab7f5d8312ee1f4f81b115e7b34764b52ea6ad3d9f62a",
    "644-3212": "240c35681fa347010987b0b265aa46793f03e5f9c84edce0d8c66224e6359d69",
    "644-3214": "6a3106c845997c9a9c8fafa614435b5f9fe46f800b2badfd8f2b8f9f7ca8138a",
    "644-3218": "390a26390bf68f186dd4635bf49c863621008963a8388205e25b5254492739b6",
    "644-3220": "09f413440891eeb80184adc3cd518aeccea7520eedbfbb22991e3b0c68ad390c",
    "644-3222": "b286d89a49242772bf90a7e3e15c99121a94c2bfe8091ee38b76d1bca50ebaf3",
    "644-3224": "c56dc22b6cae6164705610cfef8a1919aeabeb1489204fa72532fcd20a6b7607",
    "646-3214": "371b03f48d9f69eab65b6a33b23375722d160900a9b7737a3d97c0a3318cbb99",
    "646-3216": "c63e0a0dc416da105fd26afe3530350b47a81b297361dcb42573a64bd7181aec",
    "646-3218": "2ef47e745abcfd52f609456ed979a4f45cda0ce3625cf6a10fbcec28f154fbdc",
    "646-3224": "d147eef533cf2d65b5307d2321a93783d859cc9e72576442aea072d812b1f087",
    "646-3226": "670b66381d5b73aea14064aec4b2b5955269ea493af7552ce7b3862885137770",
    "646-3228": "8ca61dbe2d404ac2eb4814a14d598269db5984b3a0a24b220c8271e70bc7951b",
    "646-3230": "b14c09d669ca3a75d6c1960fe637a40a774d48ca18c9440cd1271a67682af44d",
    "646-3232": "d9ff3a966a9343d7c319ec3215e5ef03b2af2b1d1c36c90ca5bcad04388ecb92",
    "648-3218": "49f532208896c8916faaa5f12ee47a7afe0e8dabde8087415edbaa3aa20fa601",
    "648-3220": "99ae53002f6fd4bd834d8617c5d20ef55defc6a59e723f811b319eb0d3cd29bb",
    "648-3222": "4725e1b8e6a781caa6ccfbd794a144b26e09e372b392a3a54330541a704a0e08",
    "648-3224": "02512eaa58bdd99b67c28970dfaedba8db5ce5ee7ed84650844789d83bbe6411",
    "648-3226": "ff2f2891a7e120deb7e2bd061bec14769abf978f10a97e5a260db89a8ba1e8f1",
    "648-3228": "80ca35395a269d426d30892b4cd2d68645649a632f9623f0c07b11e57b2a3eeb",
    "648-3230": "c345be8713d0520ecd5f1a6c23f8e2ec2830884027854a599d021eaf8abc0d42",
    "650-3224": "9d536dd85e728f122769ca4d2a6046492910e6c3d5f1092d2908138dbe6c7e1f",
    "650-3226": "aac5cab9649aabea1a6a6abf91f8f02c979231d9c10e97533f1c46ff144a5061",
}

# OSM geometry only, © OpenStreetMap contributors, ODbL 1.0. See SOURCES.md.
# BRouter 2026-12-13, encoded polyline at 1e-6 degrees, latitude first.
ROADS = {
    "zurich": (
        'md_jyAwihhOgCcP}B{Vi@cFe@mE_@yCgAeBcD{No@uB}B{Fm@sBc@iCwNa{AKwAR}ARaLp@iCnBcDpBqB|PoLbHwEZ'
        'yISwAOaB?o@?m@@mA@gB?s@@a@?y@?u@@k@aC_BoA_CqGkScB{EaAeBb@oArE{Ine@ep@@aCzAwBlGyMnCqEjKeOzK'
        '{N|B{CjBkCv@w@|KiJtGmFpSoPxPyNnO{N^UbBwB`DFfBq@nWoTlAeAh@{@fA}ErBqC|JyInBaBtD_DlNmLfFcE|E{'
        'DbBuAnBcBdQqNf[yWnAeAl@e@pVkSdBwArZsVzCeC|A{AlBaBrBeBrBgBdPsMnYcV|BkBxYiVjQyNtMuKjAaAxHuGp'
        'EKvAo@jTmSrAoAb@sAVuDtEaEjBeBhNuMpCkClF_FdLiKx@{@hAiAjAiAXWfQ_Pd\\e[fD{ChOqNvAuAzGuGbCaCzAy'
        'AlAsApI_ItAsA|FoFdD}CfN_NrTmSbD_DrBmBrK}JvJeJt@s@fV}TlCeCdHsGlAgAfAeAhKoJ`DuCvQoPzEuEbI{Gv'
        'CqBrHyCbFcAdAQzBe@`g@wOj@XhExBrBlBtCtC|@pBl@fBhz@c{@tADd@_@jB}AtC_DfGwGhF{FhDgHpZeZnJuIfSm'
        'P`CuAnO{KtP{D|J}Dl@}BpIqExHcGbCyB~AuAxNwPhPkSnR_YrAeDlBkDJsGl@kD`AsBf@uFp^ic@`QeSrA{ArXs[`'
        'ZuW~FuG~s@w^fNsElMyCbN{Arn@aE`SwAv[aBdqAgIdS}AjEk@lDe@vOkDtFgB`SoIr{@ua@vT{I~VaGrUuEpEaAbk'
        '@iLlHoBvFkCnEyCbMwMrE_FpQeTjMmOt\\kZd[uQ`VaIvO_D~IiBbR_CrPmDrI}CxIwDfImDtbBkaAdF}CnIyD~IkCf'
        'MuBzToAb\\}A~BMrMu@lLmBfASpEqAfSuGxFsCxGqDtDeCv@g@zHaFtPsM~D}CzYmVf\\yXhg@sf@jKcMjHmLnOaZvC_'
        'FtE{H`FmFnLeHvP}J|NaIpS_L~LgH`GuCdLwC`J}BpBe@`GqAli@uLpKgC~ZmH|f@_MxJkCxAa@zN}DbFsAxQwDnH}'
        'AoH|AyQvDcFrA{N|DyA`@yJjC}f@~L_[lHqKfCmi@tLaGpAqBd@aJ|BeLvCaGtC_MfHqS~K}N`IwP|JoLdHaFlFuEz'
        'HwC~EoO`ZkHlLkKbMig@rf@g\\xX{YlV_E|CuPrM{H`Fw@f@uDdCyGpDyFrCgStGqEpAgARmLlBsMt@_CLc\\|A{TnAg'
        'MtB_JjCoIxDeF|CubBjaAgIlDyIvDsI|CsPlDcR~B_JhBwO~CaV`Ie[tQu\\jZkMlOqQdTsE~EcMvMoExCwFjCmHnBc'
        'k@hLqE`AsUtE_W`GwTzIs{@ta@aSnIuFfBwOjDmDd@kEj@eS|AeqAfIGiCA_@kAm]GoG@kBgR?kp@}@gSp@iJ|@{Ep'
        'AcCp@kQ~FgOzH{LvJyUdTmSvSkx@d{@{EM_BvBkJ`M_Zt[iIdKuEzE}CxBeCnAqb@hS}QjNahA|aAqiAjcAsR~P}Nr'
        'MeVbSsAnAgk@li@iEnFuDhF_ChE_A|B_DlHe@fA}@jAc@xAm@pHEn@sHxCwCpBcIzG{EtEwQnPaDtCiKnJgAdAmAfA'
        'eHrGmCdCgV|Tu@r@wJdJsK|JsBlBcD~CsTlSgN~MeD|C}FnFuArAqI~HmArA{AxAcC`C{GtGwAtAiOpNgDzCe\\d[gQ'
        '~OYVkAhAiAhAy@z@eLhKmF~EqCjCiNtMkBdBuE`EwBpBiJxIeJvIm@h@oFtEyHtGkA`AuMtKkQxNyYhV}BjBoYbVeP'
        'rMsBfBsBdBmB`B}AzA{CdCsZrVeBvAqVjSm@d@oAdAg[xWeQpNoBbBcBtA}EzDgFbEmNlLuD~CoB`B}JxIsBpCsDbB'
        'cZvVmAhAsBrCcBvB_@ToOzNyPxNqSnPuGlF}KhJw@v@kBjC}BzC{KzNkKdOoCpEmGxM{AvByCHsJ~K_]~d@qD`FW\\P'
        'nAjBlBd@d@h@D`AdBbBzEpGjSnA~B`C~AAj@?t@?x@A`@?r@AfBAlA?l@?n@N`BRvA[xIcHvE}PnLqBpBoBbDq@hCS'
        '`LS|AJvAvN`{Ab@hCl@rB|BzFn@tBbDzNfAdB^xCd@lEh@bF|BzVfCbP'
    ),
    "buchenegg": (
        'oa`fyAcjcgOdDwBnEwB~M}CzHmClGsAfE]fH{AhEeAxI}BhM_CxIoB|H_CrGqDvFcEzZ}Y~DsC~Fo@jPx@~KcElMsD'
        'fTqBpIXnECpC]~B}@rXaPjPoInOqGlI_BrVcFvFs@lOi@zOiAzNUrJuAxXaHfOnFrDsBlG{AvPk@r@tPbB|Yt@fI|C'
        'xUp@zJD|JKtC}@rGq@bC{CfG}C~Di^~\\sCfDaHnPoBpCuCvA{I~ByClAuD`DmA|AyNpUmAxB}A|DsBnHoJff@c@|Ak'
        '@fAq@p@yBv@aAA_A[oAaA{IaKsBmBcAi@wBS{@TiBjB_BjFu@dGWnI?bENpG|@xMl@vE|BbMTbBBzAAtAa@hEg@lBw'
        'CnH{KrWeDzGoDpDsC`AeHVyCf@kDdBwAfA{DzEuBhD_DzG_AtD]|DEvBC|Oi@pGkAzEsD|Kk@rEClFh@`ZKtDQ~Ac@'
        '|AyApC{B|BmCtAiAVkCBiMaAc@Di@`@c@d@Y|@S|B@|@PbA|@nBz@p@de@hXtXbNfAXxACrAm@d@i@~@oB`BmJp@{B'
        '|BeDtGeFvH}CrBi@pFu@lGKxMl@hCa@nIeFhC}@dGM~Kr@pBQh@]hCcDjBgDxDyE|CyC~G_FrAaBjAwBdBoEjAsB`C'
        'cCv@]rCYrFn@hUnGpBX`E?fMaAvMd@zCAtCo@jDeClDsDxBeAt@@l@Xr@x@j@hCArAQtAoAjEgBhDqAzA_BrAyFfCc'
        'Ch@gJhAgC`Acb@d\\cDpDaCdEcCvH{@vEsAbKeArLg@`IHfVIpCo@xGcBlGcAxBiBpCePbR{@vAq@vBGvAFlAN`Ar@|'
        'At@n@~@\\z_@pDxR@~H}@xKsCnE}@jDFzCpA`CpCbB~E\\`DDlBO`Ey@hEaBfEaBpC{T|WsI|MqAlDcAxDoBnKu@vBi@'
        'v@_Ax@_Bl@cDPyAa@{HoEqDiBqCm@_K\\}BCqCa@oKwDeBc@sCJy@`@cBdBm@xAeA~EuApScBjMq@lC{BpGuBhEwApF'
        'g@hDaAvN_@rDiC~P]zEsCj^}BlRcAjEu@`BeAnAsD|BoDp@qBAoVkB_BDy@HiClA?@'
    ),
    "alpine": (
        'gbe{wAiy}eOrJjQdBhCjBvBpC|BbAt@zCrBdBv@|QvD~OzDlKdD|VnKhDzAbF~CtDhCvCjC|CtDfDdFhCxFzQhf@vC'
        'nHhBvCxBrBlUpQrEzEvB~DnApDrLdj@|Ix^BhDsCrTLnEf@fCf@vAtB~CpUpMr]xPtBrA~B~BhBbCzo@zfAbp@~hAp'
        '@nBnArGrCvOv@tBnAfB~AzAzB`A~YxItLnBpEd@dL^hM?pDSfCo@rBgAbBgB|AgCxAaEzAyFtAcH~@oG~@mLTsAfA_'
        'Bd@U`BHpA|ARlA@pAMtAaEjOy@pE[zEBbHRnGh@rG~@|FzCdLvE|JdCxDlCbD~FpExEzBnCx@fDb@fDLxR[jCb@v@j'
        '@f@bAZvAF|Es@lE}@|ByAlC_C|DyFtGmDpC{C|AcCv@wB\\mRXeBPsDnAqM|HwInF{HdE_Bd@eBNaFYwOiD{@Cu@Lq@'
        'b@c@bAOfABxA\\jAn@|@fAh@rK~A`Ct@vB|@zRxKvDvAhFH~\\mDrIEvFTpGh@hF|@~X`IrDr@zCVnC?zBWzBs@jKkHl'
        'Ag@tASxAJbBn@tA`AtNtOfd@|w@bA~CN`BUhCs@~Aw@h@aAPeAM_Ao@gAiAu@qAwI{QiBkC}BsBsCqAkCi@oCKkCPk'
        'F~AcBRgEEgZiDgJeE{Cu@mDe@cCEkFXgBb@sAp@yEjEwY~a@}H|IeDzCkD`C_XpJkHtCmAt@cObU}DbDkDdAmd@vAk'
        'OTa@XWh@YrBB|@d@dB\\^j@PfJu@pBBjBXx^nLfE^xB?fBUlDcApSwMbDoAvn@qCxCc@bCyAbc@_e@nAy@~@O`AA`Cn'
        '@~@v@lj@xv@lX~YbK~LlJ`PfI`QhDjJtc@nqApA|CtBtDbNnSPr@JhBSdBYh@cBp@kASm@_@aGwIu{@mfAgG{F{iAo'
        'r@aU}KsAg@gBW{Dd@{CzB}A`CoAhEwD~U_AdJqAjXCjCNbBbAfDjBxB|Bv@rA?~@SxAiAzKqPhBmB`Ak@pCe@nAJrC'
        'nAvAzAfdAdhBfHjNfEzKxN~g@fMff@t@vEr@zFvNxaBVrF?lIi@lJwMjaAk@xGg@vFqEnz@}@hLq@nBwArAqB\\y@Gy'
        'Au@m@u@kAaCwR{f@aQ_e@{EkLiCmFmFoIyCwDyDyD{I_Ic\\qYoE_CiD[}Bf@cAp@aB|BeArDWnBIjEn@xEr@pBbA|B'
        'v_@bs@zArDjA|EvAxQfGplAD|Jg@vLgKdfAaApHyApH{Kpc@eAbH}AtVuCtOyErQsBbE}D|F{B`EcBrEiOjh@cBpE_'
        'AfBu@z@gCdAiBTuHF}D`@iA^iDbCqCnD}@lBm@pBaFnYiH|[gA~Gq@dNY`^gAjX{Gvp@aGhu@[|Dc@nQmMxxAr@tVQ'
        'tDgH|x@ChHl@vNE|EMtAe@vBgLnb@m@rCaAtHY~DKfF@pHlAfV@tBoBxY}AlPy@pFgCpJgBtD{IdLeG`J_EnIsArDa'
        'N~c@eFvPqQnm@cCnHkBpFiChG}LbVed@z~@mBjFm@dCy@hFW|CQtFTpJXtDzEjb@r@hF~ApHx@hCjAhC|OzXrFvHdD'
        'pDrF~EjK~GnMhHhVbMjZfPt}@`g@pDrDjC~FhJx]lKpd@xX~bAxBdKlHrj@dCtNfOrj@rChNzp@lgE`Hb^tC|LhJd]'
        'jk@nsBtK`d@xBjLr@bGhA`WjC~bAnAdXv@lJnC`UzSxwAxBpRh@tOfBddAGpIUhCgThnA}[hpB{@~HCbBV`EXzA`@r'
        'A|DtIrKtTrC~GfTzk@`AtB~BlDdAfA`ErCz[nPxArArMpOzEvEzDxCbBz@``@xNtDnBzEvFjPvU`XfWpKzNnFdFhEz'
        'BbErAv`@pKfD~A|AfAnAjAxB|CfBfEbAbDpJl`@`ChHjCfEhDjDjFbCbFf@lBMlDk@lj@aQjB]pDC`DjAbDjDt]bf@'
        '`ClBvCl@lAEpCiAjDuCtOoObBm@|AVvDhDrVd]hAfB`C`FrCjIlAhCvK|Jf@hBArBYz@aAp@m@DyAc@c@m@sFuMmDk'
        'HiGeHwFqE{BmAcBMq@H{A~@m@fAWtAKbELpAl@fBbAlA`Aj@zMrFz@l@~AlB|B~EzNla@`CxDjCxBbEdCjIzDdFjAj'
        'CEzAKhJ}AjCQlBXbA`@zB~AhHpIpHpKbO~XpAbBlAtAlItH`HvHjD~FfHfOvb@zy@l[ln@nKjSvFjK|FrHtRlRvBfC'
        'nBlExAtEnJ`a@x@tCjBfEbBpBj[zXjDxEhExJnEbNpKla@|BpLhLrz@lBdL~BbHvPtc@nBfEzAxBrYzTdFvEbAbAtB'
        'xBrDbEt@fA'
    ),
    "leman": (
        'in{owAky{eLsJhIuBtAyE|CcAf@yE|B{HjCgLlDsJrBuNnBaEVqM`@ydBvCqEu@a_@iPiHwAaDUaHDyIt@yE`AcEvAgDd'
        'CwDnDcE`FiCdEwAdDeIlUoGzQaHjQuIvQiKbQeD~D_DlCgI|DsHfBoV|Fsm@xNqBd@sEfAmAX_AT}QjEmLzAoFT}J_@i^'
        '{E_JqAiKiBi@IeDKwIL_CNuDj@gD~@oGtEiBhCcKhSo@tAqAhCeQp_@oCnFkDhFsFtGcBjB_GhGkFnEgN~Jm`@dToEvAw'
        'Ad@eCh@iDzA_GpC}CtAeBx@eJlEo^~UeTjPiLbKiCzBqf@vc@_R`TcNrT{\\fn@kKhZgJd\\yHj]gBrJ}@dFyEfYaAnJ_'
        '@|MXtR\\tIrAtXBXv@jPbAv\\t@tW\\rSMbHAB}Btd@m@bOYvQ@vRBnGDhEDdF@fCB~HOjGGrAi@|Hs@jFe@|CuErRcAx'
        'DwI|\\{BxHwFjL{E~FmHrF{At@[NgChAgCbAgA^_RlGsBh@uT|FwGbBsBf@_B^sMdBwRtAeHR_Z|@wWn@qRbBqALgIx@s'
        'LlA{PjCK@qAVMDaAToMvCsEzAiKzFg[fTaAj@uO~K_EtC_KnIkQjOwK`KuTfVgNnQ{@hA_AlAg@p@sb@ho@eKdO{MvRaE'
        '~FsCrEsIxO}Rzc@mCbG{KzVk@jA_AxBmDhIwClH}Qtd@uKbYeA~CaEpLaErLaCzIaErQiCtRa@`KQnMf@nW`@|TNzH^vR'
        '`Dbr@`@nHnCjY~El]~AfLNbAVtCFfBbDp}@JhCxC|s@NpDRhMHnFL`JDxCv@rh@Iv]g@nXg@fJm@~Ka@lHMlBEn@gC|Vm'
        'En_@gCfIoAxFaJv^eBnM_@tAuDtNo@bCyBlIq@hCW~@wInZiDlK}BdHqAhESl@Sx@qA|E}A~FmHpXm_@|vAeKna@s@~Ci'
        'BfJgA~H}AzRy@tR}Aza@EjNP|Gb@tFnAdJtAtGjAxDvBtFlJtNxD|G`BpDzAbGpApIh@tGxBhk@VlKArG[dJm@xGoAvH{'
        'BdIqKvXmOl`@qLpYcEvH{BnDgEhF{E`EwKnH_IhDoiChr@_DxAcH~F_DpEmC`GcBlFwA|FuDfPQr@s@rCgApEig@hlBuA'
        'tGsG`g@uDtNeEfMgFdMoFbKoIdLyIbJIJaBjByA`BoFxHyInQoBfGeCtJaBpIcAzIQrCSpC{Aje@MbEqApd@u@pW_FrxA'
        '_Bxb@QbEu@dSGzAErAy@dTI|BO`DYhGmH~iBkB~k@m@rSmA|n@gA~o@_CxuA}@lSeB|SiCfRaGfZmBpHiFzOoIhRaFzHg'
        'GxHiDpDmJ`Icg@xW{BpAkG`D_FxCiAl@qHbFkErDiQ~PcDpDgBtBqA~AoFxGoCdEcYvc@iBvCeOnSgK|JwIrGwNpLsHtF'
        'uK|HuGzFoRnOcF`EiAz@aD~BqAdAqDdCoO`N_n@ji@eHfHcJbJoGnCsI|IsUbViZzXqHjGiHjFg@YiAYo@FsBbA{@t@]t'
        '@k@vBG`CRtCg@hBw@lF_BxKuMp~@}@xIk@xGQrFKnREnFQ|D{AxQaO|iAk@tDkC`Q_B`K{@dEoElTCPiA`Fw@jBkE~GiC'
        'xFsC~I{EdTcBjHoD|Io@rAqJjSgI`QS`@sAdCaFpH_IhJwAvBsKfTINaGvLsKxQo@dAiPrVcEtFiStTsLhPgDrDlElDXV'
        'rOxDdJfDrW|M`EhCpDvBnElCdBpBVj@bAtBP|@PvBDtDk@`Fu@lCbLfEgA`HiCdKcOfh@iQpa@iBjDqLxZ}MbZyGlMyK|'
        'PyAzB}GjJuDvEmCjC{DnC{LrEgGfCsl@fTsGjC_q@lVmE~AyXdKcEtAui@vS{D~ByWbKsBz@}BVgDr@qUrIcMnCgGx@eB'
        '\\oAw@{@UcBBkAl@kAjAeBtBs@tAmItDsG~CwIjBmCCwC{@_CkBkB|F{@bB_BlBgHpFuF~EuDzEgA|BkAjD}CrM{Hhc@e'
        'BnMwAhJoChWiAxJkDlZyBrROdD_@vHm@tG{Hvy@aA`|@\\l`@fA`[rHbaBzDjv@jBp_AiB|u@eBjUu@nJ}Cp]mF|[mIdR'
        'cTj[cAfCMbBd@jGiErGiBnDyE~LqBpGqGbW{DjViAhKcBzTgArXkB`dAcB~kAiEjkBuApo@iBft@u@p\\[pMw@h[oAzl@'
        'qBdbA{AxiAaB|lA_A~e@sAv]{@fNkAdO{E|b@eSnxAwCdWwC|\\qBp]s@|QwFfkBmBv^}AlR_F~\\kBlJcD|MyNhf@uEl'
        'QuAfHG`@Ij@kAxJk@vEcApTg@hb@IlHOhOyAviAw@xMq@zGeAfHmAdHyC`MyIpVkOt`@yBjHgGfVuCnMcAxF_CfPwFlg@'
        'CPEb@cPxxAsDtUePbz@wC`U}@fKu@pLc@fMOrM@rMvAhr@x@xXpA`Wr@|KvBzW^xMGnGo@`XBjGz@xNhS~|AbAdIf@tGJ'
        'nDH|EKjJyAtSm@nF_Hpe@eA`KQrECxDFjGrEzq@ZnNOvIi@lIuAnKgAtFeOnj@sDlQkBlNeAjL]rFo@rQKdJ}@ts@e@|H'
        'sArJ{AtHoN|l@iKbb@uMjf@_P`l@eIb[wNxl@ci@x|B{Gv[sS`kAgFvV_Ib\\uIf[aS|o@yIh[uY`nAoLld@wUpy@sMpb'
        '@}GbTc[n~@oNf`@qN`_@{GlP}KlVeK`SuInNcJ~LcIrJoGzGwKvJk_@pY_O`NiLnNsJfNkQdZuJlRcFlLqEpLyAjFsIb['
        'qEjPaDnJwDzI}DhH_E|F{KzNye@|f@_@^iSrVwI`NoItOaItRkDfKcGtS{Nvj@y]hsAcDnJsChG_DnFuZ~_@cBhCyCvFk'
        'CpGqCjKuYhnA}BjKsHnWkE`MsIbSwMl\\iDpK}GrZsBvLkAdJw@lIu@zKa@nK[bPItZ`@jgCsA|HkAzJ_@bIgAt]q@lK{'
        '@bJoAxJsBtLcDbPsAvJUtG@~Hf@dIl@~Er@dEnDnR`ChKxEdQlCrIjCfIrBvI~BhK~B|RtBlUxDxj@Jxg@BjJvCts@dBx'
        'R~F~Z`Hx[Tr@tTxs@~Md_@jKp`@vApGvIlWrChKj@pBf@jB~@fDRbCg@P{@nAQrBHx@{ExEsNpUmEtEn@z@pBnCbDtEtB'
        'xCtCdEzClHnA~D~BjN~CbMzA\\|AWjJeDhA]rAa@FhAjArWpAf`@j@pZFlJEl^_BfS{@bHgArG}AjN_@`LJtG`Elw@t@f'
        'EnDtLfAvW^~LVzQBzD?pAK|G_@xIqB`S_D~QwD~NcDtJoElL}Url@ib@by@}MpYoFjMcu@`lBsSfg@cR``@}HpOkIjQmL'
        'p[oZj|@cH~OuHdNeK|Oub@vr@ckA~kByCzEqs@pjAsF`JaJ`QiEdJmHdTgIxXoMlb@yBhHoS~g@gJzT{KrW_T|h@o@jDu'
        '@bBaIzQaHlQs[`jA}CtKsClIcGpNiGdLqD~FuGpKwFhK_CdFOX}GbRsArE{D~OmD~SsIdn@cBrKaCrLq\\`nAoIzZeG|T'
        'eGtTaFxQsCtKqA`HwChScFjd@uCrYs@hKgAnRs@bRuAro@[dPk@vS[|G}AdP}Ghf@y@jFoBxJkCvKiDxJ{D~IgEpHoDvF'
        'mEfGuBbCq@v@c@q@o@a@u@Iu@Ns@j@s@vBCjAHhAX`Ai@bAuArCiFnKmObXwOrW_C|Dk\\bj@cVfa@yChFwF~KcCxFeCj'
        'GcCdHk@fByAtFwA|Fs@rDu@xDaBdKkAjIoCzPsGz`@wHve@uEx[kA|LQ~Bi@jKQfOBjGT`IPvDdAzMbAlIlIni@p@rEp@'
        'jFV`Cn@zHl@tOLbFRb^{@~r@All@QhOUtHaAdQgArMiAzK}BpTqC~VkDj[mDbW_DlQcCpMyA~IiBlNmAtKk@nGuCxf@Wp'
        'EGfAqA|Uc@fIUfEeAvOcBhPeDfUiDxQcB~GiCdIwA~DcDvIsCdHsCdHs@nBu@vBgBhF}@hCaFpN_GrQsCpKk@xCoBpKeA'
        'vHmAvMg@xHa@lFKlAEt@m@nJiApOMxAoAbLiCzPkHb\\yAfG_BnH}Hp]{EfTi@fCqCrM]vB]hDSnBi@~F_AlLm@~M_@zQ'
        'InMDrDXlLn@jLjCpXZtChClVPxA`@zD`@tDpFrg@tCbXbCjVlAvQJnDZ|MA|LElCk@~RqBn^}Bta@Q|FIjRVxQl@hPJjD'
        'R`Fp@lQF|AHtBHdChAz\\ZxIdA|SHpBNvGV~Jl@`Q|@|VbD|z@~Ale@XtKD~BHjDHpDHdIA`ZKx^ChQC|WWnm@Qt\\GvR'
        'MtXE|HAdEa@v~@KfSArBKnTUpg@ErHKvWCpCCpGMtVEjLEjIY~_@GpFG|GInUE|GK~RMt\\a@zu@AzBAvCItLnCv@fA\\'
        'jHvBfR~G`ElB~OvHhHpFnClDjEvLhBvKj@vIDxBB`Gg@fHyd@bnCgWn|Amn@brDyBzMeBpKcD|Qq@bEaB~L_A~Lo@rMQv'
        'JCbN^~ObAfPzA~P~B`PnNr{@xA~MBfOqA|^aAxa@qA|c@IlAmAlHUnIc@~Go@lKe@w@i@WgBMyQjBSqDaBqZnF{A'
    ),
    "bielersee": (
        'gha|xAq_zxLdJnRrAoBdKnVfSnc@lM`YtItRvA`DxDrI|KzV|HrQxGlPbEnJzFlNzCnHhEjKpB~EnOr]xChGfN|XzCzFz'
        'BpDr@hAWlAGtAJrA\\hAj@x@t@`@Q|AaGxl@gAjQc@|NPbQr@tTf@hJtBlVfGpi@xAvLnF~a@H`@`ArEvOvg@z@rCfCrJ'
        'fFrSnB`KvFlSdFvOlRtl@vCbK~Il[zGnU`Sty@dElOpUdu@be@jbB`Qrm@bEtLxL|[hL`[|Ppf@tEnLtGrMrPrW`O~SlE'
        'fGds@raA~y@~fA~e@z|@hC~Ed_@ls@nL~TdPtW|OjUhmAzjBbm@z~@`z@xkAt]df@pIrLfQ`TzLlMhv@jr@zT~TfVhZnP'
        'dVjMbUjI`QfFdMdPz`@bRbi@vB|F`DjItCzGxVjl@vNtZxNnYbSpc@t[vq@vQb]dSz]vX`d@rc@ju@nLvQtX|d@jVna@d'
        'Ylg@nHjMpYdg@`KfRdYfn@zRlj@`P`i@pSvq@pg@f}At`@vnAbP|j@nX`iAvSp{@dGdVlKf_@~Mdb@fNv^xMf[lQd^xNd'
        'W|[jf@|Yn_@btA`aBb|@dfAdj@`l@xLpLnRpO`j@bb@xEpEnDfDlDdDlFpErCjCvJbJnJxInLhMpPdT|QzVbOdXrL`W`L'
        'xWbi@fvAtIzUbx@bwBzv@buBhYfw@~Vht@`]vdAbOjg@xVd~@zCp[bJ~h@rOt_A~G~h@fAfNpB`WHt@n@jGpBt`@dA~`@'
        ']zOYnHm@vH}CpJa@zGKxGV|LbApStNbd@nBzJdBbJfADx@j@nFdNn@dAr@l@~BZjAU|BkAhCSnR`BzGXvBMz@e@pCmCrA'
        'bDl@`B|@`CzJtVnFlLjAjCrIrQpYvj@zHfQnF`P~Lrc@fCzKpEvUpKrn@vObu@nDvRx@pDnGxWhC|IxHdUvKb^tC`LhDf'
        'LjGjPlIhRhEfIfInNpKlOp`@fh@|NpTnK~PdLhSvK|SbBfD`\\tr@fAjCdCxGhEzLpFhRbcAjqDvSpn@~CnIda@zgA|Hv'
        'T`K~XdH|RxFlOnCrHxLf\\tSzk@x@|BzCnInLr\\nElNbBpIpCbRXtBT`BXfBrAzGjEzSpAhG`E~Pd@`CR`AvBlKfGdTp'
        'gBpzFr\\|dAxFdQr]djAnAzG~DdTfEzSlCjL~HbZlAjGfAvH^xCJ~E`@vDvBxL`BpFfCtG|CzGxZ~m@`HjPpFrNbG~PtC'
        'bBlShp@j_@vlA|r@n}Brm@~nBpQxe@rH`PtInPlFhJjKjPzM|Q~MhOpHxHjItHpOhMpQrMtKrGnWhKrS`HrxBfw@`PjHj'
        'UjMhMxIbMnKtM`Mv^p_@de@hg@jGnHrOrSzOlWbLrTvKzU~GpOnStf@jMd]vH`Tz@dGjMda@rHnYlG`a@pJzr@`Fn[bB|'
        'KpBhKfXfnAxAlGnIz_@pBrJfBpIfBhFhCzNxBnLx]roB|M`u@bArE\\vBrAnJhAlLnCp`@j@bHlCf]fEhh@fDfc@lApOj'
        'AxP`AlNh@~Hd@vG`@jGlDrg@T`E`BrVZrEGhBAPA|CJfBz@tDtCnLPj@VdAjD|NtBvLz@lFjCpOjTjjAjBtJv@fE|Ibe@'
        '~Gj^ThAbS|fAjBbKxGz^~@hFta@fyB`FrX|Nlw@tIfc@lGrXnHnYrExO~GzU`JfYvMdd@vFzQ`Rjm@rHdYpBzLlA|MX`J'
        'NfTLf[TnLrBb`@jBbVrA~KfDjSlB|IvCpKnJjYlDrMzAnJtAxKjDj`@p@hN`@lGF`Aq@Lm@d@}@tBKtAFtAXlAj@~@v@d'
        '@|@Hz@WHpA~Cfa@tHt~@r@nMLxF?hGEhDeAnWuDfaA]jHWnBq@nDoA`EsAlC}@zC[xCfA|EtPbdA`Ot{@jHp_@lFla@lC'
        'zg@^fLPpHAdFKlAIrAi@?i@Ta@f@_@rBRpBZj@hAh@h@Gt@k@`@mAt@h@vBpB~AvBzAjDt@nCfArJHnFIdFmA|XErIPlI'
        'b@jHl@bFbAxGlBrIjClItAjDjBnDvEvHlH~IxDdDlEzC|L`Fz@ZrAd@BxARrA`@hA|@hAhAd@fABdA]z@w@l@qAXaBdAD'
        '|AHjJ?h]mAnIYnGUjh@sAzqBkGrFc@`R_AdYaC`h@cKtBq@`]}KjGwC`PsH|ZcR`WgRrf@}f@pBoCnX}^~LcRdLiPleAs'
        '~AjBuCp`AkyAvAcCvFcKpzAw|BhO{TnKsNvRsUtI_JlSsR~SmPdVsPjQ_Lnm@a`@jGsDnUqNp@c@Z`Ah@r@p@Zt@Bt@Sj'
        '@k@`@{@PgABkAKiA[aAg@s@o@]s@G_Br@_@{@aEiKcPk`@kq@cdBwJ_RgZeh@mJaRgGmNaG}VuEgZ{BeXmD{dAsBa]_Bq'
        'MsAsKkK{h@cNsm@}Ga\\cF_XwD{UeNkbA_Ki|@wEub@mOodBaBu_@?gYv@_`@jA}RtEap@dCme@b@{[SiPS{JwAaTkBqQ'
        '{BuMcI}ZsEkNqA_DuOg_@cHaQwDqKiGiUuAyGkB}KaBiMaB_Ry@wTCgJVeJbA}NvAsMbFqRzDeInFeGxC{BpDcB`HgA`B'
        '?bDJt^hF~Dd@tIFzDMrE_@xIuAj[oRvOsJ~IeH`OyHpLwFxJyE`IiGtWuUtb@{f@bk@}g@|KcKn@o@nCmCtV_WvJwKdFy'
        'F|w@ihAd_@qi@dV}^jN}VzMaZbFcOpHwXhC{LvA_HfAuFtYczBnDkZ`A_KbAqODm@NcDx@sT`@e^GgKUoDi@}FIw@t@c@'
        'b@eAHsAQsAUe@{@k@cAFk@SkBkBg@q@cBg@}HcLsBwCcD_G}ByGgBoJa@oEQaK|@}XnGcjA`@mI~@sSBaUe@mTcB}ViEc'
        'o@yHojAaImlAiEsp@eFkw@u@oLuXskCuIw_@qK}XiT{j@_Vel@wb@cqA}AyG{BeNwGkxAyKebCkEaXujBwiIkrBqaJSy@'
        '{ZitA_q@cxCyFmWqMgi@{HmXoW{z@uEuOo@wBkHoW_DgJuU_v@}DcNmKc]iGqScCoLMw@yAgKe@kOi@uDo@aCm@}BqJmX'
        'aA}C_BcGoAsHo@qHH}GVwCjAgFfBmEhAqBvBkDnD_FrEwFdEoGtOcZtEyJpB{HnAsJPyCRw]Tkj@NaJz@mRlAsPjCm]`@'
        'cFpAqW\\qOMc\\SoIgCa\\_Eu^y@kFuB_LqIw`@oGeW{V_eAaOai@gJsT_KcVyGqOaHaRaIsXmDoOgCsNqFed@sCkYiPc'
        '`B{D}d@qAcZsEgyAi@cKgBySiAgJuJoj@i@yCkCsNcCcPqBqQ_BuVUgFqHo|A_@mKIeKHoFHeDf@aHr@{FdA{FpBeHjCm'
        'G~CsFzEwFhF_E|G{ClHiB~XiD~KgA`WqChIcBnHoChF_DhEqDjFiGlF_JzFsNnF_PZcAp@{BuVqTyNwM}VqT{Q_Py@s@y'
        'G}FoGyFym@gh@s{@}u@svBajBwNcM}eBi{Aaq@}k@uTiSoIcKoIeLyCsEei@kr@iMuOwAgBwUiZ{HuLsIaOsB{CuAqC}A'
        'aEwBoHiD_JaD{HsJwRmImMoGaIgc@kf@yRqUc]kb@mA{AuHqJySmW_i@up@gDqEyYg`@cs@g_AsIyLgEoImDoIeCaH_C_'
        'JwBgLaAkHy@gJk@cLOuG?kFd@ig@[}O]qHaAqKqCmNmBsG{CyHuDgHeEaGaFcGaLaKsRkOqj@ee@mKuMsH{P{HmV_Ko[g'
        'BeGcIwSaEwFuD}DeFcDqDaCq@]wQgKyHmEkPkIwMuGyDwBwKmH_D}A{JsCeJuAoCcJqAmEgGoNi@^MBmAVqB@qBS_Dk@k'
        'OsCiGe@yMLwHhBuVbK}CnA_Dz@cCLwEMmEs@sWqKoIsCcKkBc@]mAsBWy@eDv@eCKyAg@yDeC_YwUqXeWyB}AiCm@cAAk'
        'AVcAz@sAzDaAnEc@pBuIo@kIXyDh@eG`AcGbBaBd@_FtAuVtH{HpBqL|C{LvBaUbBuLTcOMcGk@kGmAeHyBgMyF}DkCqR'
        'iMw@k@g\\ySmn@qb@ecA_r@iJeH}FgEia@yWkFaEiGwFaG_GeGiHsF{HmKmQ{Qk^oGiLeOiTiL_N}^_a@kGyHyLsQeKeR'
        'eb@sx@gKuPqGqJyIwNeDaEig@eg@i_@s_@o_AwbAaE_DoM_KgGyE_\\iWqAgAaAo@eD_CeDsByMmIq\\kUsc@g^iYuWi]'
        'q[ee@id@aPsOqRsOoFwCqJsD}DiAoHcAkGYeNtAkHzAwGlB_OdF}zC`hAc]pJ}VxDqGn@uW~@}\\|@aHNsVmAqKuBcVsG'
        '_TcHqCmAm^iQc[iR_VsQaZsW}[i^sZq[yz@o_AmRaTwjA{pAg[w_@mGkHqDmE_j@yo@kKiLeX_Wcg@{a@cOwLiJsHooA_'
        'dA{x@up@wIgJoIgKiK_L_GeFgMcJqVsMyGiEyvB{fBow@sp@mXkX{N}PqIgLuQ{XiMkTeo@ygAaAgC}@{BJSLyAWuAW]}'
        '@Wy@b@uA}A[_@iAkA}x@oxAsB{DeAsBqUed@cJiPeGyKsGgKkGiJqOuVgGiLqBsDwHuMoWca@k@_AgMaTyB}DmCbC}\\n'
        'QiBl@mFnAcDz@qAd@km@mtAsb@odA_BmBm@@QLgAv@pBnLXxHKjHWtF_A~KwBpIeDtG{IvLiUvOiMlIaHjG_GhDeF|AsE'
        'b@eEG}Ck@oGsCiRgPsFqEoFwEmJkIeTsQwB_BgCoAqCeAwC}@}HkAqSqB}Ia@kKKiRTsCNoHf@kFb@o_@tE_TfCoN`BqB'
        'VwW`DePbBc\\pEsEl@qCZ{M|AiNn@gHUuKkDaEgCmIiHwC}DkBgCyH}KiLyOqMmRqD}Ee[wa@iL{OcTcY_Xg^oB_C}@gA'
        'mL_PyHsJ_DaBmBrA_FzCgOfJkFpDqBjA{HtEuDzBoH`EcFnBi@Re@PcFbB}CaDqD{AuEgDmB_Ai@IkCTcOaC}GgAwEu@u'
        'LmBwB]sUqDeGaA}TmDmFiB}R{KyJwIwBkCgDaGo@kD{BcMcAsHi@mGgCcAcAa@a@|CEfBRtFPdBb@fBhCzFaCnDc@f@_P'
        '`Ni@`AYtAg@tBkEtJ_@|@iAlCwMxP_FnGiDlE}AnBsi@js@_DlEgGdIgLnNu\\dc@kB`CkFG}If@mMaYgSoc@eKoVsAnB'
        'eJoR'
    ),
    "chasseral": (
        'q~rwxAetbpLuO|G}g@xTjBxK`BfJpKrj@`Jr_@nBxNSzFuCzb@c@lJRjL|Ffw@nDzRaIhH{I|KcH~HoHbGcUnMeHnGsBb'
        'DuB~D_AnFEvFtEv`@fDfRvBpXh@|Y~Az^TjYKtGi@hLG|K\\dIz@`I`EbRzI`Wp@bDhKlkBOtHiA`EgKrOeDnBqCt@kFR'
        'oD_@}EeBqEeDoB_DuEeK}AeFiX_|@aC{HgGqU{k@gjCcSmpAeFcQyD_Ly@eD[}CKuCJmEl@iEvCkMv@yJWeLeAkI}BoLi'
        'B}FcBwC{B}AiCaAcDEeCn@sBdBwA|Bo@tBa@tDGhVWxFiArEiArBeCjB_Bb@{CDuBg@}BkBwAcDi@cCa@aDGsQOyCm@qD'
        'yAoFyd@kxAaAcEi@cECaH~BmW~@wNCuDMwAa@{B}@cC{GmKqKzFi@d@cAdB}@pCe@bDwElu@FjQhEhq@n@|Pt@ts@V`J|'
        '@|IjCnOjAvKnAzs@BlNi@~M_AnJqAnImIne@gLdd@aLx\\uOxb@uB~G{@rEWbE@tDPrDj@fDnAlEvFzNjAhEv@pEL|FGf'
        'BIvBmAtI{AfFcBfE_ExGiEzF_VhWqKvJiKhHqOjJaBbAcPpKkD~C_FbF_HdKcGhNwQ|b@al@nrAyFnKaGjJgFbHm\\~\\'
        '_{@fx@}O`WyGhMsGxN}Rjf@eFlKyPnYqGbOe\\dbA}FxNgGbMaG~JeKfO{f@nr@aFxHeErIuDhJoCfIiD|M{Qvx@oCbJw'
        'JdW_HbOyItMcJpKyJpH}FlDcAd@qJuKkJkI_IsFoIoEkNaFaL{BgK{@sIWaNf@{JpA{LzCeFjBsHpD}FfDui@z_@aiAjy'
        '@grBrxA{m@xa@qTbMqQdK}QjKsrAfn@sZxM{oCtnAmBz@iAf@kkCzkAiS`JuNtFwNrEcKxC}InBsJdBiS|BaSx@wOEeK_'
        '@uUaCeXaGwVuI_HcDqOkHaPqIuIsEgt@oc@mi@}[sUuPw{@c}@cbB{hBqc@mf@{fA{lAgXoXc_@u]k[oZmJgLkGyIgOmW'
        'wBwDaGgMeFcNoF}Qs_@q|AaMyd@eKwVwLoRsW{XaMwN_FmIgCkGiAqGu@}Ha@oLw@oa@k@}I}@eI}A{ImAaFwFcSuLsa@'
        'y[ogAaAuD}A_GqMkd@gBkE}GaNgBmD}BmEaKoQwOiUiB|@oThB_MLeCoAwHjE_BBmJrE{JjH}CnBeIrDqJ~BkMfBwo@fX'
        '}TpFkGhAg^rA{Li@mHmAwVsIsEmD{@_ByBaEsHi[oD{MeCcG}CyE{K{MwD_EwGiGuW{`@sKoW{CsG_Zit@cZkb@eJiRoE'
        'oF{Ac@kA?gBlAmA~Bg@zD@bBN~AhDtKpEzRrBxYfApe@jB|a@bC`v@hC~j@?hSe@`RaAhVy@hZOvLR|q@b@~r@l@vXzDb'
        '^vGpd@vC|b@JvMwBbkBIdQoBhi@uAdXuAdTsBdQqO|eAi@rFIbDDnFjBly@x@n{@EfRe@lSNhGX~CtBtJhItYdJrc@n@d'
        'ItExy@nB|SxN|fAbK~bApRbrAjFrVnFdPtHnRdQt]zIzTjN|_@vElNbDrLhLlh@zRhz@|Gf\\x@lK`@jMJ`MfBjQtEvOp'
        'GnQhAjFtArLjAlPnGn`@vErStLbd@pCrGjHzN|EtIx|@z{BlJfYxIvZdFbOe@dAc@~C^dQlAh_@l@`KdA|MxF|i@lA|Rd'
        'ArLhN`qAzDja@lAnJhB`LvA`HhIdY|AbJx@bKH|DSbQI~KHnDt@fJ|JtcAtHjf@vHx`@~Jdb@`EhSbCnKlLnb@~@lExBr'
        'MxFx`@fEp[tBfUh@vKPjHHhRHdU^dKp@fIpF`h@dHdn@jE`b@dCpP`Gd[lB~GhBbFRfAT~DStBo@bBsAz@aBBwAs@}A_C'
        '}@kCkDoNqCyHeF_KkNgT}Mc\\aMmWsXui@aA_Bm^{h@mEoHaMgVkW{ZeNgQsDsDqGmFmA{AqB}C_HoMmCaEwCmDqHkIkG'
        'cGuTuRuV}X_T}Qsz@km@sVoR{|@{}@kX_]uUaXmDqEwGmJsIqNmDyEq[ab@eV{XaEmFyF{IyF{I}Vo[qNoNmIiK_RgX}W'
        'u]mCiAo@?yAn@}@lBSvAGfBX|Cb@~AbHnQh@`CfC~QpBzLv@dD|G~Rv@vC`EfTbW~yAvMjv@`B`Ld@xFAjGe@hMJ`F~@v'
        'Fv@`CdG~MtAbFv@zFpBzSn@fEz@vDhDbLfKxZtDpJtFfLdEtJhGjQdGtRfCpJvHf\\fDrKdAbC`LvS|Md^vNpb@rAfHbA'
        'fNlB|k@F|GIfCk@fE_BzD}HnL_AlB{BjGaAvE]dDm@vKs@tDm@pAu@bAgBdA{@N{BIgCmAeDaFj@{Ir@uCh@wArFgIjBg'
        'DhBwFnCsKf@kFK}EScBi@}CoBwH{BeHwNgb@}BaG_CwEmL}PeCyCyVmWwEoE}K{M{c@yk@cByC{EqLuGgLaOuTkTmZgBo'
        'BeEgDqMmIuC{AyDyAsP}EsBaAcBuAwBcCkOeVsEcImCoDmFeG}DiDkDqEgEoJeNu^sBwEeBmCoLwMcEaHaB_EkIeXkKo^'
        'iKo\\mGgPiIgRwN_^yN{[wC}FaGoJ_KeNkEqDmLeHsDmDkAuB{AyD{@_EkCeTc@qBqDiP'
    ),
    "tremola": (
        'o~zvwAuenlOuMk@g@~RI|CWjLWvN}@rTi@`Nw@hTWpGs@jUcBxCiDxBZ~D^~FGpE`@`CpApEfAtU[hEmBlEiNrMyD`F}I'
        '|RgAfAg@Z}@JmApVgAnAwEzRa@`CkBlRe@rCg@xB{@lFgAdFaE`Mi@~DAzDRjEpAzNNfBnB`WlB~XlDj{@bGh{@`@|HDz'
        'GSpB[p@qA_@a@]{Qcn@gCoFoJ{OuBeB{AUi@b@MvALl@|ElLlBnGzCrS`DjQp@|Yz@`PlCl[rAlMB|@SrAi@\\WAw@y@i'
        'GaQaGmNoCyEqAu@m@AiBb@m@p@e@lEyAdt@F~AZrBjBzHVrD?bDIzAg@bDuEzKoGtRaCzJg@zDYdDIrEDpHv@`T`@bFeH'
        'xoA]pFy@fGeChKkE|H{F~HkBnFy@bEiCvVClBLnC^zBt@hCxApD~IrQrHjPp@tB_AnAa@tBHxATbAf@bAlOhTnF~IfDlI'
        '`ClJ~CnSf@~E|@bORrIJdq@LnC`AfHvIlg@BrDQr@aAdAuADkAo@w@yBe@uB{Lkv@mJii@kAoFaD{J}AwD_EmHwFmHig@'
        '{g@kVwWyPmV_@YiAUa@H_Av@Wf@M`A@pBv@|BlD`FxV~\\pIlMtE~HrCnGbDxI`D|KjAxFzQzkA~Gfe@rHtf@jVzaBvBh'
        'RlOr`BZxGWnBu@lAeATmAWcAkB]cCuFkh@mIow@kBqMeA}E{CsJyCaGiAcBeAyAcFiF{M}JmDaCgEwDsEoF{DeHiBwEeB'
        'wFeBeHsHi]mKcg@iCkM}@wBiAs@gBZy@~AItBx@jFfHb\\zBtLnAnNfGz~@b@lG`AtInCdMr@|BrDxIvRza@^tADnAU~A'
        '_@z@cAt@a@?i@MgAy@_MkP{EmIiB}DsDiKsCuLgC}OsEe]qA}HsAmGaJsZwDyL_FoNgCkGaEkHgEkFaC{BkFuD}]uQ{Dw'
        'BiDcCmF_GwH}LqHkKw@u@wB}@kCAwBp@sB~Bq@xAe@`CWlCOjHgBptAk@bYo@nJcAxGs@zCyAhFsCpHyEpJ}N~VaEhJaD'
        'pKyAzJa@vEm@lMGzFJhUTxIjAdSzBnVvAfLrApH~CtM`BpEjBlDhAhBtDxDzFzB`CZhCQbAYtDaCzBmD~@kER}A~AsXbA'
        'uFn@yAdAaB~@y@|@m@bB]vAErAPvCvApB~Cr@pBd^hoAhBjHj@xENhWV~HZnCf@`Cr@~B~@pBhCbD|@t@pAj@pBh@tZfF'
        'vJfDlBz@rVfPvDdD|@lBPhA@xAYvCq@pBu@~@sBp@w@CmAa@eByAaCkDcCoCeH}FqEqBqFwAwBSmCI{FJaRnAcZnC{Aj@'
        'Yh@KbBH|@Rr@jAx@v@DlLuA~DBdGtAz^jK|GpBr@tAFr@?n@WrAY`@eAb@iBUcHsBqCy@wGw@cNNqFd@mE`A}YlMiY~N_'
        'OhGyWxJyFzAwF`@qAEiCIsVgC{DAkCN_Dh@k\\|HwEbB_F`DmNfPyCpCgD`CgJ|EiGxBgIdBaFh@cEBcF]qHwBiTgMuBc'
        'B{FkHgLiSuAmBwCsCaEcCkEgAcG[gBHyQ`E}LpCmJbBqDxA_Ap@oA`BwQj[eC`G}@zCs@zDcM|u@yAzKaA~OiD|dAiEze'
        '@}A|T}Bje@q@lh@c@bH[rAk@xB{@bBeKnNgAzD_BfOi@zCq@bC{@nBeCnCsVlQkAxAeAxBq@hCm@pDoBzUc@vEc@bB{Ln'
        ']kAfBq@Ng@Ge@e@Qw@A}@NaAhNe[`@uAD_AKs@Ym@i@a@cAJ}@dA_KlUgDxKiCrMg@p@u@Tq@Ok@s@_@gAIiA\\qDbBeG'
        '`Rsb@TqAAyA]cA}@aAo@Ow@FqAfAgU|e@uDlJqLb^cVxx@yAfC[RcADy@_@k@y@[uAA}AjFuZdCiOEkAWy@eAs@cALUTc'
        '@nAqIpf@e@`EObD[jXQfDg@hDy@tEwApEcAl@cAIm@w@QeBt@al@ZwGjDe]G_B]iA}@e@]As@Zu@lCmF|g@gAxGs@pBk@'
        'z@sNlQkB`Di@~Ae@fCmD`Xc@jAYVcAR{@Ms@{@WwATuD|]cpBLgCQkAq@eAwA[}@^k@zA}DbYi@tCaAbDkCjFaMxM}@rB'
        'g@rBoLbp@SrCGvD\\db@E`C]~D_B~HmCtIcCtFiBfCqNxL{NlLaARiAg@[}@Cg@NkBhKgUb@{AEsBs@aAcAEcAv@kK`W_'
        'BtGOpB?xBrAf[a@tBk@l@s@Hu@Wc@q@mIg]s@yGQiJKmO\\wCx@}CvAkCdBmB`ZgVp@cALk@AyBa@sAgAk@k@A_B`@sYr'
        'NaZxLwDzCoChEqBvFg@bCy@nIc@|Sq@lHe@rBgB`E{CrDuA`AaEdAci@~CsAMYW[m@UuAHmBXeATUpOkClNgDzBqAlAoB'
        '|@mCl@cEzCu^b@cLJa\\HyB^eD`AqE`CcFjNoTrCoDtEeE|\\oTn@}@L_BEk@a@{A]c@_AIaDxAiw@zc@eEpDkAzAcCrE'
        'u@vBiA~E}@jGsEjb@aAbEiA|Ao@`@cCd@kHI{D\\iC~@}GdFgA^s@Ci@a@YaACmATkAv@{@hFiDn@w@Ja@BuAYsAi@}@g'
        'AQs@Zi@n@oKbO_DzCiAb@wBOcAm@y@uA]mBAyBh@_Dr@sAzAmArAm@|KeCn@[`@m@Nw@EuAe@yAcAo@aBZkQlJiOhJeBt'
        '@uARoAG{@YoBuB}@kDI{BFgBZoBb@oAt@iAbBgAh^qG~By@j@cAHo@OiBq@aBuAy@uA[mWiD{@ByBn@iI~EyC|@kBAyAc'
        '@wBoBm@aAs@}B[uC?oDTgCXkAhBiDnBuA|A[jD\\jU`KrAZ|@EXSb@u@NqAIkBaAoBkZqSuGaHwFiIoBuDeEgKoD_MiBq'
        'JyRiaB{AiLk@qEaAmEi@{AqBgCuBsAyB]aEVeIjD}FzCoAp@{FvCsh@nVij@pWcIvFsGhIiBhD}i@hqAm\\pw@iC`HuOx'
        'o@cFfTaBbHuB`HsBzEgCfDu`@~WyAj@gBDwBo@u_@{ShJuDvF{@hGEd@Sf@c@bAyBpAsGdAgDlAo@`AI'
    ),
    "scheidegg": (
        '}wacxAimmrNjAgDX{@`GeSh@eBjA_FxDgSbC_PzCoWb@eGp@wK~@wLNkB`AgJr@}HhBoTvAyMJw@vA}JfB}IfCgJv@qC`'
        'HwR~B{F|B}EdDuGhIcPpNuX|B_FjD}DfJiKjIsIxD}FhB{D~EiNr@wE|B{OtCgT`AkCxAeBjCeBt@U|@AbF\\fC]pBqAt'
        'BoCxBqGrDmLtB{F~@cBrBmBv@a@`Ci@lD^hYbMvGtCfGlClGnCxLdFhMfFdHtCvDrBjKnFrAl@`YvJdG`BzBb@`Ez@fGz'
        '@bR`BvBVlAlApBvCh@xALzCl@jB~@~@t@VlBGx@k@n@_A^qAN}Ax@_BdImJrFmCrJ}C~D}@`FmAjBa@jS}D|EsAvM}C`Q'
        '}CdCg@dCaAdG{DbRiNbGeEhNkKb^kXdA}@fDqDzCcExL{ShI_O|DiHj@gAn@z@h`@bl@xCrFz@`Cd@fC\\rBfAlZnC|OP'
        'xEo@hIkAxI}@`O`BxRJvBMpBs@bEwIdQgObm@yPfb@uPz]m@hEPrD^bApAlAl@RhAGfBeAhTy[dVi\\~G{HdFiEvBk@x@'
        'l@R|AClBu@pCeBvEuD`GOl@HpB`@hA~@j@`HDhC^tHhChFxCdAbBj@|BRjBRpRGnGg@dFoAdFkEfJk@|BDnB`@xAt@\\h'
        'BMvKiMpBoHtB{QfBuJt@sBdKkOnNyRjDuFr@uFXwJ~BqHzDoG|ByBbDwBbHkBnq@}PlFiCzCyCtCsEbEgLj@s@h@QjAbB'
        'X|AYtDaWpx@eGfZkBvM_Dx[S`K@n[PxLX|BzA`DjBtAvAd@`BQxB_AxDwCdG{IdPob@vBqDbD{CfDyB`HeDdIoC`F_CtC'
        'qBdB_C|AcDjKib@~A}Dx@sA~AuA~Ai@fCi@lFS~ORbDq@|W_MnEuBrBmBpBkChHoN|HiR|CuKpGq_@vB}HbCcGtBiCvE}'
        'D|DqEpYsk@nBmE~@uELmBIkJJ{BXwAl@w@bAa@QbUiFjs@k@jG_@rBkDrLmAvGcBjP_@hIc@bd@KzY]nG{Kjw@cC|WaFj'
        '`@e@dF{@fPk@~Fs@bF_AdEcAnD{B~F}BnF}HzM{D~EkTnV{EbHkDtGmDbJuExS}AtFuEdM_LnViDrEuO|LmCjCaAdB{@p'
        'CUfAS~DXtDb@xB~ApDvChD~FtEjAvBbD~Kn@p@bAUj@m@l@qB?w@C_AQq@qC{HcCmGo@eCPkBd@}@vAu@`BTp@j@`BvC`'
        '@|Ah@lElCr\\`BdJRtCBzCu@dUt@lJLlI_AtNQtGa@vb@k@|B_BpBqBPwJoBqFqAaFNkDzA{FvDcD|F{BxFu@zFDbGn@l'
        'FtAfEjBhExBrDzE|C~`@`PhDnAlC?vE}@fYeIvHgFvDwD~CwErE}RhBsCnDcAtP@nRk@zCTfBx@`A|@nNhQ~B`CvAj@dA'
        'DdA[b@g@Rs@HqAOsAiEgKi@iEf@yCvBcGhA{Bp@y@f@YrA?f@`@Vj@PpA?lAgAvFKtBDtAXvAn@jAnChBrGbCxBvBbAnB'
        'bMxZxBjIzA`D`GtHxBrDlDzDjH~DhMzIxAl@tAS\\e@ZyADiFSoD}A_MaAiE_CiGqK{Ry@qBm@sBWeBGcBDwAXaBj@gA|'
        'Ai@h@PzAvAhGvIpAhAxGbEhGpLzDpJlBvBjDzBpGpC|MlDjHlCvi@tYbG~AtIt@|ElAxPzIli@lZfHjClBXjBBvWmAte@'
        'uAnOdAhB_@f@iA?oCu@}AeGcEqLeFoIuDk@g@w@{AGm@@_A`@{A`Ak@hBP`RhHlMfJbDbDbBhCpEnDva@`ShQrGhC~BjB'
        'tCz@lBxBpCrAx@`NzF~Bj@lDPxF?bFc@tUaH|AMrANhFpBjB^fJr@~Ab@dDzArFfE`E~DzB|F|AxGv@bBrD`EzEdCdBjC'
        'lAdGPjCbA`Gv@`CbBtD`@vAXzBLvDCvRn@lFz@vC~CxHhApBdBvB`LlJbCxAlL|HfDrCtBvCd@dBvBnN\\|@|ApBtDxBp'
        'ErAdBx@fE~ChJlJpC`FlCnFhJ~PbBfBlAZnA_@^_@h@qB@cAWmBcCiGo@sCCmAPeBNg@p@s@r@GbA^lJjL|B`BrH|A|Hx'
        '@rF`AlHfBfDpB~OxOnAlB~BrIpG~MhBrCrClB`JRfRtHxDdApH|EpJvIpN~PvNfOpO|MzD`F~JlPvAvC|GhMpBfC|A~@f'
        'ADhAg@Xe@PiBEy@a@y@wFcCo@qAIsB\\}A`Am@xAPdFfFvJ`P`IvGzIpLbE`D`RjHjCdC|BrCrAdCbAtC|C|Qn@fHd@xP'
        'p@lH`DhOdCpG`E`HlHxGnD|ClJ`GfKxHvBdCxA|D~AxJdAjLBzKc@tGk@rByDtJSd@eA~DErBXxBp@`Cnx@txA`RpV|Hz'
        'I~Zb_@~CpC`BlAba@~RdLtFdNzH`LnFzCvAvN~HzNhJ~QxObCpAdAb@|At@|Mj@zr@pBf[~@pNhCxGhCtCfCjGbInOrV`'
        '\\td@jOpPf]lXdCrCdFzI~Olf@jGlMxOrSdJzPdMl]nElItMfQvTxTpEhDzEdCbDj@vSzCxX`A|ARxBbAv@r@tDfIzIb^'
        'fFpShFrO`E|IxAxBlAn@d@B~@YZe@zD}IxGeWt@eDhKke@lBuJPuBByEUmCEc@qHgc@SeD^iChAaCfBeAzBEp@\\l@l@b'
        'AjBxG`OtJrQ|QrZvBfD`ClDfQjXjKlRjA~Cl@pCvA`NL|DC|KUnFgCb]gDf[uApIaLjWaOrZ}HfO_AlG[zG_@j\\cCd}@'
        'a@`X@hGfCjn@t@pIxb@rbCpGrk@d@`EzI|mDBvAz@f]NlGXnLtEraB`Enh@xT|dCfEhPxEnOr@jFHjMl@fHzBpIlDhGp'
        '\\bh@bIvKvHxRbC|IfArFbM~DlHjBhGO~Ew@~VoF|Dw@|@C|EfBzC`BvCxBh@z@pAzD\\dF{@ng@Kz_@ZtWf@fc@\\`H|'
        'B~N`B`PhAhGnHf[xBfHxC~G|Pt\\jb@xj@`B|BfCbBdItBdAlAp@`BNfA@vKf@jDj@zAxAfCjDvE~EvC`FDnE\\dEfBnH'
        'hE|GpFvEdFdEfI`Nha@dIvMhNzW|FxLfDjJvDvQtA`Cj@j@l@X`B?|Ai@hAmAl@{BfAyH^wAf@eAl@m@l@Yr@ElBz@f@`'
        'A~@vDz@zEnAhKp@tJ\\bKfAhK\\pBvAfFlInY|@`CrD|Gx@|@bClA~@NfCKrEoBdKeOjAoA|CcB|CAjClAv@v@dBxCf@t'
        'AZ`Bf@rEHvJOrDmAjJsH|^YpDHbBx@vCrKhQvCfIjEzOnBbEtDjGvAvC`ApClDvMt@dF\\nICnTHtHN~Bj@xD|AtCfD|C'
        'vCtBvIrR~BvCbAn@~Cv@~^`@vGt@~OhGtN~BdK~DzIhAdD|@bKxHnIbEbA`AbAfBv@vBf@tDDxAKhFuApLgA`HuCtIyM|'
        'UuFfI}EpDmGhCyP|FgXdTqBpCaB~CaC`H_BtHmGp_@qDfUk@tFwExm@EnCZzFzBlLtEbRfHlW`DpJpAbBbAj@p@PbB?dA'
        'YdWiLzPiEdHaA~GKdATlAh@|@z@|@vAj@xAz@rENrEe@pGgAtFsMt_@eD|KU~D^|DxCnIrIxIbDjBlBj@nHdApCHpO[tF'
        'VlBh@pDbC~BzCz@|A|ApEh@`CTvC@fCUtE]bDoEvTUdCThF|AdLxKzr@jA~FpBhEtNbPpDfGhC|HhB|HvBrLt@bHFxFc@'
        'lGaBzIStDVjCr@pAv@b@rBGx@s@t@mAfD}MbBmDbBgCvBoAzBo@hDIpDVbEtAdBvAdBpBnAbCtA`Er\\`mA~EpOlArCvA'
        'lBp`@x]rGjEdMzE`Ht@`EmA|CiC~TgXlBoC`AgEL{DsB{NqCwLi@cDFgCd@oAx@i@fAMfAb@bA`Az@lClBpJrE~Wf@fEJ'
        'zD[hIsAhIqBrJg@zDIbHTr[OrHe@tGqAhIShDBtARbAf@fAjBnBlAX|AShAs@|AgCxAcEzAgHjByFtDmHfCuEpJyIzBkC'
        'hCyFxDmN|BaLvAeJT}CFmDSoHqBoQIwBFoB\\qAt@iAj@[rAClAd@jArBh@nBl@lH~@dYnBpoAl@bTl@j_@CxH{@jKqGp'
        'a@gDtPsChJ_AnB{HjM]bAWrA?|@b@fCb@l@j@ZbB?z@]bRiSvGqFtKkGxCoApMsDdPiCrIo@~GC~DJxHz@zUrFpIxBdG|'
        'BfDvBn@p@j@x@nAbDZ`BRfEQjDcD|Se@jEBbEn@pEtBxErBpCbCdCzEbEhHdEfD|@vACjAQtDsBfPcPvHqI~GyItD_Hj@'
        's@pA}@hM{@'
    ),
    "lanzarote": (
        'qgddv@btx`YhA{Kd@}Mt@wSOim@G_FaC_cBG}DU_MMaFEiEo@{_@I{DKyMjAeM`DeOvCoGrEoJzI}Q~d@m~@dBcDnJ'
        'aT`CwI\\cF[gHgBeLmCoLW}AiBuHeTuaAwDmLaGkNaHwOmLkWmDkL{@yIIcIbBe\\~Bih@AiI_@cIsLas@_@kJLoG`@c'
        'Ef@mCtHsZjK{\\jGuVr@uFTmFE{Ea@mLwAiRgHe_Ac@mFi@kI_@uBaB_FeH{N{Vqd@qDyGiUab@wN}VwCcFuCcFeKoL'
        '{DeDoEyAoGqBo\\iFuS_DcFcAcDk@_OgCkGaBoEyA_FgC}GmFgA_AkH{HkBaDUYkNoQoDmEyFoGeBmBaG}GiRsUye@e'
        'n@wWa\\gCwCuw@}`Aed@{j@_N_PqEmFe]qa@yMqQ{G{KiDwIiCgKmBcOw@_LwCuaAO}HwBew@uCghALqLa@mCJmSUqA'
        '}AsBqDaMwEcKkHoQaVkk@kPa`@{DqJu@Ts@?q@Uo@u@Uu@A_ANw@t@aAsK}VcCyFeM{YmGkOqUyj@oJgUy@wByC{Ck'
        'LoNcBi@i@c@yBO{HWeF?}IH}WbCuVfCkYvCqc@pEqg@fKcbAnXuPrBsMg@eNcDuJoF{JaK{IiPsKk`@uE{WqDsZo_A'
        '{lJ[qCfBwf@aDCaAw@kAc@oAQsABmAV}B~Ao@bAs@`DiEzCcFtD}_@~IeOnD{LpCkIjCeHpCwH~D{GtEq`@tZiHnEq'
        'EzAeFx@iEC_Em@}DqAcAo@gBgAkCoCqCgFuAuJUcEFkDt@yEvAiCdBgB`DkAxDUhJJbJrEjHrE`G`FbGvGvBrCnFzI'
        'tCdGrBhFlBjGfBzHr@lEj@rEjCdYpq@faIhRjnBbSbpApLpk@lNrl@|Pdm@jRfl@zTxk@`Vfj@nPj]vWtf@|Tx_@hd'
        '@vp@`ItK~D|Ehd@hi@xgAloAd_A`iA`e@jo@hMtRzd@xw@td@v}@rSxe@~`@`hAxKx\\lLj`@dEjOvKlc@lIn_@rKni'
        '@pEdWbGh`@zHzk@|Fxh@nGvx@fDhq@~Bfu@v@ni@A|cAeAnu@aCpp@kFp~@wAbQaJ`_A}OliAuQz`AeLtc@qIz^wNv'
        'j@_BdJkCvQeA~J{ApTaA|V_@`QK`Nf@tdBWpKWjIs@zK{AfNsA|JqF|WqMzd@_]xhAgOdl@eHf_@oFt_@qDde@wA`g'
        '@d@tl@hA|[zHlx@hHze@jg@jqC~B|KxEfQxBpGpF|LnCxEtCbEbHdIrE|DvEfDzEnCzE~BvHlCtHjBjD~AzFpAlAr@'
        'fB~AlBjBTbBdAbCo@rGwAnD_BtEmBrC}EvCiA|CSfABjBVjA^dA|ApCjEhGbRnZtIpPbKxTfYtq@`\\rz@bPjd@bFrT'
        'lEzYb@zGnBrYbCjRbBjJ`B`HpKb]jDtJnCjFvMnThCpFxBzFbBzGjE~e@jHl{@~ChVbG`\\vCvKvGfStBrFrEvKfI~P'
        'dHbPzFnO`FdRbc@jvBxQjw@tRzq@vBvSnAlSD~J]vZeCrRq@~He@vO@tNNrCZbDnAxHdD~NbVtz@d@dBxZ|bA|HrSb'
        'IpOjIhNxG~NzFdOfGhQtJ|\\zAvKN|CErCZrAw@~@wBbAgDbAaGx@yPl@kl@eAauCeHcMg@uMmBcBFyAh@_HpBsGnAy'
        '[vAyGj@q{ApVqKrA_p@nDiLb@ydAlI}cAtHk\\dBoEPmIB}qBr@aw@x@sGRiHn@wIrAqLnCaLnDuPxHsr@fa@it@tb@'
        'u[pQyqAfu@uSnKwXbMwKfDeJ~AuF^yEd@}Hn@cHl@qHj@}NtAkIDc\\`AgEMgDe@wEqAyCWoAoA{A{@cBg@uEtd@hJ~'
        'K`KtSbFpItLr^dCzHtt@tzBrF|ShDrOhK~q@fBjKbFdSdE~LdGnMvLdQ~GjIjNpLzp@dc@dPtNjPvTbJjP~J|X`Nja'
        '@`f@`{AjaAtzCzGbWhChMdC`PbCxV`A`X@vT}@n^cIxoBaX~kFcDpy@qFftAiAlXyApIeCvN_BxDy@xByAz@eAbAy@'
        'nAm@zA]`BOfB?jBNhB^bBn@|A|@pAfBpJl@~HHnCFjF]jCkBrM}DnReH`YaXn|@al@~kBso@fwBy[zaAiJjZ}ZpbAs'
        '[|cAoFbOyFbLaF~H{B|B_I~GsDdAeCl@eDV}BAsDOiB{@qB_@wB?qBZkBz@sAjAeA~Aq@nB]vBEzB}DlDqEpC_C`Ak'
        'M|Bqm@bL_GnAyJlC{NpE}MvFyLnGwVlPmNhLiJbJiF~E_ExEcEzGw]xq@cMdUwMfWqG`L}BzEgPr]uIjP}PvXeJ`Oe'
        'NdTcEbGgFdHyCbEeFxGqExFy@bAiHpIaIxHmH`GwFnDsGdDqElByRvIyE|CeDxCmC|CcAzAmDfHyA`EaB`FoCvJwO`'
        'q@{Qpy@mI``@gB~Me@xHGbHLtJt@~Kx@nIfApHbE~R~@nDxL`f@|BrJfCjPb@zGRpHCbI[bI{@zH_B`Js@lDaCzHoE'
        'vKgSvc@kEtKsFhPKn@e@dD_@^aBtBoAbCaApCgApAsHzNiHnKeFnHkBnByH~G}F`E}GfDuGhC_FzAaObCyMv@yH@uN'
        '{@yt@}Fkc@oDkSiAmTo@_]CmiAhA}[lAgNx@cLdAiHfA{HnAoXdHwO|FcKhEqPfJ}FnDaErC}IlGaG`FaH|GwFpFoL'
        '|N}AnBgLbQgK`RyLlYaFrOcEfOwFbX_DrTaB~O{A`Xa@zUP~Un@zSnAlQnBpRxCnR`EfShF~SvB|IdhAvjEhM`e@dT'
        '`t@rQhl@fPtf@~FzQv`BhzEx]vcAhQ`g@nPrc@`Np\\jLdX|Nh[|LxW`^pp@dXzd@lLzSjAhBdD`FzEvHjGlJrRpXpC'
        'xD`CjAnApAxEvGpCxDlE|EhFnE`DjBfAjD`@r@|@|AjBtBrAnAxBbBrAv@jB`AhCp@vB\\nDP|CGlBQ`Ce@pCs@dEgB'
        'lFkD~BaChAaBtAkB`B}Cz@oBfAcDp@oCl@cEPoCFmDIaDk@yEa@cCiAiDeAqBoAoBwBwCmBaBeBeAgCmAcBe@_Cg@a'
        'DQ{C?iCNuC`@yBh@}CjA}CfBoBpAm@d@cCjCs@z@sAjBqAxB{@bBs@pBaA|Ck@dC]nB[`DIrDF~CHhBTvAZfBt@pCf'
        'AjD`@r@|@|AjBtBrAnAxBbBrAv@jB`AhCp@vB\\nDP|CGlBQ`Ce@pCs@dEgBlFkD~BaChAaBtAkB`B}Cz@oBfAcDp@o'
        'Cl@cEPoCFmDIaDk@yEa@cCiAiDeAqBoAoBwBwCmBaBeBeAgCmAcBe@_Cg@aDQ{C?iCNuC`@yBh@}CjA}CfBoBpAm@d'
        '@mAZy@JkBLoO@eCHmBPk@Jy@\\}@j@wAnAyAzAq@t@eDtDgHdH}G`IwGdIuEtGeB|C{HhPmG|M_DhGkEbIoDnFqDzEe'
        'JhK{TdR{_@xYeIvFcJ`Fin@|V_HtCmH`DmGfDmFpDuEjE{F`HyPnTuoA~_Bi^ld@wG`JkF|IiCpFyB~FqBbIiA`I}@'
        'vLa@rMcBnpAu@vIkAbFyAnEaFxJ{H`MwI~KyJvJkOpM}KjHiIhDyGhBeK~B}LzC_P`FqK`FeItE}F|D}FnE}GnFepC'
        'v|BuTxQ{ObNiVzUec@xe@_f@zk@yKnNcGtKwE~KwCnKuAbHcA`Iq@tHe@|HaBlb@_@jFq@zEoBpIkq@~{B_fA`nDuY'
        'z_AgXx~@sH`V_GtPmG|MuIlNkKlLwn@nn@ytAtuA_}@z|@i~@ry@gYjXaMjNuLxOsGnLwHtPyIbWc^`fAsC|JeBhIm'
        'A`IeApKuG|qAeBxRiC`PwEbSqW~dAwCdJo@pC}FpVTdDf@|AVx@rC?dCTxErApFlEfMlPrhAvxA`J|NzGvN`g@`iAx'
        'GvMlJlOd}AvyBnp@l_ApGzJxFrLlFzN`s@dvBzGtNhFrFpHrEbF~@vEAxg@gIroAuPfnC}]faCqXrz@oJbp@gIxq@e'
        'JbW_CbWuAha@_Ar`@TpXx@hThAfPnB|MdBzJ|ChKnGvKrIraAlaAjVhU`MtJ`J|GfPnItQxHpSfFtNdCzMjBr]zCxh'
        '@rEpL|@rBNxNnAfF`@zXtBvOvA`O|CrO~GtRzQv\\~`@tSzWzGzElEzAzIWpFqB~FkGbKcQfJ_O|EyGbKiHbr@w]zGk'
        'BvJShPrCvNFfOcBbVyGpIKtHv@vInC~UxMdLnE`LxArLw@|a@iJbRmEjRcIxK_CzGg@|HRnIbAxe@lL`QnEvJ|DfHl'
        'FfW|YrJ`J`HrDvCl@hGRvJa@re@iDxWDxu@bE|Jt@zFLfDQ`Dm@vCw@rCiA~BmA`CmB`OsRvNmSnLeQtLsRb@q@fAq'
        'BhAeCz@{Bp@sBr@}Cf@iDPmDCmDYuGq@yGy@_G_A}FuA_GaB{Fcf@evAySkq@mb@owAqIkXmDwI{EcHiGiGgIwF}Qs'
        'KiOkIaUqQeLsLqLePwIyO}F_OeEsLcCoPgCwWcF{eBwIoyCU{QXaS~@{QvCuW`AkGdBcIjBcGhD{FzG}HxIuFzHqCj'
        'JsA~K_@zQ|@pU|@nG?|J}@fJmB`JqDtMmIfc@ua@lJiHrJqEpIyB`LeBzTuAdDYfD{@hDOtEEdC?jB`B`Cv@jCFhCk'
        '@vB}AvAaCZeANu@NcAlDkHpC_E|EgE`TeLte@i\\x^{WtGwBvBI`B?tAl@zAX|AB|AOvAc@pAw@dAgAx@wAf@aBViBB'
        'mBMkBa@kBu@aBeAsAsA_AeBo@kBQmBHgBb@_B~@gPxCyIXcJkAqHqDqGqGuGoJiNoRoHoMqn@imAmFoLaIcQcHoPoG'
        'ePoEsLmEsLoDcLyK}]sQ_o@{_@gsAmu@kjC{x@{sCmZueAux@msCiNqe@_Wg|@mRgp@wRon@mZg~@oRai@mZqv@eQk'
        'b@aa@m~@wX{k@oQ_]y\\}n@mTwa@kl@waAoh@{v@oOeVmj@iv@uOkSib@oh@mE}IyFeK_D}HeB}H_AuH_@{JHaEPkDb'
        '@oEn@uETsCLyBHsAV}BtAkB`B}Cz@oBfAcDp@oCl@cEPoCFmDIaDk@yEa@cCiAiDeAqBoAoBwBwCmBaBeBeAgCmAcB'
        'e@_Cg@aDQ{C?iCNuC`@yBh@eEh@{C^sFn@eDVsH`@eG?mI]yI}@_JuByGgCeG}CgFgDwFqE}EiFuCsDsIqLeX{d@a^'
        'qp@}LyW}Ni[kLeXaNq\\oPsc@iQag@y]wcAw`BizE_G{QgPuf@sQil@eTat@iMae@ehAwjEwB}IiF_TaEgSyCoRoBqR'
        'oAmQo@{SQ_V`@{UzAaX`B_P~CsTvFcXbEgO`FsOxLmYfKaRfLcQ|AoBnL}NvFqF`H}G`GaF|ImG`EsCxDeAnAk@tGy'
        'C`GcC~GwBdDy@vEo@zES|CH`EZtFdAtHrCxPlIlCuHcEoKkJoYgAeFoGuLiA}C{@kBQqBk@iB_AyAiAaAuAk@{AU{A'
        '@q@J_KmCcMyFoByAkAy@mEaCsNyGc[uNcOwHgaEcmBsrBs_A}rA_o@gnAqk@kvRudJkvKieFwmAuj@qq@wWsbAya@{'
        'NwD{JqAaKm@i|Au@uZ^ob@xDq`@lEm[lD_hBpS_PfAoOd@_NPkPa@eMiA}NiCoP}DkIqCsEyCoCmEeCsG{\\sgA{AeE'
        'kCkFeGeHwCeCgFwDaNwHcDcBkG{BkIeAoFC{vAjDm_CrGcYb@_IAeLe@erCwQeJcA_G_A}FcBeCsBwBeEwAgHeUi_B'
        'cIwn@uCeRwCsMyCoImFuKqGmK_CaDuE}EgFmDyFaCcHuA_Iy@ot@SoTi@eNw@gOmBiLmCsjAm^qfAw]u`Am[}h@}Pm'
        'QmGmIiEyFoEoHoIaKqNyv@mrAcDsHuAcEwAmFeAsG{@{HkB{WsKooAoEqk@eJagB_AwLu@yEgA{D}AgEgC_F{ImNcm'
        'AsgBgkCe|DsK{OsH{KyiBqnCgeAs_BgbBodCc~CetEu^ec@_t@{w@cbA}fAavDsdEclBatBmbAsgA}EcFcE}D}LeKq'
        'IkFwGeD_OgGcFuDiKuMyF_GoHgF_JiF_`@kWsf@y]cI{FwZkWeBy@_Cu@qHkA}IyCsi@kXwRkLyGyCoKcDs`@mJaFm'
        'EiPaTyLqK_QaMoKgGwC}DiDkLmIgh@qBuFoG}C}P_DgNmHsi@ak@eIgH}XeTuBuB_CwEg@qCe@uEe@w_@QeEmAmGyL'
        'eb@kFaQgB}HWeFb@y`@f@ma@HyC@wEa@qD{@kDqRol@sAcG_AiHE_E`@iFhB_ItNch@tCgK~BeJhAoIp@mHfAaKq@S'
        'OcDaAqRCsMG{ICwGAgBAmHAcAqIu@eOoAeOcBuLeD}FsDeHmHwDgFmZia@aZ{b@eKcLsOsLiJcHwUwOi_Aya@iMkEi'
        'JeBuO{Ac[xCeVpBiMFqu@PsSqAoPoCoRyG{NgE_c@aD}Dm@eT_HwKsEyJuEmKuFqMeIaSsTiJgFq\\{KaIiBy`@eJsV'
        'cGwJwCeIeE_GiF_GuI}C}FsHqNq@w@oCcD{DoCoGmEkFyCcGsCyLgCoHw@}Fk@_o@cG{FYqY{@yEOal@cBoAIqD]kM'
        'oAcHaAm`@{G{x@cPea@uIwZmIiMgDyKwCaLmCiRgDeSuCyIaB}NcG_t@gk@m_@{W{H_GeEuC}@o@mG_E}PmLyDcCkC'
        '}BeEkI}BgIg@wCMeA_@{@m@k@w@Y{@Cy@Pk@^gDRgBGmC}@kEgCiBq@yAaAcIyFmR}PsIgG{g@i]ib@yW}DwCqC{Bs'
        'B{B}IoLmV_b@}I}NyRkZwBkDuJeP_EwEaEsBsFSu`@_@gdA{@kwAaAePWen@}@mXq@}fBuEu{JsWazBgGo\\eCqW}Do'
        'UuGkbAq]mXsJgn@mU_p@gUmz@iYmPeE_\\_Gwa@oFwI_Aon@_Im`CiZi~@cLkcCq[sg@{IehA}UuYkFgPkBoRsAyMEe'
        'OZaUvAomB|OeU~@aY?yToAsJgAqEo@qGsAuWsFoGwAq_@aJyHgBeLwCmCm@s@OqHiBoIyBoKmCiDy@uKkCeJaCyI{B'
        'iOoFmCiANwEZwAbO}Apn@uGbHbO|JrThFpNChBqHiBoIyBoKmCiDy@uKkCeJaCyI{BiOoFmCiAuAk@aEeCoCkBgGqF'
        'oHkIsBgCmLaPwFeJ_CoDcLiQ{BmDeIgMqH{Lg\\oi@aKsSgGgRqEcSkBoKcAgJ_@mIG_G@}KPyHjDuw@hIueBbAiZPg'
        'V]sIw@uIeBmJgC{IgH}ScIwSmMkYcLyWcMkXmCuFgQ_`@ao@{vAmGuNe\\or@iOo]gDuHkD}J{CaKk[sqAuMei@mCyH'
        'yDaH}CgEoDiDyB}AyKwFcFsA}B\\{AgAhAgCtAgB~AsAzI_FzTqKfEuDnBiCrCkFrBkFfAkEhBsHbA_Ij@qKPaLQoLk'
        '@yNkBcJiCgGoYqe@_]af@aZa^i[yXoFiFaE{FuCqGuCcIqCwJkAkH@uIp@qH`BoJrR{m@bUam@ve@qyAjHgSv@yBdT'
        'kFhBu@hDsB`DeC|OwNhPoMbGeDlb@sQzJyErJyGv]}\\xUoTvXaQpv@ea@|NyHhW}MjaAck@hFoChFiBfSaEnKmC~cA'
        'q^tE_DpBoBps@}{@|Xaa@vQgRdb@s^pTiQbOgRrWkOlh@k`@dTwVfCoBr@ex@WmLkAeLwAoJ_DaKgJuV_@_BGmBJyB'
        'fAgEjJiS|`@qo@jAoA|EmEdRyJb\\sRhSgN~EeD|j@u_@dJaGpEmDpCsCjv@e}@hLsNzAgC~@{AbCwFhBeFdFuRtHyP'
        '|IsPxC}J|AaIx@yIrAeQhBi]Z_GZqFz@yWNaGBqBBoNS}Oy@i`@WyCgFqReAaDoKe[sBeGiHoQmC{HwBwI_BuQm@wC'
        's@yByAcDoOaYoA}B}BsF{AyEcTww@y@uC{@wCqFeOsFiN{_@{u@{IuTsDuKkDoK}AoEcEmM}^qdA[{@cIaVmK}X}Zk'
        'v@iaF}bMiGwPwMya@aGkTuEmRe[o}Acg@qdCid@g~B}o@ocD_k@osCmLuk@uGi`@{CqVmA_M_AiLaBcXwJ{vBeBw]_'
        'Cy`@cDwd@qD{_@oDc\\eEy\\{Nc`Akl@okD{`AuyFyBmOkCmTyn@emGsBeScEyYcBsIcCeKiEsM{DuJyDyHeEeHuEuGk'
        'EoFkJmJ_LeJaG}DiIuE{LsGgNwGsj@kXih@kWyJaGgL{HiHsF{BmBmAyA}@eAdCyEdQmYdI}MhCgEn_@_o@pCgFSuA'
        'iAmD}@oAaB_B}BoB{Am@_AGo@@aB^`EuDvAwAlAgAb[mZjG_G~LiN`IcLxDeHxCgIlBaHzBaL|B{PxK_hAjJwaA|Ck'
        'ZzAqJlFeShEqKdIgQlMyXtKuUnHsObFmJ|DkGpFuHjG{EfFwCdIgCvGuAbH_AfNgAba@{Bxc@wBn_@gBpiLcl@zoCw'
        'MfOAbSn@js@tF`gDbYvi@bEjv@zGtGrAnCj@hJhDvExC`JbIpC|DtFlJfGvMxZpm@~{@vfBnJbRh{@`eBzzAvzCpvC'
        '`aGrR``@j]xr@xRx]fPlWtUrZfUfUfJhHnLfJf[bU~o@ha@h]|RrcAhm@dm@x]xp@v`@zrDfwBdbChvAphF`wCngDx'
        'lBzwDpwBxjBxdA`PnHzG|BzQlGfVzE~SbB|UJr^g@r|B_Hh{DoLjqBcGzeBkFzjBoF|qDoK|f@yAtiCyHn]gA`Oe@p'
        'j@cBxVl@dXGrC\\rBd@nAdCjBhB~BbAjC\\jCOvCeA|BuBvA{Cj@sDCgDk@aDoAkCmBmBeCgAqCYqCRsF{CmWw\\qLsNa'
        'i@iy@iIiMubAi}AeVk_@}qMufSyQuXqEoHqCqF_EaGkCaGqAcFE_CAyCP}Bm@qEu@yAcAcAgB{@mGcHwC{EwEuMaAq'
        'EoGuZqA}HwCuU{BgWcCuWmCiZeBiQmBiOkDcQaDqMmF_QqUmi@sNs\\sAmDw@qBsEeL{D}IqA{GaCw]W{FqAkO_@uFs'
        'Cs_@QoC{@_^h@}CtB{EzDyC`DgBfKgDzAa@nEoAxHoBjAYjE@~AFtCPv@X|@Dt@Ip@[h@i@\\u@PyBCa@m@cBqAaAo@'
        'K{@?oCq@cCU{Ac@kAIuBqBgJ}GaJkH_IiLeEmEwVm\\cB{BqOkSgIeLiUuYmKiNa~@umA{\\yc@{w@wdA{TuY_b@wj@k'
        'DeG{C_HqBmGqAqFaBeI}Jwl@aFkZoGu_@kYcgBy}A{sJ}H}k@_Foi@cQaeDuE}Vw\\y~A}E{OiGiMsYa_@}b@yl@ma@'
        'ir@qTsZoWoYib@{_@}FyIyE_L_DaPgPq_BcIcy@qB}`@XcY~C{\\fF}\\zDq[b@{Fb@{PiAmr@i@cG_D{LoGqJcJ_HqK'
        'cCcJPoHpAqGfCkGtFkE|HyEvMcFbGuItEgPzEsh@lMyKl@oOiA}g@uEq`BsFaCI_k@iBqh@yA{zAeF{^sH_I_BmAp@'
        'yF`DqJxDsV|BkMo@}\\sJis@eZ]uAc@iBys@cp@{\\}]gPkTiEiLvGgC]wBFiCvAcIpHyc@l@yF`@}GH_Ni@uNw@oIg['
        'yyEeD_g@cCiQ}F{RoF_QkFgKmIeF}KeBcn@I{\\u@ul@gEaJL_WxEqHvAsKvBoLfBmF^}f@dBoLL{MNuVu@wKuAkJ_C'
        'kHcCmCcAgSsHm}Amn@ge@qZgMiI}h@g^gIoEaQiE}aAyPcUsAcz@uCuf@_B}AMcFmBgBqA}@eBSgCTsBzBkBhHuBjQ'
        'sA~`@cEdMiCrMuEvSmJtHuDpD{C`B}Dd@eDOoCk@wBkAyB{BcB_Bm@_Cu@uDo@ei@oB_z@oCsHWw}A{Bi{@i@wLNoC'
        'BiCJyHr@at@dKuwAvEeSVuXs@aNLaGd@uHlAqJxC{K`FwcArg@yYzP}DxCmT|OqXfSgKdEwOzAuMAkKsBkK}DoTeJi'
        'OmEqKsAaHa@uHHeM|@{_@vDsd@pEabAxJmfDz\\kfAdJewEr^}k@rEaDV{K|@}dAlI}vB|OmBL{|@`AqT[kIiB_XcJ_'
        'RoEwOcCscAsJiF_AiI{BkZaRgGqC}FoAuNgBeMuAuM}A}CMeBHmD|@gBfAgCjCiKvMkBjDgGpRuCnGwCvDiGnFeHxD'
        '_D`AqDJ_FSas@cQqFa@yMfAcEKsEi@gSaCaD?_EbAaD~CcCnGgG|]}F|Z{@hGGdDJnKs@rEy@hByAbAkBLsASsAi@u'
        '@iAc@yAMwBDwBd@wBt@wAxE{Ox@mIhCkk@a@mJmAkM_DoI}AmIgB}]}@yMi@qLwA_FmDeCsEBoAr@mAp@aAvEVrFjA'
        'fDjHvUpC~MxJtj@]nEmAbDiCtAcE@kDeCwA}EyAe[m@iNm@_H{Pwe@}Ook@{Lwf@gI}]sBkMcAeKSsCcAy[e@sGyCc'
        'FaDs@uD~@aClEc@bCIrCvJp^pArJfDpa@vCnc@bBp_@fBxb@Tn~@UnZ{@bXy@f\\LhE`@~Cj@rBx@dF@`F]|Bk@nAmA'
        'nA_Cd@eBFeBS}@o@s@}@o@}A[mCEaDPkMbAkg@EqGaAiJmSahAsB}IwG_UcMoi@yRkn@gJoZal@miBcEwNeBuJ{Ew]'
        '_A_JgF}y@QkGJeFXmDlGuYz@oFpA_PXqFJ}FGyEc@kHy@aFiCaKeAeCk@cAkFwGk[c]mGsIiIgO{E}HqAwAoA}@mCK'
        'cZGiI]kF_AyHwCau@_b@cD}Bkb@m]{CyBqDqB{w@s^yC_BaGcEiv@os@qByAwJwFiCiBaEqDgEuE}TsYaEsEmEgD_E'
        'qBaEoAaI}AcKeCeTiHm]{Oi_@_X_DaB_G{AwCUaDAkrAMmCH}Gz@sIxAmDRk@Ak@Sa@s@Oq@SkEYoIcCww@sAkX[oD'
        'cAoFkH}UsCp@mLnByCj@wJzAmVpEoOdFeMbFmVxKqc@xSmNrFcAr@g@fAwC~P{C`NoCpIwA`DcBvCsIdLmF|FcInF_'
        'RlKkDjAqDDgDOaOsBwE_AeHkB{QwFmTuJiGmDuCsBgKoJgOsO_XaWkFuH_HeLiJyQmO{[uA_BeBoAqAq@uKaDiCqAw'
        'AcAuL{JqDgByAc@qDw@cYcEst@}GcYyDkv@mMqZ}FwQkCiY_CkF_@}k@wHuBq@iCaA_^mF_Gm@ksAoJqDQ{Em@aX_L'
        'mH_BiFw@k`@uCkTyCwr@kM}ZeJoY}Je^sLoLoDaP{EsMwC{v@yNk`@sIyOiCsKyBmVwHiYoKkQsFmRoD{h@sIejFi{'
        '@_|@oOuIqBkHaCmNwGwYqQeGyC{JcDwMyBmu@sKoa@aGgp@qJaKwAorAaRmNcBoMcAaOw@_NYqKA{VdAkJfAcLxByM'
        '`E}jAnf@mKpDwKjCkK~AcDXiF`@qNr@w`@d@un@Xqm@lAcGGcGa@sMmBiHaBqGqBoGmCiH_EoM{JiHyD_DiAcEmA{K'
        'iBmKaB_G}AuDkA}FoCuH{EsEmD}QsOiPqNkh@cc@gLwI}FmDwFcCgDcAiKmBua@uE_b@mEkVcC}OgBgBMc@b@_@j@W'
        'f@Uj@_@pAa@lA}@z@k@d@i@`@gJbGyG`EsB~A}BbC{DdEeFlEoUnNu]tTgEfDmKrLuC`CmM~GwTrL{MzH_RjK_\\`Ro'
        'EpBcLvDoFpBwB`@iBDgC]{ImBuFq@iD@aOdAgX`DiCj@qBnAy@jBkCfNmAdCgCbBkDf@sYC_ZAeFq@wFkBcH{CwHsD'
        '}KcIqVoSoHkHuCsDw]si@_EuEuOiJsNmH}NeJiZmViDuBgEgBqEy@{Hy@mH}@oG{AcN_EqQgGcNsEkEkAkEy@gEQ_F'
        'Ned@bGg^jEgE\\iD@aD]gD}A{VmOmGcFsBgDmA}E}@aC_CaCyEmC{G}@mOa@qHF{FCkEcA}VkPoNmJgIiFuGwCiGkBi'
        'WeLkJyFmKaJ{d@mg@wLsPqXi\\q\\qa@}Xq]oMaPoEiEkFoCeOgEqIuBeFaBmDkCwD}FwD}JoDaR{GkUsI_VaGeLwKqO'
        'eN_Om@_A]y@]_AMy@Cq@@uAnDd@xBPxKh@nHTrG@|HI`DGpCOt\\aBjK]fI?lENnFf@tGbAxIpBfa@jK~h@rN~d@bMp'
        'OrCnDx@`Oz@|I?jJQnFo@`C[dJ}AvQoCpF{@pB[fGiBzBa@fOiC~Dy@fBg@d]}H~v@sQ`iAiX~EeAf}@gOfToE`Y{G'
        'v`AcWhLqCxKcBfK_@jLPpkAjHfJd@pLTdJ[fI}ApIiDfN{Hxf@i^bOwIzl@yZfDaBbKmGpLoIfEuEpBuOpBmMhBuHb'
        'Jca@v@}CnBeHz@}BjAqBhKcP~Wy^~DmEpYaTbFmE~b@ij@bd@gk@bD}CjBiAfBi@bC]p^{@vFu@`K{B`HqCjE_DpIe'
        'HnGqH|DkHtHsO`CeDvBiBfHqEbFqCfF}Bnj@qTht@w[|d@uV~DcBvCOvCXr`@zNjLnF~k@`a@jn@ta@rlAd|@nCpAf'
        'BPzAFxD]jC_ArhBg~@|BmAfB}AtBmCha@u{@xCiEjDqDjDcCtp@e\\fIqD|DiAxm@}JhGsAlH_Cxb@mNh_@cLzIkCdD'
        'k@tDKv{@dEtDDzEWlQkCrDIpD\\jCx@rItEhJxG`CjChAzB^pARdEKhDgAtJ{Nhx@cAjH[dG@xFz@tU`AdLlAbIjK`d'
        '@l@~EBvDU~Ce@tCs@pCsFjO{@dDs@~GEbI?tCDnCf@nBjBhBfBr@rC?zC]xCkAfl@cM`IuAlKsAzu@_I`C]jDsA|Bu'
        'Bp_@{f@rFqJnA_DdCcIzDsO`Hg\\~H_b@rEqc@tCsQjG}YlUkcAzLgj@|D{NvCmHbBwCvF_IrF_FrCoB~DyB|DqA`Ju'
        'Brp@sHnT}CbHkA~Bo@fDwAbEaDdc@gc@fC}BbRiRluBcvBtaBmbBlkCqlCdLuL~McOhKmMxMyRdTa]zL}Q|DqFjF}F'
        'rFyEjGcE~GiEz[yQnF{CbEyBhmA}l@rKuElMsE~I_CfJoBxHgAbIcA|XkBrwByIrFGlNLtR`AdM`BfHzAdN`EjTvIj'
        'Z|LvJhChIv@~EHdFa@|HkBfJwDjOcHjCo@~CKhCLrEr@|d@~LrqGjhBlqDtbArPtEth@~NbIxB`dAhY`{@dVt|@fVj'
        'SvFpqAv^~uAx_@tUvGbMlDxLnFpJxFbq@jc@hj@p^vD`CnThN~@l@`FnKxAxCHv@p@zBv@fAfAt@nA`@rAFrAObFh@'
        '`Ib@xN~B~m@hQvEtAl_@bKlOjDpUzDlj@vOtj@~Od^xJn]pIfi@zK`_@hGfRrCl\\`Ex\\hDbQvAzZfCdSz@jQRfOCzO'
        'g@hJi@zGe@hM{A|WqEtP_ElLqDjVcJvdAug@~HsCtJ}BzPeC`Vu@lUpAbcCh]|`ApNjpAnR~b@rGr|Dnk@hi@xHjOx'
        'BzJjBlL`DfPnFbYnLbHlD|VnPbLbJtElElEhE`KdLjKnM~i@ft@tKlMdPzPvV~T~S|OjZtRvNdIzY~LxPvGnz@jW`j'
        '@|N~ZfHxu@zShj@jPvi@pUxVfNfOlKrMdKrMtMnMhOjP|T~a@jn@fUpYhi@hp@hZx[`_@b^|ZtXx_@lZ`aBvmAba@l'
        'YlZbVb[`Xn_@fWtqAb_Alp@~a@zf@lYriC|wAb_C`pAh_Afh@rtAfs@lj@hUrf@nP|k@vOjb@~Ibj@fJr\\dEr`@zCz'
        'b@dCbe@dAf`@Rh[Qxd@wA~b@wCbd@oEra@aFrfDsf@faDyd@ta@}En[_CtUoAn^_@~\\Pt\\rAt]nC~ZvDt\\bGl\\|HvT'
        'pG~NbFfY`LlY~Mb\\zQbTnNbSbOtWfUpYxYrS~UnqAlaBnHzJdzGjpIru@paAzm@lt@xeFhzFn~BvgCtz@p`A`XnXfa'
        '@z_@`b@`]jiAr{@tlBbwAb[jVpXjV~MbO~QvTt]|h@|Ov[dOd]t[p|@~Q|d@rLnVlNpUxNfT`KlMvV`Yx^h]|a@|Xr'
        'YtPlJtE~r@x\\lW|MlSrNjXjShSfR`o@nr@nmEvcFpu@zz@dbAloAfk@~x@r\\hi@z`@jo@`o@vkAvuDlvH~Wde@~U~]'
        '~_AnrA|FlIzGrMpCbF|F`OjAlDd@vBb@p@zAjAnBXtIjEbBrAhFzFpD`FpBlCtiAz}AnRfW|PhT~f@nn@fSrVrE`Gn'
        '@x@|JzLbcA~nAbBtBlApAlDpEd@n@|ApC`AbCx@dCb@vBRzBDlBGjB_AbAo@pA_@xAO`B?`BR~Ae@vCgAvEcDrH}Ej'
        'DiDxA{Ap@cPfHad@lRst@|[uJfEcMrFqp@rYqiBjx@ewD`bBqs@f[}qGprCqP~HgTtMaNxKkyAjsAs[vY}OnMiH`Fa'
        'L~F{_@vPyz@n^i_@hPslFp~BkYbMeLzAyEt@{Cf@iBXsB_A}BY_CNuBv@cB|AgAvBg@jCEjC\\fCx@xBtAbBdAp@lAb'
        '@rAPvChBlBbC`CdFElJEnh@l@nJpDhYnFlPtG~M~NxUnJzN|K|P~Uja@j\\ru@|d@jcApFnf@N~AvIrtBbGpaBObNaL'
        'h|AyO|`Bs@zQt@vVzHtjCnHfvBUjH}k@~mDkJ|g@aJ`i@sIne@cD`P}\\dtA_W|`A_CdHeo@x|AaGlPuE~N}Lfc@_e@'
        'neBa`@x~AcCxIrAzBnu@ljArSr[|u@hkAvS`\\xQjYbd@~q@pVda@dYlb@pR`Yz\\tg@hWx[jZjZvUtQ~CpBxWrPxYhN'
        'hZjLj_@xJhrAbUlo@pM|a@nMjTfIh`@hR`s@r^hcAjl@bgB`rA~YtSlUlN~[jP`r@rXx`@rMba@`P|LvGhNfKtNjNf'
        'CjCfPxX~CfGjAjCvOp]lUdl@lb@xeA`J`UdNvYjHzKtEdH|m@jw@jUzZth@py@`NbUxAvBzAtBzOjUlGzK~AzBt@dB'
        'x@lE|@|AGVOfBHfB`@`Bt@rAhA~@fCp@`BlAdH~DtKzHjCrDdCpDhFdI~AbCfHpLjZfq@jEvLhK|_@dFxPrLrYvHpN'
        '`Xzf@pQdZlS|Y~g@nn@pGxItGjLt_@`z@ja@|z@vHzM~L|R|MxRji@xw@|PdWnMxS`CzEhB`DdCzEzAlEhA|E~AnKv'
        '@`MTtHPpTXpcDCdOYlVo@rSwBrh@m@lHObBgEtXu@nEsCnPaAzIAt@QnIFtEzEbe@hEnVpG`Y`FxPnIjS`JzMfo@xr'
        '@|iBbtBz]p_@tl@xe@rThStKpLfJzRzHlYvF`Uvl@`gCxU`aAp[frA~BdKp@~BlIt[vL`c@r@hClK~]nJ`\\fNde@~I'
        'lZfBdGnLv`@hOrg@jiBbjGva@duAnp@lzBvBlHl@nBpCnJfCxIhE|NfP`j@tOrh@lXr~@pq@h}Bv}AtgFd@|Ad@zAr'
        'iAhwDbNhd@pYh`AvXj~@fFxPpHdV~GtRdKfUvMfSd}A~oBzdA~rA|cCv~Cn^de@hJ~OjFhNpgAfnE~Ux}@~IbYbIjO'
        'jHhLr`@li@vHzMnDxJ~CtM|EhXxL|r@vEzWpFf]nA~VvFnwChh@{AzMFn`AtKdRnAnEBvFYxH_CrIcD~h@oV~IkEb_'
        '@qQxEmBnFsApFq@fFIhJf@lt@nHjT|AlLVxMk@lKcCtF}BlHgF`DuCnBeCzCkGvB_H~AwGpAkJPiIAis@PqOxC{\\fF'
        '{b@|Jwy@xI_~@hCcZ~@_M^aJ^oNFkN@cAQo`@UaQe@uPyIwdBJaFj@qFbAaEvB}FnEmHtImJnDqCvEyCxUcMxDkC`D'
        '_DpCuDvBuE|Sei@fOy]dMoX~G{M|NyUvH}K~J{KjHoFvi@{]jJuGpBiBlEgFrBkDzA_FbBmPzGgw@hBwQnBmOdKso@'
        'j@kId@c~@GeIYgKwC__AIiC{AgYoDqh@uFay@aBk[WaLKgLvByn@x@oSb@sGdAoGpAmElB{C~BuBdCaAnCi@zh@ZfC'
        'QpMkBzG}BrD}AvEuClK{Id`@_]vFgE|IyF``C}sApO_I~KyElJmDhLoDhT}F|`AaV|XoHfY{HzJuDnS{IlSaKhKoEl'
        'FwArEy@j|@}LhJ}AzHcBhPkF~JaDx[mK|ZsK~H_Ef@jBbBjGdHlXbCxJl@bD`@|Cb@fG|A~WhAdIvBjJhCjG|BnEtD'
        'rFlD|DrDxCbEfCnDdBpDrApAh@hJjCxEpBbBz@x@t@|@Z`AF~@Ox@a@n@u@\\aAbDeBdB]vIo@vCPbBb@r@v@~@^dAD'
        'dAUx@k@h@aAxBq@dCWnC@j@{BhCuIvKm^jA}GVuDJqHG_D_@cFcAgGjA_AvCrAlErGrWhV~HdGzHnEbSxGdPnDr[dF'
        'fW`Dba@`EbBp@hBr@bGtHzJtGdIvCfJhEpHtBrKfQ`LzMd\\l\\dGhPlDhFnFfDnXsAhH`AvHlEfb@lW|W|MzChJxBbF'
        'dDhA|Po@nJHpX|DlPhFfSlNdUfRpUrJ|H|BxOp@pGzClDdFlHrTta@v_@fg@|m@bRjSt_@xOzP~MhDz@h`@bHnKjDt'
        'GdHlLtJbRrC|JtCtY~OdFxBx`@fN`QfKbEdB`]~EtIrE|JbE`i@bNzh@`MrGdDhKjM|\\tM|d@zSjEdArU`Clc@pI|s'
        '@~Xl]lOns@zk@tJfH|OtJ`BzBjA|BfElNnCzGhHfN`E~F`FlE~FfGfLtOjArCjDtO`CfJpB`U@`FbF^xCYxBm@|BsA'
        'zH}JlBsCnCqCjFoHnAeAhBBbB[zAy@hAuA|@gBvEoDzBaB~DgD`I}E~E{CnO_Kj_@i`@jXgYhF}D~FmCnBk@hFiAz^'
        'gEhJuAzB[pGcCtCgB`CgCpBiD~Qk^rQc_@hAsCnEgLvBmJdB_JlAiEjBkMRgBl@u@VeAdDaFvBuDpAiAvBoBxHqElO'
        'cJb@WjAgB|@@r@e@V_AMeAk@o@bDuKvEoL|EoJ~E}JpToa@hJ_MfIaKdJuJvFgD~D_ArEYdP?jGP`BWbAq@rAWeGuL'
        '[i@wMuVm@gAoDqGaH_M}@eBuKsR}B_EeCwGwAoCcAeDkAgFk@{DcA{F@]fAcV@sGbBiNpBoMlAkFp@cBfBcEtCqAdE'
        'k@~Hq@`V}B~Fm@`F_@bDL`CT`FhAb@uG`C}Z\\mFvAgVJsHfBwv@fCo~@T}IdBkQxFsg@jOsyA'
    ),
}


if __name__ == "__main__":
    main()
