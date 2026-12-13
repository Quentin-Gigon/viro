"""Swiss course source grids for the offline field builder. See studio/field/SOURCES.md."""
import argparse
import hashlib
import json
import math
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

import mercantile
import numpy as np
import requests
from PIL import Image
from pmtiles.tile import deserialize_directory, deserialize_header, find_tile, zxy_to_tileid
from pyproj import Transformer
from requests.adapters import HTTPAdapter
from shapely.geometry import LineString, box
from urllib3.util.retry import Retry

from build_swiss_routes import ROADS, decode_line

ROOT = Path(__file__).resolve().parents[1]
COURSES = ("alpine", "buchenegg", "zurich")
ORIGIN = {"alpine": (2678000, 1160000), "buchenegg": (2681500, 1239000),
          "zurich": (2685000, 1244000)}
WGS = Transformer.from_crs(2056, 4326, always_xy=True)
SWISS = Transformer.from_crs(4326, 2056, always_xy=True)
WEB = Transformer.from_crs(2056, 3857, always_xy=True)
STAC = "https://data.geo.admin.ch/api/stac/v1/collections/ch.swisstopo."
LOCK = ROOT / "tools" / "field_inputs.json"
PM = "https://data.geo.admin.ch/ch.swisstopo.swissimage/swissimage/ch.swisstopo.swissimage_3857_0.5.pmtiles"


@lru_cache(maxsize=3)
def line(key):
    return LineString(np.array(SWISS.transform(*np.array(decode_line(ROADS[key])).T)).T)


def zones(key):
    # 2 m bare earth near the course, 10 m regional data for the horizon.
    corridor = line(key).buffer(550)
    e, n = ORIGIN[key]
    region = box(e - 14400, n - 14400, e + 14400, n + 14400)
    return corridor, region


def cells(region, step, offset):
    x, y, xx, yy = np.floor((np.array(region.bounds) / 1000 - offset * 2) / step).astype(int)
    for i in range(x, xx + 1):
        for j in range(y, yy + 1):
            a, b = i * step + offset[0], j * step + offset[1]
            if region.intersects(box(a * 1000, b * 1000, (a + step) * 1000, (b + step) * 1000)):
                yield f"{a}-{b}"


def session():
    s = requests.Session()
    s.headers.update({"User-Agent": "SihlRide-offline-builder/1.0"})
    s.mount("https://", HTTPAdapter(max_retries=Retry(total=3, backoff_factor=1.5,
           status_forcelist=[429, 500, 502, 503, 504], allowed_methods=["GET"])))
    return s


def catalog(s, name, region, wanted):
    a, b, c, d = region.bounds
    lon, lat = WGS.transform([a, a, c, c], [b, d, b, d])
    bbox = ",".join(f"{x:.5f}" for x in [min(lon), min(lat), max(lon), max(lat)])
    url = STAC + name + "/items?limit=100&bbox=" + bbox
    found = {}
    while url:
        r = s.get(url, timeout=45)
        r.raise_for_status()
        doc = r.json()
        for item in doc["features"]:
            key = item["id"].split("_")[-1]
            if key not in wanted:
                continue
            suffix = "_2_2056_5728.tif" if name == "swissalti3d" else "_2056_5728.xyz.zip"
            for file, entry in item["assets"].items():
                if file.endswith(suffix) and entry["href"] > found.get(key, [""])[0]:
                    found[key] = [entry["href"], entry["file:checksum"][4:].lower()]
        url = next((p["href"] for p in doc["links"] if p["rel"] == "next"), None)
    if wanted - found.keys():
        raise ValueError(f"Unavailable {name} tiles {wanted - found.keys()}")
    return found


def lock_sources(s):
    out = json.loads(LOCK.read_text()) if LOCK.is_file() else {}
    out.update({"swissalti3d": {}, "swissaltiregio": {}})
    for key in COURSES:
        corridor, region = zones(key)
        for product, area, step, offset in [("swissalti3d", corridor, 1, (0, 0)),
                                             ("swissaltiregio", region, 10, (5, 4))]:
            keys = set(cells(area, step, offset)) - out[product].keys()
            if keys:
                out[product].update(catalog(s, product, area, keys))
            print(key, product, len(keys), flush=True)
    r = s.get(STAC + "swissimage/items/swissimage", timeout=45)
    r.raise_for_status()
    pm = next(a for a in r.json()["assets"].values() if a["href"].endswith(".pmtiles"))
    out["swissimage"] = {k: pm[k] for k in ["href", "updated", "file:checksum"]}
    LOCK.write_text(json.dumps(out, sort_keys=True, indent=2) + "\n")
    return out


