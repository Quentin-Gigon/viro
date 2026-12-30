"""Survey grids of the Canary Islands, with the same readers as sources.Swiss.

Heights are the 2 m terrain model of the Spanish mapping agency (IGN), photos the 20 cm aerial survey of 2024 of the
Canarian government, in daylight and in near infrared. There is no public model of what stands on the ground. Houses,
walls and wires come from the topographic base map 1:5,000, whose lines carry heights (canary_map.py), plants from the
infrared photo (canary_land.py). `surface` puts them on the ground again, so that they throw their shadows.
"""

import math
import pickle
import re
import threading
import time
from pathlib import Path

import numpy as np

import daylight
import sources

WCS = (
    "https://servicios.idee.es/wcs-inspire/mdt?SERVICE=WCS&VERSION=2.0.1&REQUEST=GetCoverage&COVERAGEID=Elevacion4083_{0}"
    "&SUBSET=x({1},{3})&SUBSET=y({2},{4})&FORMAT=application/asc&SCALESIZE=x({5}),y({6})"
)
CORNER = 188197.5, 3060497.5  # the 2 m cells of the terrain model begin here
LAND = 608000, 3186000, 662000, 3256000  # Lanzarote with its small islands, kept in cells of 10 m
AROUND = 508000, 3086000, 712000, 3306000  # as far as one can see, in cells of 100 m
PHOTO = "https://opendata.sitcan.es/upload/251/OTARM20{1}/tif/251_OTARM20{1}_{0}.tif"
ISLANDS = {"LZ": (608000, 3190000, 662000, 3256000), "FV": (547000, 3101000, 617000, 3184000)}
FINE = 0.2  # metres per pixel in the photo
SEA = np.array([0.020, 0.075, 0.125], np.float32)  # where the survey has no photo: open water
# The photo is dark and blue, as one sees the ground through the air. The gain was fitted to paint and white roofs, the
# light of the air (haze) to lava and ash, which are black or a little brown.
GAIN, HAZE = np.array([0.898, 1, 1.096], np.float32), np.array([0.0008, 0.0030, 0.0098], np.float32)


def developed(picture, haze=HAZE):
    """The photo as one would see the ground from close by."""
    light = np.maximum(daylight.linear(picture) / GAIN - haze, 4e-4)
    value = light @ daylight.WEIGHT
    hue = np.clip(light / value[..., None], 0.2, 4) ** 0.92
    hue /= (hue @ daylight.WEIGHT)[..., None]
    out = daylight.display(hue * (0.90 * value**0.70)[..., None]) * 255
    noise = np.random.default_rng(1).random(value.shape, np.float32)[..., None] - 0.5  # against bands in the dark
    return np.clip(np.rint(out + noise), 0, 255).astype(np.uint8)


