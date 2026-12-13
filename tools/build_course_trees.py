"""Derive local crown samples for the three Sihl Ride courses. See studio/field/TREES.md.

--check needs only the standard library. Rebuilding needs NumPy, SciPy,
pyproj, Shapely 2 and rasterio with HTTPS, LERC and ZSTD support.
"""

import argparse
import hashlib
import json
import math
import struct
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from build_swiss_routes import ROADS, decode_line

STUDIO = Path(__file__).resolve().parents[1] / "studio"
DEST = STUDIO / "field"
CITY = DEST / "zurich" / "trees.stems.json"
RADIUS = {"alpine": 2304, "buchenegg": 2304, "zurich": 3072}
CLEAR = {"alpine": 6.3, "buchenegg": 6.3, "zurich": 7.3}
TILE = 1024  # metres, four COG blocks
PAD = 16  # enough halo to measure the crowns crossing each window edge
MIX = 5120
HEADER = struct.Struct("<4sIII")
RECORD = struct.Struct("<HHHBB")
# SHA-256 of the ordered decoded NFI windows and the optional city extract.
SOURCE_SHA = {
    "alpine": "ad472968dde03fac1b6189865be8d1bb2666fffd26c2dd2a1c0e0629b12f2293",
    "buchenegg": "b9add41a28e499c7d414ba7651cd99e967d85bc7a7cd8b5acaed7c1d98dc3d87",
    "zurich": "59193bb6c79eb193d49b9a9f7a609e9152a4a9aab15831d86913c8d927836195",
}
# SHA-256 of the released tree samples and shared artwork.
ASSET_SHA = {
    "alpine": "9f2d9c93505f239129e1ca8c85f5d9f9c634134685db432c943cbeb27b3d92c4",
    "buchenegg": "67848f610447d2fe9e10279fb4d69c89128ac97b0bf02196c5e1dfd928f1aff0",
    "zurich": "e8f01c87d708b3d454dd85bd8d76b4a2da5f3c026876b50aabca443ed866fb9d",
}
ATLAS_SHA = "663075a14959f870953f91dbce4ebefadb836089867b5ad21e722445adef410c"
CITY_SHA = "27d0502aaa52a9ffc1bc0bfae6523b3c4a4823225291d18d53af652fb8f206d6"


def road(key):
    from pyproj import Transformer
    from shapely import LineString

    lv95 = Transformer.from_crs(4326, 2056, always_xy=True)
    raw = decode_line(ROADS[key])
    published = json.loads((STUDIO / "routes" / f"{key}.json").read_text())["points"]
    return (
        LineString([lv95.transform(*p) for p in raw]),
        LineString([lv95.transform(p[3], p[2]) for p in published]),
    )


def city_snapshot(line):
    """Freeze only surveyed Zurich stems near the shore, from the city's CC0 WFS."""
    from shapely import Point

    query = urllib.parse.urlencode(
        {
            "SERVICE": "WFS",
            "REQUEST": "GetFeature",
            "VERSION": "1.1.0",
            "TYPENAME": "baumkataster_baumstandorte",
            "OUTPUTFORMAT": "application/vnd.geo+json",
            "SRSNAME": "EPSG:2056",
            "BBOX": "2682800,1243200,2685500,1247300,EPSG:2056",
        }
    )
    url = "https://www.ogd.stadt-zuerich.ch/wfs/geoportal/Baumkataster?" + query
    with urllib.request.urlopen(url, timeout=60) as response:
        rows = json.load(response)["features"]
    conifers = {
        "Abies",
        "Calocedrus",
        "Cedrus",
        "Cephalotaxus",
        "Chamaecyparis",
        "Cryptomeria",
        "Cupressocyparis",
        "Cupressus",
        "Juniperus",
        "Larix",
        "Metasequoia",
        "Picea",
        "Pinus",
        "Pseudotsuga",
        "Sequoia",
        "Sequoiadendron",
        "Taxodium",
        "Taxus",
        "Thuja",
        "Thujopsis",
        "Tsuga",
    }
    stems = []
    for item in rows:
        info = item["properties"]
        if info["genauigkeit"] != "Eingemessen" or (info["pflanzjahr"] or 0) >= 2025:
            continue
        e, n = item["geometry"]["coordinates"]
        if line.distance(Point(e, n)) <= 350:
            stems.append([e, n, info["kronendurchmesser"], int(info["baumgattunglat"] not in conifers)])
    if len(stems) < 1000:
        raise ValueError("Incomplete Baumkataster extract")
    data = (json.dumps(sorted(stems), separators=(",", ":")) + "\n").encode()
    digest = hashlib.sha256(data).hexdigest()
    print(len(stems), "surveyed stems, SHA-256", digest)
    if digest != CITY_SHA:
        raise ValueError("The city register changed. Review the extract before updating CITY_SHA.")
    CITY.parent.mkdir(exist_ok=True, parents=True)
    CITY.write_bytes(data)


