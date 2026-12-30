"""Cut the national landscape model (swissTLM3D) down to what lies near the courses.

The model is one zip of 3.6 GB. This reads the layers it needs straight from the server, one after the other, and
keeps the objects near a course. Nothing else touches the disk.
"""

import gzip
import io
import json
import struct
import zipfile

import numpy as np
import requests

EDITION = "swisstlm3d_2026-02"
URL = f"https://data.geo.admin.ch/ch.swisstopo.swisstlm3d/{EDITION}/{EDITION}_2056_5728.shp.zip"
AGENT = {"User-Agent": "viro-course-builder/1.0"}
# Layer, and how far from the course it matters, in metres.
LAYERS = {
    "STRASSE": 2600,
    "MAUER": 1500,
    "VERBAUUNG": 1500,
    "STAUBAUTE": 2600,
    "VERKEHRSBAUTE_LIN": 2600,
    "VERKEHRSBAUTE_PLY": 2600,
    "VERSORGUNGSBAUTE_PKT": 6000,
    "LEITUNG": 6000,
    "SPORTBAUTE_PLY": 1500,
    "NUTZUNGSAREAL": 2600,
    "VERKEHRSAREAL": 2600,
    "BODENBEDECKUNG_OST": 2600,
    "BODENBEDECKUNG_WEST": 2600,
    "EINZELBAUM_OST": 2600,
    "EINZELBAUM_WEST": 2600,
    "EINZELOBJEKT": 2600,
    "FLIESSGEWAESSER": 2600,
    "STEHENDES_GEWAESSER": 45000,
    "EISENBAHN": 2600,
    "UEBRIGE_BAHN": 2600,
    "HALTESTELLE": 1500,
    "NAME_PKT": 2600,
}
KEEP = {
    "OBJEKTART", "KUNSTBAUTE", "STUFE", "BELAGSART", "KREISEL", "RICHTUNGSG", "VERKEHRSBD", "STRNAME", "NAME",
    "VERLAUF", "ANZAHL_SPU", "VERKEHRSMI", "ZAHNRADBAH", "STANDSEILB", "AUF_STRASS", "BEFAHRBARK",
}


class Remote(io.RawIOBase):
    """A file on a server, read in blocks."""

    def __init__(self, url, block=4 << 20):
        self.session = requests.Session()
        self.session.headers.update(AGENT)
        self.url, self.block, self.at, self.held = url, block, 0, {}
        self.size = int(self.session.head(url, timeout=60).headers["Content-Length"])

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.at

    def seek(self, offset, whence=0):
        self.at = offset + (0, self.at, self.size)[whence]
        return self.at

    def readinto(self, out):
        n = min(len(out), self.size - self.at)
        if n <= 0:
            return 0
        k = self.at // self.block
        if k not in self.held:
            first = k * self.block
            last = min(self.size, first + self.block) - 1
            for turn in range(4):
                try:
                    reply = self.session.get(self.url, headers={"Range": f"bytes={first}-{last}"}, timeout=90)
                    if reply.status_code == 206 and len(reply.content) == last - first + 1:
                        break
                except requests.RequestException:
                    if turn == 3:
                        raise
            else:
                raise OSError(f"Range request refused: {reply.status_code}")
            while len(self.held) > 3:
                self.held.pop(next(iter(self.held)))
            self.held[k] = reply.content
        part = self.held[k][self.at - k * self.block :][:n]
        out[: len(part)] = part
        self.at += len(part)
        return len(part)


def exactly(stream, n):
    parts = []
    while n:
        block = stream.read(min(n, 1 << 22))
        if not block:
            raise EOFError
        parts.append(block)
        n -= len(block)
    return b"".join(parts)


def shapes(stream, boxes):
    """Yield (record, box numbers, parts) for the records that touch a box."""
    exactly(stream, 100)
    boxes = np.asarray(boxes, float)
    buffer, at, record = b"", 0, 0
    while True:
        if len(buffer) - at < 1 << 21:
            more = stream.read(1 << 23)
            buffer, at = buffer[at:] + more, 0
        if len(buffer) - at < 12:
            return
        words = struct.unpack_from(">i", buffer, at + 4)[0]
        while len(buffer) - at < 8 + 2 * words:
            buffer, at = buffer[at:] + exactly(stream, 8 + 2 * words - (len(buffer) - at)), 0
        body = at + 8
        kind = struct.unpack_from("<i", buffer, body)[0]
        if kind in (11, 1, 21):
            x, y = struct.unpack_from("<2d", buffer, body + 4)
            bounds = (x, y, x, y)
        elif kind:
            bounds = struct.unpack_from("<4d", buffer, body + 4)
        if kind:
            near = (boxes[:, 0] <= bounds[2]) & (boxes[:, 2] >= bounds[0]) & (boxes[:, 1] <= bounds[3]) & (boxes[:, 3] >= bounds[1])
            if near.any():
                yield record, np.flatnonzero(near), geometry(buffer, body, kind)
        at = body + 2 * words
        record += 1