class Canary(sources.Swiss):
    """Lanzarote in REGCAN95 / UTM 28N, heights above the mean sea level at the islands."""

    epsg = 32628

    def __init__(self, cache):
        from pyproj import Transformer

        self.cache = Path(cache)
        self.project = Transformer.from_crs(4326, self.epsg, always_xy=True)
        self.lock = threading.Lock()
        self.model, self.fields = {}, None

    # -- heights

    def terrain(self, left, bottom, right, top, cell, model=2):
        """A grid of the terrain model with north at the top. The sea is 0."""
        cols, rows = round((right - left) / cell), round((top - bottom) / cell)
        url = WCS.format(model, left, bottom, right, top, cols, rows)
        for turn in range(8):
            try:
                reply = sources.session().get(url, timeout=240)
                text = reply.content
                begin = text.find(b"ncols")
                if reply.status_code == 200 and begin >= 0:
                    text = text[begin:]
                    text = text[: text.find(b"\n--wcs")] if b"\n--wcs" in text else text
                    head = re.match(rb"(?:[a-zA-Z_]+[ \t]+[-+.\deE]+\s+)+", text)
                    z = np.array(text[head.end() :].split(), np.float32)
                    if z.size == rows * cols:
                        return np.where(z > 0, z, 0).reshape(rows, cols)
                    print("terrain: short answer", z.size, rows * cols, flush=True)
                else:
                    print("terrain:", reply.status_code, text[:120], flush=True)
            except sources.requests.RequestException as problem:
                print("terrain:", type(problem).__name__, flush=True)
            time.sleep(2 * 1.6**turn)
        raise RuntimeError(f"no heights for {left} {bottom}")

    def island(self, name, box, cell, model):
        """A large grid that is read once, in pieces, and then stays on the disk."""
        if name not in self.model:
            path = self.cache / f"canary-{name}.npy"
            if not path.exists():
                left, bottom, right, top = box
                out = np.zeros((round((top - bottom) / cell), round((right - left) / cell)), np.float32)
                size = 1500
                for i in range(0, out.shape[0], size):
                    for j in range(0, out.shape[1], size):
                        part = out[i : i + size, j : j + size]
                        x, y = left + j * cell, top - i * cell
                        part[:] = self.terrain(x, y - part.shape[0] * cell, x + part.shape[1] * cell, y, cell, model)
                        print("heights", name, i, j, float(part.max()), flush=True)
                np.save(path, out)
            self.model[name] = np.load(path, mmap_mode="r")
        return self.model[name]

    # -- what the maps know

    def begin(self, key, line):
        """Read the maps along a course. line: its points, a metre apart."""
        import canary_fields
        import canary_map

        self.base = canary_map.prepare(self.cache, line)
        self.lift = canary_map.Lift(self, self.base)
        canary_map.layers(self, key, line, self.base, self.lift)
        self.line = line
        self.fetched(line, canary_map.HOMES + 100)
        self.fields = canary_fields.Fields(self, self.base, self.lift, line)

    def fetched(self, line, reach):
        """Get the terrain model along the course, a few squares at a time."""
        from concurrent.futures import ThreadPoolExecutor

        done = self.cache / "canary-terrain.done"
        if done.exists():
            return
        steps = np.arange(-reach, reach + 1, reach / 3)
        x, y = np.meshgrid(steps, steps)
        near = np.hypot(x, y) <= reach + 1
        p = (line[::100, None] + np.column_stack([x[near], y[near]])[None]).reshape(-1, 2)
        todo = np.unique(np.floor(p / 1000).astype(int), axis=0)
        with ThreadPoolExecutor(4) as pool:
            for k, _ in enumerate(pool.map(lambda s: self.bare_square(int(s[0]), int(s[1])) is None, todo), 1):
                if k % 20 == 0:
                    print("terrain", k, "of", len(todo), flush=True)
        done.touch()

    def homes(self, line=None):
        """Every building near the course, in the form of houses.load."""
        import canary_map

        path = self.cache / "canary-homes.pickle"
        if not path.exists():
            path.write_bytes(pickle.dumps(canary_map.homes(self, self.line, self.base, self.lift)))
        return pickle.loads(path.read_bytes())

    def roofs(self, e, n):
        """The roofs that reach into a square kilometre: triangles (n × 3 × 2) and how high each lies."""
        if "roofs" not in self.model:
            path = self.cache / "canary-roofs.npz"
            if not path.exists():
                flat, tall = [], []
                for house in self.homes():
                    for r in house["roofs"]:
                        flat.append(r[..., :2])
                        tall.append(r[..., 2].mean(1))
                np.savez(path, flat=np.concatenate(flat), tall=np.concatenate(tall))
            with np.load(path) as f:
                self.model["roofs"] = f["flat"], f["tall"]
        flat, tall = self.model["roofs"]
        low, high = flat.min(1), flat.max(1)
        on = (high[:, 0] > e * 1000) & (low[:, 0] < e * 1000 + 1000) & (high[:, 1] > n * 1000) & (low[:, 1] < n * 1000 + 1000)
        return flat[on], tall[on]

    def town_near(self, p):
        """Metres from places to the nearest roof."""
        from scipy.spatial import cKDTree

        if "town" not in self.model:
            self.roofs(0, 0)
            self.model["town"] = cKDTree(self.model["roofs"][0].reshape(-1, 2))
        return self.model["town"].query(p, distance_upper_bound=400)[0]

    # -- heights near the course

    def bare_square(self, e, n):
        """One km² of the terrain model, drawn out to cells of 0.5 m."""

        def make():
            from scipy.ndimage import map_coordinates

            rim = 20
            left, bottom = ((math.floor((v * 1000 - rim - c) / 2) * 2 + c) for v, c in ((e, CORNER[0]), (n, CORNER[1])))
            count = 1000 // 2 + rim + 2
            z = self.terrain(left, bottom, left + 2 * count, bottom + 2 * count, 2)
            at = (np.arange(2000) + 0.5) / 2
            rows = (bottom + 2 * count - (n * 1000 + 1000 - at)) / 2 - 0.5
            cols = (e * 1000 + at - left) / 2 - 0.5
            fine = map_coordinates(z, np.meshgrid(rows, cols, indexing="ij"), order=3, mode="nearest")
            sea = map_coordinates((z <= 0).astype(np.float32), np.meshgrid(rows, cols, indexing="ij"), order=1, mode="nearest")
            return np.where(sea > 0.5, 0, np.maximum(fine, 0)).astype(np.float32)

        if ("bare", e, n) not in self.model:
            grid = self.kept(f"t05-{e}-{n}.npy", make)
            for key in [k for k in self.model if k[0] == "bare"][:-12]:
                self.model.pop(key, None)
            self.model["bare", e, n] = grid
        return self.model["bare", e, n]

    def around(self, e, n):
        """What was found on a square and on those round it."""
        if ("found", e, n) not in self.model:
            for key in [k for k in self.model if k[0] == "found"][:-24]:
                del self.model[key]
            self.model["found", e, n] = self.fields.square(e, n)
        return self.model["found", e, n]

    def height_square(self, e, n):
        """The ground with the pits of the vines."""
        import canary_ground

        if self.fields is None:
            return self.bare_square(e, n)
        if ("height", e, n) not in self.model:
            for key in [k for k in self.model if k[0] == "height"][:-8]:
                del self.model[key]
            pits = np.concatenate([self.around(e + a, n + b)["pits"] for a in (-1, 0, 1) for b in (-1, 0, 1)])
            self.model["height", e, n] = canary_ground.dug(self.bare_square(e, n), (e * 1000, n * 1000, 1000), pits)
        return self.model["height", e, n]

    def bare(self, left, bottom, right, top):
        """The terrain model alone, as `heights`."""
        return self.joined(self.bare_square, left, bottom, right, top)

    def heights(self, left, bottom, right, top):
        return self.joined(self.height_square, left, bottom, right, top)

    def surface(self, left, bottom, right, top):
        return self.joined(self.surface_square, left, bottom, right, top)

    def surface_square(self, e, n):
        import canary_ground

        if ("surface", e, n) not in self.model:
            for key in [k for k in self.model if k[0] == "surface"][:-8]:
                del self.model[key]
            found = [self.around(e + a, n + b) for a in (-1, 0, 1) for b in (-1, 0, 1)]
            self.model["surface", e, n] = canary_ground.raised(self.height_square(e, n), (e * 1000, n * 1000, 1000), found, self.roofs(e, n))
        return self.model["surface", e, n]

    @staticmethod
    def joined(square, left, bottom, right, top):
        """A grid put together from square kilometres of 2000 cells."""
        out = np.empty((round((top - bottom) * 2), round((right - left) * 2)), np.float32)
        for e in range(math.floor(left / 1000), math.ceil(right / 1000)):
            for n in range(math.floor(bottom / 1000), math.ceil(top / 1000)):
                a, b = max(left, e * 1000), min(right, e * 1000 + 1000)
                c, d = max(bottom, n * 1000), min(top, n * 1000 + 1000)
                rows = slice(round((n * 1000 + 1000 - d) * 2), round((n * 1000 + 1000 - c) * 2))
                cols = slice(round((a - e * 1000) * 2), round((b - e * 1000) * 2))
                out[round((top - d) * 2) : round((top - c) * 2), round((a - left) * 2) : round((b - left) * 2)] = square(e, n)[rows, cols]
        return out

    def far_heights(self, bounds, shape):
        """The island in cells of 10 m, the neighbours in cells of 100 m, the sea as 0."""
        import cv2

        left, bottom, right, top = bounds
        cell = (right - left) / shape[1]
        name, box, own, model = ("10", LAND, 10, 5) if cell < 60 else ("100", AROUND, 100, 25)
        z = self.island(name, box, own, model)
        less = max(1, round(cell / own))
        # Whole cells of the grid around the wanted part, thinned out where it is much finer than wanted.
        j0, j1 = math.floor((left - box[0]) / own) - 2 * less, math.ceil((right - box[0]) / own) + 2 * less
        i0, i1 = math.floor((box[3] - top) / own) - 2 * less, math.ceil((box[3] - bottom) / own) + 2 * less
        part = np.zeros((i1 - i0, j1 - j0), np.float32)
        a, b, c, d = max(0, i0), min(z.shape[0], i1), max(0, j0), min(z.shape[1], j1)
        if a < b and c < d:
            part[a - i0 : b - i0, c - j0 : d - j0] = z[a:b, c:d]
        if less > 1:
            rows, cols = part.shape[0] // less, part.shape[1] // less
            part = part[: rows * less, : cols * less].reshape(rows, less, cols, less).mean((1, 3))
        x = ((left - box[0]) / own - j0 + (np.arange(shape[1]) + 0.5) * cell / own) / less - 0.5
        y = ((box[3] - top) / own - i0 + (np.arange(shape[0]) + 0.5) * (top - bottom) / shape[0] / own) / less - 0.5
        gx, gy = np.meshgrid(x.astype(np.float32), y.astype(np.float32))
        out = np.empty(shape, np.float32)
        for k in range(0, shape[0], 4000):  # OpenCV takes no more than 32,767 rows
            for m in range(0, shape[1], 4000):
                out[k : k + 4000, m : m + 4000] = self.remapped(part, gx[k : k + 4000, m : m + 4000], gy[k : k + 4000, m : m + 4000], cv2)
        return out

    @staticmethod
    def remapped(grid, x, y, cv2):
        i, j = max(0, int(y.min()) - 1), max(0, int(x.min()) - 1)
        cut = grid[i : int(y.max()) + 3, j : int(x.max()) + 3]
        return cv2.remap(np.ascontiguousarray(cut), x - j, y - i, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def canopy(self, bounds, shape, years=()):
        return np.zeros(shape, np.float32)

    def broadleaf(self, bounds, shape):
        return np.full(shape, -1, np.int16)

    # -- photos

    def haze(self, bounds, shape):
        """The light of the air over a part of Lanzarote. It changes with the day and the height of the flight."""
        import cv2

        box, cell = ISLANDS["LZ"], 500
        if "haze" not in self.model:
            path = self.cache / "canary-haze.npy"
            if not path.exists():
                rows, cols, n = (box[3] - box[1]) // cell, (box[2] - box[0]) // cell, 80
                total = np.zeros((rows, cols, 4), np.float32)
                for i in range(0, rows, 12):
                    k = min(12, rows - i)
                    part = (box[0], box[3] - (i + k) * cell, box[2], box[3] - i * cell)
                    light = daylight.linear(self.survey_photo(part, (k * n, cols * n))) / GAIN
                    for a in range(k):
                        for b in range(cols):
                            v = light[a * n : a * n + n, b * n : b * n + n].reshape(-1, 3)
                            r, g, blue = v.T
                            land = (v.max(1) > 0.004) & (blue < 1.9 * r + 0.006) & (g < 1.35 * r + 0.004)
                            if land.sum() < 400:
                                continue
                            value = v[land] @ daylight.WEIGHT
                            dark = v[land][value < np.quantile(value, 0.12)]
                            m = np.median(dark, 0) if len(dark) > 20 else [1]
                            if m[0] > 0.06:
                                continue  # nothing dark there: sand, towns
                            share = land.mean() * float(np.clip((0.06 - m[0]) / 0.03, 0, 1))
                            total[i + a, b] = [*(np.clip([0.0008, m[1] - 0.965 * m[0], m[2] - 0.92 * m[0]], [0, 0.0005, 0.002], [1, 0.0065, 0.021]) * share), share]
                even = cv2.GaussianBlur(total, (0, 0), 2.2) + 2e-3 * np.r_[HAZE, 1]
                np.save(path, (even[..., :3] / even[..., 3:]).astype(np.float32))
            self.model["haze"] = np.load(path)
        grid = self.model["haze"]
        left, bottom, right, top = bounds
        x = (left + (np.arange(17) + 0.5) / 17 * (right - left) - box[0]) / cell - 0.5
        y = (box[3] - top + (np.arange(17) + 0.5) / 17 * (top - bottom)) / cell - 0.5
        gx, gy = np.meshgrid(x.astype(np.float32), y.astype(np.float32))
        some = cv2.remap(grid, gx, gy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return cv2.resize(some, shape[::-1], interpolation=cv2.INTER_LINEAR)

    def developed(self, raw, square):
        """A part of the photo as one would see the ground from close by. square: left, bottom, side."""
        left, bottom, side = square
        return developed(raw, self.haze((left, bottom, left + side, bottom + side), raw.shape[:2]))

    def survey_photo(self, bounds, shape, near=""):
        """The photo of any part of the islands as it was taken. near: "CIR" for infrared, red, green. Black at sea."""
        out = np.zeros((*shape, 3), np.uint8)
        left, bottom, right, top = bounds
        cell = (right - left) / shape[1]
        for island, (a, b, c, d) in ISLANDS.items():
            if near and island != "LZ":
                continue
            # Whole pixels of the picture that lie inside the file. Only then it is read from its smaller copies.
            j0, j1 = max(0, math.ceil((a - left) / cell - 0.01)), min(shape[1], math.floor((c - left) / cell + 0.01))
            i0, i1 = max(0, math.ceil((top - d) / cell - 0.01)), min(shape[0], math.floor((top - b) / cell + 0.01))
            if j1 <= j0 or i1 <= i0:
                continue
            box = (left + j0 * cell, top - i1 * cell, left + j1 * cell, top - i0 * cell)
            part = self.read(PHOTO.format(island, near), box, (i1 - i0, j1 - j0), cell)
            out[i0:i1, j0:j1] = np.where(part.max(-1, keepdims=True) > 3, part, out[i0:i1, j0:j1])
        return out

    @staticmethod
    def read(url, box, shape, cell):
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.windows import from_bounds

        for turn in range(6):
            try:
                with rasterio.open(url) as f:
                    how = Resampling.average if cell >= FINE else Resampling.bilinear
                    return np.moveaxis(f.read([1, 2, 3], window=from_bounds(*box, transform=f.transform), out_shape=(3, *shape), resampling=how), 0, -1)
            except rasterio.errors.RasterioError:
                if turn == 5:
                    raise
                time.sleep(2 * 2**turn)

    def photo(self, e, n, size, bounds=None, land=True):
        """The developed photo of one km² or a part of it."""
        import cv2

        bounds = bounds or (e * 1000, n * 1000, e * 1000 + 1000, n * 1000 + 1000)
        shape = size if isinstance(size, tuple) else (size, size)
        own = tuple(min(k, round((b - a) / FINE)) for k, a, b in ((shape[0], bounds[1], bounds[3]), (shape[1], bounds[0], bounds[2])))
        name = "canary-" + "-".join(str(round(v)) for v in (*bounds, *own)) + ".npy"

        def make():
            raw = self.survey_photo(bounds, own)
            blank = cv2.dilate((raw.max(-1) <= 3).astype(np.uint8), np.ones((3, 3), np.uint8))
            blank = cv2.morphologyEx(blank, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8)) > 0  # single black pixels are shade
            out = developed(raw, self.haze(bounds, own))
            out[blank] = np.rint(daylight.display(SEA) * 255)
            return out

        out = self.kept(name, make)
        return out if own == shape else cv2.resize(out, shape[::-1], interpolation=cv2.INTER_CUBIC)

    def infrared(self, bounds, shape):
        """How green everything is: the difference between infrared and red, -1 to 1."""
        name = "green-" + "-".join(str(round(v)) for v in (*bounds, *shape)) + ".npy"

        def make():
            part = self.survey_photo(bounds, shape, "CIR").astype(np.float32)
            share = (part[..., 0] - part[..., 1]) / np.maximum(part[..., 0] + part[..., 1], 12)
            return np.repeat(np.uint8(np.clip(np.rint(share * 127 + 128), 0, 255))[..., None], 3, -1)

        return (self.kept(name, make)[..., 0].astype(np.float32) - 128) / 127

    def wide_photo(self, bounds, shape, zoom):
        """The photo of a large part of the islands. Far from land it only knows the sea."""
        import cv2

        raw = self.survey_photo(bounds, shape)
        blank = (raw.max(-1) <= 3).astype(np.uint8)
        blank = cv2.morphologyEx(blank, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        out = developed(raw, self.haze(bounds, shape))
        out[blank > 0] = np.rint(daylight.display(SEA) * 255)
        return out
