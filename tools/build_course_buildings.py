"""Extract the surveyed LoD2 surfaces along Sihl Ride's frozen road lines.

See studio/field/BUILDINGS.md for the inputs, licence and binary layout.
--check works offline with the standard library.
"""

import argparse
import hashlib
import json
import tempfile
import urllib.request
from collections import defaultdict
from pathlib import Path
from struct import pack
from xml.etree import ElementTree
from zipfile import ZipFile

from build_swiss_routes import ROADS, decode_line

DEST = Path(__file__).resolve().parents[1] / "studio" / "field"
COURSES = {
    "alpine": (500, ["1231-32", "1231-33", "1231-34", "1231-41", "1231-43"]),
    "buchenegg": (500, ["1111-12", "1111-14", "1111-21", "1111-23"]),
    "zurich": (150, ["1091-41", "1091-43", "1091-44", "1111-22"]),
}
# Offline release checks also catch changed imagery or road inputs on rebuild.
ASSETS = {
    "alpine": "d6abe26f7f6848cbfd1b87ec8d9fd6046891aa81cc4491589f62e4bae05415bb",
    "buchenegg": "88a2a0dd2b725d7ef49d03f2e4bef3fa787e773bf5acd588ca0b9c9825230c58",
    "zurich": "826aadea440c24a8ee8b5fc211f931e7aac320b47efd08a7641f14511f062dca",
}
# swissBUILDINGS3D 3.0 beta, 2025 tiled CityGML, SHA-256 from STAC file:checksum.
TILES = {
    "1091-41": "12bed8111be75f6008fbd3ea8aad7494c406acb1837710aee26f616fe5f63239",
    "1091-43": "2c348b5f08526548628a0ee5ffdc5e7e3413aa8bc9f4bde38351d83bfa72a03f",
    "1091-44": "b14db655231c2218751f25cee7518cdb7190fcaf208e97ff407d5fe8e55a74a4",
    "1111-12": "010ddb36aeee620721b0df4c1df926fb1dd67e2368db40f8c375d873ef84a767",
    "1111-14": "53540d2b5843eb26af2f5b12723e9322c5a9da4017bc0a83cfa52e48a568965c",
    "1111-21": "59c2eff4f4a294bb861de587321331604cfcdf18a000304df06e02a2cf33d269",
    "1111-22": "14e6e4e70f7464d9bb081d61e2099e7af04dd2a4bf702637d1987e96fede13c7",
    "1111-23": "7b3f25d49b494a121657cc64f9361590547d55e5cc4390681d9a56c08ecb21fe",
    "1231-32": "07a58ab673c3dcd2c260a0ba8ecd8c071a980151e02872d7ed6c99b79f7a0544",
    "1231-33": "0374d03136faf553cf5818a30a20dfce603a57eed35d704deddc3a9c7281f309",
    "1231-34": "b0d1184c3cd3db0206d92a151319a4e37bd2f4091335540e407997a9a4889d67",
    "1231-41": "9e9267e1143a7174b9bb356517d291753b41501233dc32742c7d083d30a20fc3",
    "1231-43": "b473221861f0b172d783c84c7527636ca4a9b54a4c9c9464c893058530c5b105",
}
GML = "{http://www.opengis.net/gml}"
BLDG = "{http://www.opengis.net/citygml/building/2.0}"
GEN = "{http://www.opengis.net/citygml/generics/2.0}"
# At 2674.75–2692.5 m the Zürich ride's right-hand camera line crosses this
# model. Recheck if the road or camera offset changes. Never relocate a survey.
ROAD_CONFLICT = "ID_0FEBF3BE-D823-4634-976F-18DF4D901556"
# The elevated span over the return near Tiefenbrunnen has a roof and a
# measured underside. Preserve its open clearance and use a metal finish.
OVERHEAD = "ID_934F628F-A852-4DA9-B04E-7040F90D5584"