def download(cache, sources):
    cache.mkdir(exist_ok=True, parents=True)
    def fetch(pair):
        url, digest = pair
        if not url.startswith("https://data.geo.admin.ch/ch.swisstopo."):
            raise ValueError("Untrusted source")
        dest = cache / Path(urlsplit(url).path).name
        if not dest.exists():
            with session() as s:
                r = s.get(url, timeout=60)
                r.raise_for_status()
                data = r.content
        else:
            data = dest.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Changed {dest.name}, review the new edition before updating the lock file")
        if not dest.exists():
            dest.write_bytes(data)
        return len(data)
    with ThreadPoolExecutor(3) as pool:
        for p in ["swissalti3d", "swissaltiregio"]:
            count = sum(pool.map(fetch, sources[p].values()))
            print(p, round(count / 1e6, 1), "MB", flush=True)


def source_path(root, sources, service, code):
    return root / Path(sources[service][code][0]).name


def aerial_regions(key):
    corridor, region = zones(key)
    return [(13, region), (15, line(key).buffer(1850)),
            (17, line(key).buffer(430)), (18, line(key).buffer(75))]


def imagery_tiles(key):
    for zoom, area in aerial_regions(key):
        a, b, c, d = area.bounds
        lon, lat = WGS.transform([a, a, c, c], [b, d, b, d])
        tiles = mercantile.tiles(min(lon), min(lat), max(lon), max(lat), zoom)
        for tile in tiles:
            bounds = mercantile.bounds(tile)
            xy = SWISS.transform([bounds.west, bounds.east, bounds.west, bounds.east],
                                 [bounds.north, bounds.south, bounds.south, bounds.north])
            if area.intersects(box(min(xy[0]), min(xy[1]), max(xy[0]), max(xy[1]))):
                yield tile


def jpg(cache, tile):
    return cache / f"img-{tile.z}-{tile.x}-{tile.y}.jpg"


def images(cache, sources):
    """Read only required blocks from the downloadable SwissImage PMTiles archive."""
    tiles = {tile for k in COURSES for tile in imagery_tiles(k) if not jpg(cache, tile).is_file()}
    if not tiles:
        return
    with session() as s:
        r = s.get(STAC + "swissimage/items/swissimage", timeout=45)
        r.raise_for_status()
        pm = next(a for a in r.json()["assets"].values() if a["href"] == PM)
        if sources["swissimage"]["file:checksum"] != pm["file:checksum"]:
            raise ValueError("SWISSIMAGE archive changed. Review the new edition and refresh the lock and cache.")

        def block(start, size):
            r = s.get(PM, headers={"Range": f"bytes={start}-{start + size - 1}"}, stream=True, timeout=45)
            if r.status_code != 206 or not r.headers["Content-Range"].startswith(f"bytes {start}-"):
                r.close()
                raise ValueError("HTTP range required for SWISSIMAGE")
            data = r.content
            if len(data) != size:
                raise ValueError("Incomplete image block")
            return data

        @lru_cache(maxsize=80)
        def directory(start, size):
            return deserialize_directory(block(start, size))

        header = deserialize_header(block(0, 127))
        root = directory(header["root_offset"], header["root_length"])
        entries = []
        for tile in tiles:
            index = zxy_to_tileid(tile.z, tile.x, tile.y)
            node = find_tile(root, index)
            while node and node.run_length == 0:
                node = find_tile(directory(header["leaf_directory_offset"] + node.offset, node.length), index)
            if not node:
                raise ValueError(f"No SWISSIMAGE for {tile}")
            entries.append((header["tile_data_offset"] + node.offset, node.length, tile))
        groups = []
        for offset, size, tile in sorted(entries):
            if not groups or offset - groups[-1][1] > 36000 or offset - groups[-1][0] > 1500000:
                groups.append([offset, offset, []])
            group = groups[-1]
            group[1] = offset + size
            group[2].append((offset - group[0], size, tile))
        print("Aerial photos", len(entries), "tiles in", len(groups), "ranges,",
              round(sum(b - a for a, b, _ in groups)/1e6, 1), "MB", flush=True)
        for a, b, contents in groups:
            data = block(a, b - a)
            for off, n, tile in contents:
                part = data[off:off+n]
                if not part.startswith(b"\xff\xd8"):
                    raise ValueError(f"Invalid JPEG {tile}")
                jpg(cache, tile).write_bytes(part)


