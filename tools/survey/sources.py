"""Survey grids for the landscape builder, read from the owners' servers and kept in a cache folder.

Every reader takes metres on the course's national grid and gives back a plain array with north at the top.
Heights are metres above sea level, photos display RGB.
"""

import hashlib
import json
import math
import os
import threading
import time
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np
import requests

os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("GDAL_HTTP_USERAGENT", "viro-course-builder/1.0")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "4")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "2")
os.environ.setdefault("GDAL_HTTP_TIMEOUT", "60")
os.environ.setdefault("CPL_VSIL_CURL_CHUNK_SIZE", "262144")
os.environ.setdefault("GDAL_CACHEMAX", "256")

AGENT = {"User-Agent": "viro-course-builder/1.0"}
STAC = "https://data.geo.admin.ch/api/stac/v1/collections/"
REGIO = "https://data.geo.admin.ch/ch.swisstopo.swissaltiregio/swissaltiregio/swissaltiregio_2056_5728.tif"
CANOPY = (
    "https://data.geo.admin.ch/ch.bafu.landesforstinventar-vegetationshoehenmodell_lidar/"
    "landesforstinventar-vegetationshoehenmodell_lidar_{0}/"
    "landesforstinventar-vegetationshoehenmodell_lidar_{0}_2056.tif"
)
MIX = (
    "https://data.geo.admin.ch/ch.bafu.landesforstinventar-waldmischungsgrad/"
    "landesforstinventar-waldmischungsgrad/landesforstinventar-waldmischungsgrad_2056.tif"
)
WMTS = "https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.swissimage/default/current/3857/{z}/{x}/{y}.jpeg"
WMTS_THEN = "https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.swissimage-product/default/{year}/3857/{z}/{x}/{y}.jpeg"
# France beside Lake Geneva: BD ORTHO of the IGN, Licence Ouverte 2.0.
WMTS_FRANCE = (
    "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=ORTHOIMAGERY.ORTHOPHOTOS&STYLE=normal"
    "&FORMAT=image/jpeg&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}"
)
BORDER = (
    "https://api3.geo.admin.ch/rest/services/ech/MapServer/ch.swisstopo.swissboundaries3d-land-flaeche.fill/CH"
    "?geometryFormat=geojson&sr=3857"
)
local = threading.local()


def session():
    if not hasattr(local, "session"):
        local.session = requests.Session()
        local.session.headers.update(AGENT)
    return local.session


def fetch(url, tries=5, **kw):
    for turn in range(tries):
        try:
            reply = session().get(url, timeout=90, **kw)
            if reply.status_code in (429, 500, 502, 503, 504):
                raise requests.ConnectionError(str(reply.status_code))
            return reply
        except (requests.ConnectionError, requests.Timeout):
            if turn == tries - 1:
                raise
            time.sleep(1.5 * 2**turn)


def write_photo(path, data):
    from PIL import Image

    Image.fromarray(data).save(path, "WEBP", quality=93, method=2)


def read_photo(path):
    from PIL import Image

    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"))


def write_grid(path, data):
    """Heights to the centimetre, as differences. A gap is stored as a height that does not exist."""
    whole = np.where(np.isfinite(data), np.rint(np.nan_to_num(data) * 100), -(1 << 30)).astype(np.int32)
    steps = np.diff(whole, axis=1, prepend=0).astype("<i4")
    planes = steps.view(np.uint8).reshape(*steps.shape, 4)
    head = np.array(data.shape, "<u4").tobytes()
    path.write_bytes(head + zlib.compress(np.moveaxis(planes, -1, 0).tobytes(), 2))


def read_grid(path):
    raw = path.read_bytes()
    rows, cols = np.frombuffer(raw[:8], "<u4")
    planes = np.frombuffer(zlib.decompress(raw[8:]), np.uint8).reshape(4, rows, cols)
    steps = np.ascontiguousarray(np.moveaxis(planes, 0, -1)).view("<i4")[..., 0]
    whole = np.cumsum(steps, axis=1, dtype=np.int32)
    return np.where(whole <= -(1 << 29), np.nan, whole / 100).astype(np.float32)