def windows(line, limit, step):
    from shapely import box

    left, bottom, right, top = line.bounds
    for x in range(math.floor((left - limit) / step) * step, int(right + limit) + 1, step):
        for y in range(math.floor((bottom - limit) / step) * step, int(top + limit) + 1, step):
            if box(x, y, x + step, y + step).distance(line) < limit:
                yield x, y


def acquire(cache, key, line):
    """Read only the relevant byte ranges from the national cloud-optimised GeoTIFFs."""
    import numpy as np
    import rasterio
    from rasterio.windows import Window

    limit = RADIUS[key] + PAD + 4
    cells = list(windows(line, limit, TILE))
    jobs = [("grad", x, y, MIX) for x, y in windows(line, limit, MIX)]
    for x, y in cells:
        jobs.append(("2019" if key == "alpine" else "2025", x, y, TILE))
        if key == "alpine" and x < 2676500:  # western edge of the pass, in Valais
            jobs.append(("2021", x, y, TILE))

    def fetch(job):
        year, x, y, size = job
        path = cache / f"{year}-{x}-{y}-{size}.npz"
        mix = year == "grad"
        if not path.is_file():
            theme = "waldmischungsgrad" if mix else "vegetationshoehenmodell_lidar"
            product = "landesforstinventar-" + theme
            edition = product if mix else f"{product}_{year}"
            url = f"https://data.geo.admin.ch/ch.bafu.{product}/{edition}/{edition}_2056.tif"
            pixels = size // 10 if mix else size * 2
            config = rasterio.Env(
                GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                GDAL_HTTP_MULTIRANGE="SERIAL",
                GDAL_HTTP_TIMEOUT=45,
                GDAL_HTTP_MAX_RETRY=3,
                GDAL_HTTP_RETRY_DELAY=2,
            )
            with config, rasterio.open(url) as src:
                pitch = 10 if mix else 0.5
                row, col = src.index(x, y + size)
                if (
                    src.crs.to_epsg() != 2056
                    or src.res != (pitch, pitch)
                    or src.xy(row, col, offset="ul") != (x, y + size)
                ):
                    raise ValueError(f"Changed source georeferencing for {url}")
                a = src.read(1, window=Window(col, row, pixels, pixels))
            if not mix:
                a = np.rint(np.clip(a, -1, 100) * 100).astype("<i2")  # centimetres, negative = no coverage
            np.savez_compressed(path, a=a)
        with np.load(path) as tile:
            return hashlib.sha256(tile["a"].tobytes()).digest()

    digest = hashlib.sha256()
    with ThreadPoolExecutor(3) as pool:
        for entry in pool.map(fetch, jobs):
            digest.update(entry)
    if key == "zurich":
        digest.update(CITY.read_bytes())
    checksum = digest.hexdigest()
    print(key, len(jobs), "windows, source SHA-256", checksum, flush=True)
    if checksum != SOURCE_SHA[key]:
        raise ValueError("Source changed. Check the coverage and attribution before updating SOURCE_SHA.")

    @lru_cache(maxsize=14)
    def read(x, y):
        yr = "2019" if key == "alpine" else "2025"
        a = np.load(cache / f"{yr}-{x}-{y}-{TILE}.npz")["a"]
        if key == "alpine" and x < 2676500:
            other = np.load(cache / f"2021-{x}-{y}-{TILE}.npz")["a"]
            a = np.where(other >= 0, other, a)
        return a

    return set(cells), read


def padded(x, y, cells, read):
    import numpy as np

    body = 2 * TILE
    rim = 2 * PAD
    z = np.zeros((body + 2 * rim,) * 2, dtype=np.int16)
    # The raster is north first. Leave the outside of the sampled region empty.
    pieces = [
        (-1, slice(0, rim), slice(-rim, None)),
        (0, slice(rim, -rim), slice(None)),
        (1, slice(-rim, None), slice(0, rim)),
    ]
    for i, target_x, source_x in pieces:
        for j, target_y, source_y in pieces:
            pos = x + i * TILE, y - j * TILE
            if pos in cells:
                z[target_y, target_x] = read(*pos)[source_y, source_x]
    return np.maximum(z, 0, out=z)