def archive(tile, cache):
    item = f"swissbuildings3d_3_0_2025_{tile}"
    path = cache / f"{item}_2056_5728.citygml.zip"
    if not path.exists():
        url = f"https://data.geo.admin.ch/ch.swisstopo.swissbuildings3d_3_0/{item}/{path.name}"
        req = urllib.request.Request(url, headers={"User-Agent": "golden-hour-ride/1.0"})
        with (
            urllib.request.urlopen(req, timeout=120) as response,
            tempfile.NamedTemporaryFile(dir=cache, delete=False) as out,
        ):
            temp = Path(out.name)
            try:
                while chunk := response.read(1 << 20):
                    out.write(chunk)
                out.close()
                if digest(temp) != TILES[tile]:
                    raise ValueError(f"Unexpected checksum for {path.name}")
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
    elif digest(path) != TILES[tile]:
        raise ValueError(f"Unexpected checksum for {path.name}")
    return ZipFile(path)


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            sha.update(chunk)
    return sha.hexdigest()


def surfaces(building, name):
    import numpy as np

    rows = [ring.text for part in building.iter(BLDG + name) for ring in part.iter(GML + "posList")]
    if not rows:
        return np.empty((0, 4, 3))
    triangles = np.fromstring(" ".join(rows), sep=" ").reshape(len(rows), 4, 3)
    if not np.isfinite(triangles).all() or not np.array_equal(triangles[:, 0], triangles[:, -1]):
        raise ValueError("Expected closed triangular LV95 rings")
    return triangles


def facades(walls):
    """Keep the measured triangles. Give connected, coplanar faces a shared window grid."""
    import numpy as np

    if not len(walls):
        return []
    normals = np.cross(walls[:, 1] - walls[:, 0], walls[:, 2] - walls[:, 0])
    normals /= np.maximum(1e-12, np.linalg.norm(normals, axis=1))[:, None]
    edges = {}
    groups = list(range(len(walls)))

    def root(i):
        while groups[i] != i:
            i = groups[i]
        return i

    for i, tri in enumerate(walls):
        for a, b in zip(tri[[2, 0, 1]], tri):
            edge = tuple(sorted((tuple(a), tuple(b))))
            j = edges.setdefault(edge, i)
            if j != i and abs(normals[i] @ normals[j]) > 0.999:
                groups[root(i)] = root(j)
    planes = defaultdict(list)
    for i, face in enumerate(walls):
        planes[root(i)].append(face)
    return list(planes.values())


def roof_colour(roof, image):
    """Estimate one roof tint from SWISSIMAGE, sampling in proportion to projected area."""
    import numpy as np

    a, b, c = roof[:, 0], roof[:, 1], roof[:, 2]
    total = np.cumsum(np.abs(np.cross(b - a, c - a)[:, 2]))
    # A low-discrepancy sample inside the triangles avoids courtyard centres.
    sample = np.arange(63) + 0.5
    i = np.searchsorted(total, total[-1] * sample / len(sample))
    u = np.sqrt((sample * 0.754877666) % 1)[:, None]
    v = ((sample * 0.569840291) % 1)[:, None]
    points = a[i] * (1 - u) + (b[i] * (1 - v) + c[i] * v) * u
    rgb = image(points[:, 0], points[:, 1], levels=(15, 17, 18))
    if not rgb.any():
        raise ValueError("Missing roof imagery")
    return np.median(rgb, axis=0).astype(np.uint8).tobytes()