class Sheets:
    """The newest edition of every square kilometre of one swisstopo product, or the newest one of a year or before."""

    def __init__(self, cache, product, suffix, year=9999):
        self.cache, self.product, self.suffix, self.year = cache, product, suffix, year
        self.index = cache / f"sheets-{product}-{hashlib.sha1(suffix.encode()).hexdigest()[:6]}{f'-{year}' if year < 9999 else ''}.json"
        self.known = json.loads(self.index.read_text()) if self.index.exists() else {}

    def find(self, squares, to_degrees):
        """squares: (east km, north km). Remembers the ones that do not exist."""
        want = {f"{e}-{n}" for e, n in squares} - self.known.keys()
        while want:
            e, n = map(int, next(iter(want)).split("-"))
            e, n = e - e % 8, n - n % 8
            lon, lat = to_degrees([e * 1000, e * 1000, e * 1000 + 8000, e * 1000 + 8000], [n * 1000, n * 1000 + 8000] * 2)
            url = f"{STAC}ch.swisstopo.{self.product}/items?limit=100&bbox={min(lon):.5f},{min(lat):.5f},{max(lon):.5f},{max(lat):.5f}"
            found = {}
            while url:
                page = fetch(url).json()
                for item in page["features"]:
                    code, year = item["id"].split("_")[-1], item["id"].split("_")[1]
                    if year.isdigit() and int(year) > self.year:
                        continue
                    for name, asset in item["assets"].items():
                        if name.endswith(self.suffix) and asset["href"] > found.get(code, ""):
                            found[code] = asset["href"]
                url = next((k["href"] for k in page["links"] if k["rel"] == "next"), None)
            for i in range(8):
                for j in range(8):
                    code = f"{e + i}-{n + j}"
                    self.known[code] = found.get(code)
                    want.discard(code)
        self.index.write_text(json.dumps(self.known, sort_keys=True))
        return {(e, n): self.known.get(f"{e}-{n}") for e, n in squares}