def crowns(x, y, z):
    """Find robust crown peaks. Recover actual half-metre sample centres after smoothing."""
    import numpy as np
    from scipy import ndimage

    size = TILE + PAD * 2
    metres = z.reshape(size, 2, size, 2).max((1, 3))
    smooth = ndimage.gaussian_filter(metres.astype("f"), 0.88)
    rows, cols = np.nonzero((smooth == ndimage.maximum_filter(smooth, 5)) & (smooth >= 280))
    core = (rows >= PAD) & (cols >= PAD) & (rows < size - PAD) & (cols < size - PAD)
    r, c = rows[core], cols[core]
    dy, dx = np.mgrid[-2:4, -2:4].reshape(2, -1)
    values = z[r[:, None] * 2 + dy, c[:, None] * 2 + dx]
    peak = np.argmax(values, axis=1)
    h = values[np.arange(len(peak)), peak]
    yp, xp = r * 2 + dy[peak], c * 2 + dx[peak]

    # Reject spurious isolated returns and thin lines (e.g. misclassified wires).
    dy, dx = np.mgrid[-2:3, -2:3].reshape(2, -1)
    support = (z[yp[:, None] + dy, xp[:, None] + dx] > 0.36 * h[:, None]).sum(1)
    good = (h >= 450) & (h <= 5500) & (smooth[r, c] > 0.58 * h) & (support >= 15)
    yp, xp, h, support = (v[good] for v in (yp, xp, h, support))
    east = x - PAD + 0.25 + 0.5 * xp
    north = y + TILE + PAD - 0.25 - 0.5 * yp

    # Twelve radial profiles to approximate spread and closure. Ignore a single
    # metre gap, but terminate each profile at two consecutive short returns.
    angles = np.pi * np.arange(12)[:, None] / 6
    dy = np.rint(np.arange(1, 12) * np.sin(angles)).astype(int)
    dx = np.rint(np.arange(1, 12) * np.cos(angles)).astype(int)
    radial = metres[yp[:, None, None] // 2 + dy, xp[:, None, None] // 2 + dx]
    covered = radial > np.maximum(195, 0.42 * h[:, None, None])
    edges = ~(covered[:, :, 1:] | covered[:, :, :-1])
    reach = np.argmax(np.pad(edges, ((0, 0), (0, 0), (0, 1)), constant_values=True), axis=2)
    spread = 1 + 2 * np.partition(reach, 4, axis=1)[:, 4]
    closure = covered[:, :, :6].mean((1, 2))
    broad_enough = (reach >= 1).sum(1) >= 8
    return np.column_stack([east, north, h / 100, spread, closure, support])[broad_enough]


def mix_rate(cache, east, north):
    """Deciduous proportion of the visible canopy in a 10 m NFI cell, or -128."""
    import numpy as np

    rate = np.empty(len(east), dtype=np.int8)
    i = (east // MIX).astype(int) * MIX
    j = (north // MIX).astype(int) * MIX
    for x in np.unique(i):
        for y in np.unique(j[i == x]):
            selected = (i == x) & (j == y)
            a = np.load(cache / f"grad-{x}-{y}-{MIX}.npz")["a"]
            row = 511 - ((north[selected] - y) // 10).astype(int)
            col = ((east[selected] - x) // 10).astype(int)
            rate[selected] = a[row, col]
    return rate


def refine_stems(rows, broad, width, read):
    """Move a unique LiDAR peak onto a nearby surveyed stem only with canopy at the stem."""
    import numpy as np
    from scipy.spatial import cKDTree

    city = np.array(json.loads(CITY.read_text()))
    valid = np.zeros(len(rows), bool)
    dist, target = cKDTree(rows[:, :2]).query(city[:, :2])
    for j in np.argsort(dist, kind="stable"):
        i = target[j]
        e, n, diameter, leaf = city[j]
        if valid[i] or dist[j] > min(4.5, 1.25 + diameter * 0.3):
            continue
        e, n = round(e * 4) / 4, round(n * 4) / 4
        x, y = int(e // TILE) * TILE, int(n // TILE) * TILE
        cell = read(x, y)[2 * TILE - 1 - int((n - y) * 2), int((e - x) * 2)]
        if cell < 25 * rows[i, 2]:
            continue
        valid[i] = True
        rows[i, :2] = e, n
        broad[i] = bool(leaf)
        width[i] = min(diameter, rows[i, 3] * 1.1, rows[i, 2] * 1.25)
    return valid


def other_roads(ways, points, surveyed):
    """Conservative trunk setbacks at side streets, tracks and junctions near each course."""
    import numpy as np
    import shapely

    lines, widths, paths = [], [], []
    for _, tags, coords in ways:
        if len(coords) < 2 or tags.get("tunnel") == "yes" or tags.get("area") == "yes":
            continue
        highway = tags.get("highway", "").removesuffix("_link")
        path = highway in ("footway", "path", "steps")
        if tags.get("railway") in ("rail", "light_rail", "tram"):
            margin = 1.7
        elif path:
            margin = 0.72
        elif highway in ("cycleway", "track", "service"):
            margin = {"cycleway": 1.25, "track": 1.6, "service": 2.0}[highway]
        elif highway in ("tertiary", "unclassified", "residential", "road", "living_street"):
            margin = 2.95
        elif highway in ("primary", "secondary", "trunk", "motorway"):
            margin = 3.8
        else:
            continue
        width = tags.get("width", "")
        if width.replace(".", "", 1).isdigit():
            margin = max(0.6, min(7, float(width) / 2 + 0.25))
        lines.append(shapely.LineString(coords))
        widths.append(margin)
        paths.append(path)
    line_ids, tree_ids = shapely.STRtree(points).query(lines, "dwithin", distance=widths)
    # A surveyed trunk on a promenade is stronger evidence than a footpath centreline.
    return tree_ids[~(np.array(paths)[line_ids] & surveyed[tree_ids])]


def building_conflicts(key, points):
    """Reject stems below a mapped eave or in a footprint. Read only the local SBL1 mesh."""
    import numpy as np
    import shapely

    data = (DEST / key / "buildings.bin").read_bytes()
    tag, count = struct.unpack_from("<4sI", data)
    if tag != b"SBL1":
        raise ValueError("Unexpected building format")
    faces = []
    offset = 8
    for _ in range(count):
        e, n, size, roofs, floors, walls, planes = struct.unpack_from("<II4x5H", data, offset)
        offset += 25
        xyz = np.frombuffer(data, "<i2", 3 * size, offset).reshape(-1, 3)
        offset += 6 * size + 2 * planes
        indices = np.frombuffer(data, "u1" if size <= 256 else "<u2", 3 * (roofs + floors + walls), offset)
        offset += indices.nbytes
        anchors = xyz[indices[: 3 * (roofs + floors)], :2].reshape(-1, 3, 2)
        faces.append(anchors / 100 + (e, n))
    if offset != len(data):
        raise ValueError("Damaged building mesh")
    tree = shapely.STRtree(shapely.polygons(np.concatenate(faces)))
    return tree.query(points, "dwithin", distance=0.5)[0]


def build(key, cache):
    import numpy as np
    import shapely
    from scipy.spatial import cKDTree

    ways = cache / f"ways-{key}.json"
    if not ways.exists():
        raise FileNotFoundError(f"Use the public road extract made by tools/field_osm.py in {cache}")
    raw, published = road(key)
    cells, read = acquire(cache, key, raw)
    rows = np.concatenate(
        [crowns(x, y, padded(x, y, cells, read)) for x, y in sorted(cells) if read(x, y).max() >= 450]
    )
    e, n, h, spread, cover, support = rows.T
    mix = mix_rate(cache, e, n)
    # Only choose the rendering form statistically. Never scatter the positions.
    seed = (e * 4).astype("uint32") * 0x53A9F363 ^ (n * 4).astype("uint32") * 0x80C378B7
    seed = (seed ^ (seed >> 16)) * 0x7FEB352D
    seed ^= seed >> 15
    broad = np.where(mix >= 0, seed % 100 < mix, spread > h * (0.38 if key == "zurich" else 0.58))
    width = np.minimum(spread * 1.05, np.where(broad, 2 + h * 0.41, 1.5 + h * 0.28))
    surveyed = refine_stems(rows, broad, width, read) if key == "zurich" else np.zeros(len(h), bool)
    read.cache_clear()

    points = shapely.points(rows[:, :2])
    dist = np.minimum(shapely.distance(points, raw), shapely.distance(points, published))
    use = (dist >= CLEAR[key]) & (dist < RADIUS[key]) & (width >= 1.5)
    use &= h >= np.clip(4.5 + (dist - 200) / 400, 4.5, 8)
    if key == "alpine":
        use &= (mix >= 0) | ((support >= 21) & (h > 6.5) & (cover >= 0.38))
    use[building_conflicts(key, points)] = False
    use[other_roads(json.loads(ways.read_text()), points, surveyed)] = False
    width = np.minimum(width, 2 * dist - np.where(broad, 2, 7))
    e, n, h, width, cover, broad, surveyed, dist = (
        v[use] for v in (e, n, h, width, cover, broad, surveyed, dist)
    )

    # Keep the dominant sampled crown, giving surveyed stems first choice.
    # Reduce far detail continuously without growing crowns or moving the edge.
    spacing = np.clip(1.65 + h * 0.109 + width * 0.045, 3.5, 9) + np.clip((dist - 250) / 240, 0, 6)
    xy = np.column_stack([e, n])
    nearby = cKDTree(xy).query_ball_point(xy, spacing)
    blocked = np.zeros(len(h), bool)
    keep = []
    for i in np.argsort(-h - surveyed * 60, kind="stable"):
        if not blocked[i]:
            keep.append(i)
            blocked[nearby[i]] = True
    keep = np.array(keep)
    order = np.lexsort((-h[keep], n[keep] // 192, e[keep] // 192))
    take = keep[order]
    origin_e = int(e[take].min())
    origin_n = int(n[take].min())
    flags = (broad.astype(int) << 7) | (surveyed.astype(int) << 6) | np.rint(63 * cover).astype(int)
    values = np.column_stack([(e - origin_e) * 4, (n - origin_n) * 4, h * 100, width * 10, flags])
    result = bytearray(HEADER.pack(b"SCT1", origin_e, origin_n, len(take)))
    for row in np.rint(values[take]).astype(int):
        result.extend(RECORD.pack(*row))
    print(
        key,
        f"{surveyed[take].sum()} matched stems, min clearance {dist[take].min():.2f} m,"
        f" {np.sum(dist[take] < 100)} samples within 100 m",
    )
    return bytes(result)


def validate(key, data):
    tag, x, y, count = HEADER.unpack_from(data)
    if (
        tag != b"SCT1"
        or not 1000 < count < 250000
        or not 2670000 < x < 2688000
        or not 1150000 < y < 1250000
        or len(data) != count * RECORD.size + HEADER.size
    ):
        raise ValueError(f"Invalid {key} tree file")
    seen = set()
    for u, v, h, w, flags in RECORD.iter_unpack(data[HEADER.size :]):
        if not 450 <= h <= 5500 or w < 15 or (u, v) in seen:
            raise ValueError(f"Bad crown in {key}")
        if not (flags & 64) and (u % 2 != 1 or v % 2 != 1):
            raise ValueError("Peak must be centred on a LiDAR cell")
        seen.add((u, v))
    checksum = hashlib.sha256(data).hexdigest()
    print(key, count, "crowns,", len(data), "bytes, SHA-256", checksum, flush=True)
    if ASSET_SHA[key] != checksum:
        raise ValueError(f"Unexpected {key} data. Review before changing ASSET_SHA.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate the bundled assets offline")
    parser.add_argument("--cache", type=Path, help="field_osm cache with the local roads and clipped source windows")
    parser.add_argument("--course", choices=RADIUS)
    parser.add_argument(
        "--refresh-stems", action="store_true", help="retrieve a new Zurich snapshot for review"
    )
    args = parser.parse_args()
    if args.refresh_stems:
        if args.check:
            parser.error("--check is offline")
        city_snapshot(road("zurich")[0])
        return
    if not args.check:
        if not args.cache:
            parser.error("specify a build --cache directory or use --check")
        args.cache.mkdir(exist_ok=True, parents=True)
    if hashlib.sha256((DEST / "trees.webp").read_bytes()).hexdigest() != ATLAS_SHA:
        raise ValueError("Unexpected tree atlas")
    if args.course in (None, "zurich") and hashlib.sha256(CITY.read_bytes()).hexdigest() != CITY_SHA:
        raise ValueError("Unexpected city extract")
    for key in [args.course] if args.course else RADIUS:
        path = DEST / key / "trees.bin"
        data = path.read_bytes() if args.check else build(key, args.cache)
        validate(key, data)
        if not args.check:
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)


if __name__ == "__main__":
    main()