def encode(identity, kind, ground, roof, floor, wall, image):
    import numpy as np

    # One centimetre steps around a metre anchor, including for shared edges.
    xyz = np.concatenate((roof, floor, wall))[:, :3, :]
    centre = (xyz.min(axis=(0, 1)) + xyz.max(axis=(0, 1))) / 2
    east, north = (round(float(c)) for c in centre[:2])
    level = round(10 * float(ground))
    anchor = np.array([100 * east, 100 * north, 10 * level])

    def quantize(faces):
        cm = np.rint(faces[:, :3, :] * 100) - anchor
        if np.any(np.abs(cm) > 32767):
            raise ValueError(f"{identity} exceeds local coordinate range")
        # Sub-centimetre slivers may collapse. Never transmit zero-length normals.
        area = np.cross(cm[:, 1] - cm[:, 0], cm[:, 2] - cm[:, 0])
        return cm[np.any(area != 0, axis=1)]

    colour = roof_colour(roof, image)
    # Group *before* rounding. A few centimetres on a short joining edge
    # otherwise split the two halves of a measured gable into separate grids.
    planes = [quantize(np.asarray(group)) for group in facades(wall[:, :3])]
    planes = [p for p in planes if len(p)]
    roof, floor = quantize(roof), quantize(floor)
    ordered = np.concatenate([roof, floor, *planes])
    vertices, indices = np.unique(ordered.reshape(-1, 3), axis=0, return_inverse=True)
    category = {
        "Gebaeude Einzelhaus": 0,
        "Sakrales Gebaeude": 1,
        "Kapelle": 1,
        "Hochhaus": 4,
    }.get(kind, 3)
    if identity == OVERHEAD:
        category = 2
    tint = hashlib.sha256(identity.encode()).digest()[0]
    sizes = np.asarray([len(p) for p in planes], dtype="<u2")
    header = pack(
        "<IIHBB5H",
        east,
        north,
        level,
        category,
        tint,
        len(vertices),
        len(roof),
        len(floor),
        int(sizes.sum()),
        len(planes),
    )
    return (
        header
        + colour
        + vertices.astype("<i2").tobytes()
        + sizes.tobytes()
        + indices.astype("u1" if len(vertices) <= 256 else "<u2").tobytes()
    )


def records(stream, line, radius, image):
    import numpy as np
    import shapely

    for _, obj in ElementTree.iterparse(stream):
        if obj.tag != BLDG + "Building":
            continue
        identity = obj.attrib[GML + "id"]
        kind = obj.findtext(f'.//*[@name="OBJEKTART"]/{GEN}value')
        ground = obj.findtext(f'.//*[@name="GELAENDEPUNKT"]/{GEN}value')
        # lod2Solid duplicates the shell and loses overhangs. Use the labelled
        # elements once. Keep elevated soffits, but omit detached roof-only
        # objects where the survey provides no supporting geometry.
        roof = surfaces(obj, "RoofSurface")
        wall = surfaces(obj, "WallSurface")
        floor = surfaces(obj, "GroundSurface")
        obj.clear()
        if not len(wall) or kind == "Unterirdisches Gebaeude" or identity == ROAD_CONFLICT:
            continue
        rings = np.concatenate((roof, wall))[:, :, :2]
        if not shapely.dwithin(line, shapely.multilinestrings(rings), radius):
            continue
        if not len(roof) or not ground or not len(floor):
            raise ValueError(f"Incomplete labelled shell on {identity}")
        yield identity, encode(identity, kind, ground, roof, floor, wall, image)


def build(course, cache):
    from field_sources import LOCK, Aerial, images
    from pyproj import Transformer
    from shapely import LineString

    transform = Transformer.from_crs(4326, 2056, always_xy=True).transform
    line = LineString([transform(*point) for point in decode_line(ROADS[course])])
    radius, tiles = COURSES[course]
    images(cache, json.loads(LOCK.read_text()))
    image = Aerial(course, cache)
    objects = {}
    for tile in tiles:
        with archive(tile, cache) as z, z.open(f"swissBUILDINGS3D_3-0_{tile}.gml") as stream:
            for identity, record in records(stream, line, radius, image):
                if objects.setdefault(identity, record) != record:
                    raise ValueError(f"Conflicting data on tile border for {identity}")
        print(f"{course} through {tile}: {len(objects)} mapped objects", flush=True)
    return pack("<4sI", b"SBL1", len(objects)) + b"".join(objects[k] for k in sorted(objects))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify the shipped assets offline")
    parser.add_argument("--cache", type=Path, help="retain the versioned source archives here")
    parser.add_argument("--course", choices=COURSES, help="only process this course")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        for course in [args.course] if args.course else COURSES:
            dest = DEST / course / "buildings.bin"
            if args.check:
                data = dest.read_bytes()
            else:
                cache = args.cache or Path(temp)
                cache.mkdir(parents=True, exist_ok=True)
                data = build(course, cache)
            checksum = hashlib.sha256(data).hexdigest()
            if checksum != ASSETS[course]:
                raise ValueError(f"{course}: unexpected building data, SHA-256 {checksum}")
            if not args.check:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
            count = int.from_bytes(data[4:8], "little")
            print(f"{course}: {count:,} objects, {len(data):,} bytes, SHA-256 verified")


if __name__ == "__main__":
    main()