def read_xyz(src):
    npy = src.with_suffix(".npy")
    if not npy.exists():
        with ZipFile(src) as z:
            height = np.loadtxt(z.open(z.namelist()[0]), skiprows=1, usecols=2,
                                dtype=np.float32).reshape(1000, 1000)
        np.save(npy, height)
    return np.load(npy, mmap_mode="r")


class Ground:
    """Bilinear samples in LV95. Switch to regional data beyond the detailed corridor."""
    def __init__(self, key, cache):
        import rasterio
        self.cx, self.cy = ORIGIN[key]
        sources = json.loads(LOCK.read_text())
        corridor, region = zones(key)
        def mosaic(service, step, size, codes):
            ids = [list(map(int, code.split("-"))) for code in codes]
            x0, y0 = np.min(ids, axis=0) * 1000
            xx, yy = (np.max(ids, axis=0) + step) * 1000
            raster = np.full(((yy - y0) * size // (1000*step), (xx - x0) * size // (1000*step)), np.nan, np.float32)
            for e,n in ids:
                src = source_path(cache, sources, service, f"{e}-{n}")
                i, j = (yy//1000 - n - step)*size//step, (e - x0//1000)*size//step
                if step == 1:
                    with rasterio.open(src) as tif:
                        assert tuple(tif.res) == (2, 2) and tif.crs.to_epsg() == 2056
                        values = tif.read(1)
                else:
                    values = read_xyz(src)
                raster[i:i+size, j:j+size] = values
            return raster, int(x0), int(yy), step*1000/size
        self.far = mosaic("swissaltiregio", 10, 1000, cells(region, 10, (5, 4)))
        self.near = mosaic("swissalti3d", 1, 500, cells(corridor, 1, (0, 0)))

    def __call__(self, east, north, near=True):
        from scipy.ndimage import map_coordinates
        e, n = np.broadcast_arrays(east, north)
        def sample(tile):
            grid, left, top, size = tile
            return map_coordinates(grid, [(top-n)/size-.5, (e-left)/size-.5],
                                   order=1, mode="constant", cval=np.nan)
        z = sample(self.far)
        if near:
            h = sample(self.near)
            z = np.where(np.isfinite(h), h, z)
        return z


class Aerial:
    """Sample real map colour in Swiss grid coordinates. North is up."""
    def __init__(self, key, cache):
        self.images = {}
        self.origin = ORIGIN[key]
        self.tiles = list(imagery_tiles(key))
        self.cache = cache
        # Project on a short regular grid to avoid per-texel geodetic transforms.
        offsets = np.arange(-16000, 16001, 200.)
        e,n = np.meshgrid(self.origin[0]+offsets,self.origin[1]+offsets)
        self.mx, self.my = WEB.transform(e,n)

    def grid(self, zoom):
        if zoom not in self.images:
            tiles = [t for t in self.tiles if t.z == zoom]
            x,y = np.min(tiles,axis=0)[:2]
            w,h = (np.max(tiles,axis=0)[:2]+1 - [x,y])*256
            grid = np.zeros((h,w,3),np.uint8)
            for tile in tiles:
                i,j=(tile.y-y)*256,(tile.x-x)*256
                with Image.open(jpg(self.cache,tile)) as im:
                    grid[i:i+256,j:j+256]=np.asarray(im.convert("RGB"))
            self.images[zoom] = (grid,int(x)*256,int(y)*256)
        return self.images[zoom]

    def __call__(self, east, north, levels=(13,15,17)):
        from scipy.ndimage import map_coordinates
        e,n=np.broadcast_arrays(east,north)
        uv=np.stack([(n-self.origin[1])/200+80,(e-self.origin[0])/200+80])
        x,y=[map_coordinates(a,uv,order=1)/(2*math.pi*6378137) for a in (self.mx,self.my)]
        out=np.zeros(e.shape+(3,),np.uint8)
        for z in levels:
            grid, left, top = self.grid(z)
            scale = 256*(2**z)
            u=(x+.5)*scale-left-.5
            v=(.5-y)*scale-top-.5
            which=(u>0)&(v>0)&(u<grid.shape[1]-1)&(v<grid.shape[0]-1)
            if not np.any(which):
                continue
            coords=(v[which],u[which])
            rgb=np.stack([map_coordinates(channel,coords,order=1) for channel in grid.transpose(2,0,1)],axis=-1)
            valid = np.sum(rgb,axis=-1)>10
            out[which] = np.where(valid[:,None],rgb,out[which])
        return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--refresh-lock", action="store_true")
    args = parser.parse_args()
    lock = lock_sources(session()) if args.refresh_lock else json.loads(LOCK.read_text())
    download(args.cache, lock)
    images(args.cache, lock)