def geometry(buffer, at, kind):
    if kind == 11:
        return [np.array([struct.unpack_from("<3d", buffer, at + 4)])]
    parts, points = struct.unpack_from("<2i", buffer, at + 36)
    starts = np.frombuffer(buffer, "<i4", parts, at + 44)
    at += 44 + 4 * parts
    if kind == 31:  # multipatch: skip the part types
        at += 4 * parts
    xy = np.frombuffer(buffer, "<f8", 2 * points, at).reshape(-1, 2)
    z = np.frombuffer(buffer, "<f8", points, at + 16 * points + 16)
    xyz = np.column_stack([xy, z])
    return [xyz[a:b] for a, b in zip(starts, [*starts[1:], points])]


def points(stream, boxes):
    """The same for a layer of single points, 44 bytes each, millions of them."""
    exactly(stream, 100)
    boxes = np.asarray(boxes, float)
    layout = np.dtype([("head", ">i4", 2), ("kind", "<i4"), ("xyzm", "<f8", 4)])
    first, rest = 0, b""
    while True:
        block = rest + stream.read(layout.itemsize * 200000)
        whole = len(block) // layout.itemsize
        if not whole:
            return
        rows = np.frombuffer(block, layout, whole)
        rest = block[whole * layout.itemsize :]
        x, y = rows["xyzm"][:, 0], rows["xyzm"][:, 1]
        for k, (a, b, c, d) in enumerate(boxes):
            for i in np.flatnonzero((x > a) & (x < c) & (y > b) & (y < d)):
                yield first + int(i), k, rows["xyzm"][i, :3].copy()
        first += whole


def columns(stream):
    head = exactly(stream, 32)
    count, header, width = struct.unpack("<IHH", head[4:12])
    raw = exactly(stream, header - 32)
    fields, at = [], 1
    for i in range(0, len(raw) - 1, 32):
        if raw[i] == 13:
            break
        fields.append((raw[i : i + 11].split(b"\0")[0].decode(), at, raw[i + 16]))
        at += raw[i + 16]
    return count, width, fields


def attributes(stream, wanted):
    """The rows with these numbers, in order."""
    count, width, fields = columns(stream)
    fields = [f for f in fields if f[0] in KEEP]
    rows, at = {}, 0
    step = max(1, (1 << 22) // width)
    wanted = np.unique(wanted)
    for start in range(0, count, step):
        block = exactly(stream, min(step, count - start) * width)
        while at < len(wanted) and wanted[at] < start + step:
            row = block[(wanted[at] - start) * width :][:width]
            values = {k: row[a : a + n].decode("utf-8", "replace").strip() for k, a, n in fields}
            rows[int(wanted[at])] = {k: v for k, v in values.items() if v and v not in ("k_W", "ub")}
            at += 1
        if at == len(wanted):
            break
    return rows


def cut(folder, bounds):
    """bounds: {course: (left, bottom, right, top)} in LV95. Writes folder/tlm-<course>-<layer>.json.gz."""
    folder.mkdir(parents=True, exist_ok=True)
    names = list(bounds)
    missing = [k for k in LAYERS if not all((folder / f"tlm-{c}-{k}.json.gz").exists() for c in names)]
    if not missing:
        return
    archive = zipfile.ZipFile(io.BufferedReader(Remote(URL), 1 << 20))
    members = {i.filename.replace("\\", "/").split("/")[-1]: i for i in archive.infolist()}
    for layer in missing:
        margin = LAYERS[layer]
        boxes = [(a - margin, b - margin, c + margin, d + margin) for a, b, c, d in bounds.values()]
        found = []
        with archive.open(members[f"swissTLM3D_TLM_{layer}.shp"]) as stream:
            if layer.startswith("EINZELBAUM"):
                found = [(r, [k], [p[None]]) for r, k, p in points(stream, boxes)]
            else:
                found = list(shapes(stream, boxes))
        rows = {}
        if found and not layer.startswith("EINZELBAUM"):
            with archive.open(members[f"swissTLM3D_TLM_{layer}.dbf"]) as stream:
                rows = attributes(stream, [r for r, _, _ in found])
        for k, name in enumerate(names):
            mine = [[rows.get(r, {}), [np.round(p, 2).tolist() for p in parts]] for r, near, parts in found if k in near]
            with gzip.open(folder / f"tlm-{name}-{layer}.json.gz", "wt", compresslevel=5) as f:
                json.dump(mine, f, separators=(",", ":"))
            print(layer, name, len(mine), flush=True)


def layer(folder, course, name):
    """[(attributes, [parts as arrays of x, y, z])]. OST and WEST halves of a layer come together."""
    out = []
    for path in sorted(folder.glob(f"tlm-{course}-{name}*.json.gz")):
        if path.name[len(f"tlm-{course}-{name}") :] not in (".json.gz", "_OST.json.gz", "_WEST.json.gz"):
            continue
        with gzip.open(path, "rt") as f:
            out += [(a, [np.array(p) for p in parts]) for a, parts in json.load(f)]
    return out