def window(url, bounds, shape, bands=1, average=True, fill=np.nan):
    """Read bounds (left, bottom, right, top) of a cloud-optimised GeoTIFF at the wanted size."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import from_bounds

    for turn in range(5):
        try:
            with rasterio.open(url) as f:
                part = from_bounds(*bounds, transform=f.transform)
                data = f.read(
                    bands,
                    window=part,
                    out_shape=(shape if isinstance(bands, int) else (len(bands), *shape)),
                    boundless=True,
                    fill_value=f.nodata if f.nodata is not None else 0,
                    resampling=Resampling.average if average else Resampling.bilinear,
                )
                if fill is not None and f.nodata is not None:
                    data = np.where(np.isclose(data, f.nodata, rtol=1e-5) | (np.abs(data) > 1e6), fill, data)
                return data
        except rasterio.errors.RasterioIOError:
            if turn == 4:
                raise
            time.sleep(2 * 2**turn)


class Swiss:
    """swisstopo and BAFU data in LV95 / LN02."""

    epsg = 2056
    summer = None  # the year whose photos give the land its colours, where the newest were taken before the leaves came

    def __init__(self, cache):
        from pyproj import Transformer

        self.cache = Path(cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.project = Transformer.from_crs(4326, 2056, always_xy=True)
        self.web = Transformer.from_crs(2056, 3857, always_xy=True)
        self.height_sheets = Sheets(self.cache, "swissalti3d", "_0.5_2056_5728.tif")
        self.photo_sheets, self.summer_sheets = Sheets(self.cache, "swissimage-dop10", "_0.1_2056.tif"), None
        self.surface_sheets = Sheets(self.cache, "swisssurface3d-raster", "_0.5_2056_5728.tif")
        self.cloud_sheets = Sheets(self.cache, "swisssurface3d", "_2056_5728.las.zip")
        self.lock = threading.Lock()

    def degrees(self, x, y):
        return self.project.transform(x, y, direction="INVERSE")

    def kept(self, name, make):
        """An array that is made once and then read from the cache. Photos and heights are packed: they are many."""
        path = self.cache / name
        photo, grid = path.with_suffix(".webp"), path.with_suffix(".z")
        if photo.exists():
            return read_photo(photo)
        if grid.exists():
            return read_grid(grid)
        data = np.load(path) if path.exists() else make()
        big = data.size > 700000
        temp = path.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
        if big and data.dtype == np.uint8 and data.ndim == 3:
            write_photo(temp, data)
            temp.replace(photo)
        elif big and data.dtype == np.float32 and data.ndim == 2:
            write_grid(temp, data)
            temp.replace(grid)
        elif not path.exists():
            with open(temp, "wb") as f:
                np.save(f, data)
            temp.replace(path)
            return data
        else:
            return data
        path.unlink(missing_ok=True)
        return data

    fields = None  # walls and plants found in photos, where nobody has scanned them (canary_fields.py)

    def begin(self, key, line):
        """Nothing to prepare: tlm.py and osm.py read the maps."""

    def homes(self, line):
        """Every building near a line."""
        import houses

        return houses.load(self, line)

    # -- heights

    def height_square(self, e, n):
        """One km² of bare ground at 0.5 m, from swissALTI3D. Outside its coverage from the regional model."""

        def make():
            with self.lock:
                url = self.height_sheets.find([(e, n)], self.degrees)[(e, n)]
            bounds = (e * 1000, n * 1000, e * 1000 + 1000, n * 1000 + 1000)
            z = window(url, bounds, (2000, 2000)) if url else np.full((2000, 2000), np.nan)
            if np.isnan(z).any():
                far = window(REGIO, bounds, (100, 100))
                from scipy.ndimage import zoom

                z = np.where(np.isnan(z), zoom(far, 20, order=1, grid_mode=True, mode="nearest"), z)
            return z.astype(np.float32)

        return self.kept(f"h05-{e}-{n}.npy", make)

    def heights(self, left, bottom, right, top):
        """Bare ground at 0.5 m, cell centres, for whole or half metres."""
        out = np.empty((round((top - bottom) * 2), round((right - left) * 2)), np.float32)
        for e in range(math.floor(left / 1000), math.ceil(right / 1000)):
            for n in range(math.floor(bottom / 1000), math.ceil(top / 1000)):
                a, b = max(left, e * 1000), min(right, e * 1000 + 1000)
                c, d = max(bottom, n * 1000), min(top, n * 1000 + 1000)
                z = self.height_square(e, n)
                rows = slice(round((n * 1000 + 1000 - d) * 2), round((n * 1000 + 1000 - c) * 2))
                cols = slice(round((a - e * 1000) * 2), round((b - e * 1000) * 2))
                out[
                    round((top - d) * 2) : round((top - c) * 2), round((a - left) * 2) : round((b - left) * 2)
                ] = z[rows, cols]
        return out

    def surface(self, left, bottom, right, top):
        """The top of whatever stands there: trees, houses, walls. Same grid as `heights`, NaN without coverage."""
        out = np.full((round((top - bottom) * 2), round((right - left) * 2)), np.nan, np.float32)
        for e in range(math.floor(left / 1000), math.ceil(right / 1000)):
            for n in range(math.floor(bottom / 1000), math.ceil(top / 1000)):
                a, b = max(left, e * 1000), min(right, e * 1000 + 1000)
                c, d = max(bottom, n * 1000), min(top, n * 1000 + 1000)

                def make(e=e, n=n):
                    with self.lock:
                        url = self.surface_sheets.find([(e, n)], self.degrees)[(e, n)]
                    if not url:
                        return np.full((2000, 2000), np.nan, np.float32)
                    return window(url, (e * 1000, n * 1000, e * 1000 + 1000, n * 1000 + 1000), (2000, 2000)).astype(np.float32)

                z = self.kept(f"s05-{e}-{n}.npy", make)
                rows = slice(round((n * 1000 + 1000 - d) * 2), round((n * 1000 + 1000 - c) * 2))
                cols = slice(round((a - e * 1000) * 2), round((b - e * 1000) * 2))
                out[
                    round((top - d) * 2) : round((top - c) * 2), round((a - left) * 2) : round((b - left) * 2)
                ] = z[rows, cols]
        return out

    def far_heights(self, bounds, shape):
        """The regional model: Switzerland and up to 100 km around it, 10 m cells."""
        name = "regio-" + "-".join(str(round(v)) for v in (*bounds, *shape)) + ".npy"
        return self.kept(name, lambda: window(REGIO, bounds, shape).astype(np.float32))

    def canopy(self, bounds, shape, years=("2025", "2024", "2023", "2021", "2019")):
        """Height of trees and bushes above the ground, from laser scans. The newest survey with coverage."""
        name = "canopy-" + "-".join(str(round(v)) for v in (*bounds, *shape)) + ".npy"

        def make():
            out = np.full(shape, np.nan, np.float32)
            for year in years:
                try:
                    z = window(CANOPY.format(year), bounds, shape)
                except Exception as problem:  # an edition that does not exist
                    print("no canopy", year, problem)
                    continue
                z = np.where((z < -1) | (z > 80), np.nan, z)
                out = np.where(np.isnan(out), z, out)
                if not np.isnan(out).any():
                    break
            return out

        return self.kept(name, make)

    def broadleaf(self, bounds, shape):
        """Share of broadleaved trees in per cent, -1 without forest."""
        name = "mix-" + "-".join(str(round(v)) for v in (*bounds, *shape)) + ".npy"
        return self.kept(name, lambda: window(MIX, bounds, shape, average=False, fill=-1).astype(np.int16))

    # -- photos

    def photo(self, e, n, size, bounds=None, land=True):
        """SWISSIMAGE for one km², size × size pixels, or a part of it. None without coverage. land: for the colours of
        the land. What is measured comes from the newest photo."""
        year = self.summer if land else None
        with self.lock:
            if year and self.summer_sheets is None:
                self.summer_sheets = Sheets(self.cache, "swissimage-dop10", "_0.1_2056.tif", year)
            url = (self.summer_sheets if year else self.photo_sheets).find([(e, n)], self.degrees)[(e, n)]
        if not url:
            return None
        bounds = bounds or (e * 1000, n * 1000, e * 1000 + 1000, n * 1000 + 1000)
        shape = size if isinstance(size, tuple) else (size, size)
        name = f"photo{year or ''}-" + "-".join(str(round(v)) for v in (*bounds, *shape)) + ".npy"
        return self.kept(
            name, lambda: np.moveaxis(window(url, bounds, shape, bands=[1, 2, 3], fill=None), 0, -1).astype(np.uint8)
        )

    def web_tile(self, z, x, y, source=WMTS, folder="web"):
        from PIL import Image

        path = self.cache / folder / f"{z}-{x}-{y}.jpg"
        if not path.exists():
            path.parent.mkdir(exist_ok=True)
            reply = fetch(source.format(z=z, x=x, y=y))
            path.write_bytes(reply.content if reply.status_code == 200 else b"")
        if not path.stat().st_size:
            return np.zeros((256, 256, 3), np.uint8)
        with Image.open(path) as im:
            return np.asarray(im.convert("RGB"))

    def border(self):
        """The country's outline in web map metres, as rings."""
        path = self.cache / "border.json"
        if not path.exists():
            path.write_text(fetch(BORDER).text)
        shape = json.loads(path.read_text())["feature"]["geometry"]
        parts = shape["coordinates"] if shape["type"] == "MultiPolygon" else [shape["coordinates"]]
        return [np.array(ring)[:, :2] for part in parts for ring in part]

    def abroad(self, big, zoom, x0, y0):
        """Take the photos of the French survey where the Swiss map only has satellite pictures, often with clouds."""
        import cv2
        from concurrent.futures import ThreadPoolExecutor

        half = math.pi * 6378137
        scale = 256 * 2**zoom / (2 * half)
        home = np.zeros(big.shape[:2], np.uint8)
        rings = [np.rint((np.column_stack([r[:, 0] + half, half - r[:, 1]]) * scale - (x0 * 256, y0 * 256)) * 16).astype(np.int64) for r in self.border()]
        rings = [r.clip(-(2**24), 2**24).astype(np.int32) for r in rings]
        cv2.fillPoly(home, rings, 1, cv2.LINE_8, 4)
        jobs = [(j, i) for j in range(big.shape[0] // 256) for i in range(big.shape[1] // 256) if not home[j * 256 :, i * 256 :][:256, :256].all()]
        # Italy and Austria come back white.
        with ThreadPoolExecutor(12) as pool:
            tiles = pool.map(lambda t: self.web_tile(zoom, x0 + t[1], y0 + t[0], WMTS_FRANCE, "web-france"), jobs)
            for (j, i), tile in zip(jobs, tiles):
                there = big[j * 256 :, i * 256 :][:256, :256]
                blank = cv2.dilate((tile.min(-1) > 250).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
                use = (home[j * 256 :, i * 256 :][:256, :256] == 0) & ~blank & (tile.max(-1) > 0)
                there[use] = tile[use]
        return big

    def wide_photo(self, bounds, shape, zoom):
        """The country-wide photo map in web map tiles, on the national grid. Black where there is none."""
        from scipy.ndimage import map_coordinates

        left, bottom, right, top = bounds
        rows, cols = shape
        # Project a coarse net and interpolate in between, which is exact to a few centimetres.
        gx = np.linspace(left, right, 33)
        gy = np.linspace(top, bottom, 33)
        mx, my = self.web.transform(*np.meshgrid(gx, gy))
        half = math.pi * 6378137
        scale = 256 * 2**zoom / (2 * half)
        u, v = (mx + half) * scale, (half - my) * scale
        x0, x1 = int(u.min() // 256), int(u.max() // 256)
        y0, y1 = int(v.min() // 256), int(v.max() // 256)
        big = np.zeros(((y1 - y0 + 1) * 256, (x1 - x0 + 1) * 256, 3), np.uint8)
        from concurrent.futures import ThreadPoolExecutor

        jobs = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
        # The country as it was photographed by the end of that year.
        source = (WMTS_THEN.replace("{year}", str(self.summer)), f"web-{self.summer}") if self.summer else (WMTS, "web")
        with ThreadPoolExecutor(12) as pool:
            for (x, y), tile in zip(jobs, pool.map(lambda t: self.web_tile(zoom, *t, *source), jobs)):
                big[(y - y0) * 256 :][:256, (x - x0) * 256 :][:, :256] = tile
        if left < 2600000:
            big = self.abroad(big, zoom, x0, y0)
        r = (np.arange(rows) + 0.5) / rows * 32
        c = (np.arange(cols) + 0.5) / cols * 32
        net = np.meshgrid(r, c, indexing="ij")
        uu = map_coordinates(u, net, order=1) - x0 * 256 - 0.5
        vv = map_coordinates(v, net, order=1) - y0 * 256 - 0.5
        return np.stack(
            [map_coordinates(big[..., k], [vv, uu], order=1, mode="nearest") for k in range(3)], -1
        ).astype(np.uint8)


@lru_cache(maxsize=2)
def swiss(cache):
    return Swiss(cache)
