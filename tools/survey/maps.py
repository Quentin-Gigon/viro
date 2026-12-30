"""A picture of the land from above for each course, on which the app draws the route.

usage: maps.py --cache DIR [COURSE…], for all courses that lie in the real world if none is given.

The app fits a course into a box of 240 × 140 units (`course` in studio/routes.mjs). The picture covers the same box, so
that line and land lie on each other. It is the aerial photo that the landscapes are made of, with shaded slopes.
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np

import daylight

HERE = Path(__file__).resolve()
STUDIO = HERE.parents[2] / "studio"
BOX, TIMES = (240, 140), 4  # pixels for each unit
SUMMER = {"leman": 2023, "bielersee": 2023, "chasseral": 2023, "zurich": 2023, "buchenegg": 2023}
LAKE, SEA = (0.018, 0.050, 0.062), (0.012, 0.052, 0.085)


def frame(points):
    """Longitude and latitude of every pixel, worked out as the app places the route."""
    lat, lon = (np.array([p[k] for p in points]) for k in (2, 3))
    cos = math.cos(math.radians((lat.min() + lat.max()) / 2))
    wide, high = max(1e-7, (lon.max() - lon.min()) * cos), max(1e-7, lat.max() - lat.min())
    scale = min(212 / wide, 112 / high)
    left, top = (BOX[0] - wide * scale) / 2, (BOX[1] - high * scale) / 2
    u, v = ((np.arange(n * TIMES) + 0.5) / TIMES for n in BOX)
    return np.meshgrid(lon.min() + (u - left) / (cos * scale), lat.max() - (v - top) / scale)


def calm(light, z, cell, sea):
    """Lakes and the sea in one colour. The photo shows seams there, and glitter."""
    import cv2
    from scipy.ndimage import label, maximum_filter, minimum_filter

    flat = z <= 0.05 if sea else maximum_filter(z, 3) - minimum_filter(z, 3) < 0.02
    parts, count = label(flat)
    large = np.bincount(parts.ravel(), minlength=count + 1) * cell * cell > 90000
    large[0] = False
    wet = large[parts].astype(np.uint8)
    if not sea:
        wet = cv2.dilate(wet, np.ones((3, 3), np.uint8))  # the filter above took the rim away
    share = cv2.resize(cv2.GaussianBlur(wet.astype(np.float32), (0, 0), 0.7), light.shape[1::-1], interpolation=cv2.INTER_LINEAR)[..., None]
    away = cv2.resize(cv2.distanceTransform(wet, cv2.DIST_L2, 5), light.shape[1::-1], interpolation=cv2.INTER_LINEAR)[..., None] * cell
    deep = 0.45 + 0.55 * np.clip(away / (900 if sea else 300), 0, 1)
    usual = np.array(SEA if sea else LAKE, np.float32)
    near = np.where(light.max(-1, keepdims=True) < 0.03, usual, np.minimum(light, 0.2))  # black: beyond the last photo
    body = near * (1 - deep) + usual * deep
    return light * (1 - share) + body * share


def picture(key, cache):
    import cv2
    from PIL import Image

    raw = json.loads((STUDIO / "routes" / f"{key}.json").read_text())
    lon, lat = frame(raw["points"])
    if key == "lanzarote":
        import canary

        survey = canary.Canary(cache)
    else:
        import sources

        survey = sources.Swiss(cache)
        survey.summer = SUMMER.get(key)
    x, y = survey.project.transform(lon, lat)
    size = max(np.ptp(x) / lon.shape[1], np.ptp(y) / lon.shape[0])
    cell = max(2.0, size / 1.6)
    left, bottom = math.floor(x.min() / 100) * 100 - 200, math.floor(y.min() / 100) * 100 - 200
    cols, rows = math.ceil((x.max() + 200 - left) / cell), math.ceil((y.max() + 200 - bottom) / cell)
    bounds = left, bottom, left + cols * cell, bottom + rows * cell
    zoom = min(16, math.ceil(math.log2(156543.03 * math.cos(math.radians(lat.mean())) / cell)))
    light = daylight.linear(survey.wide_photo(bounds, (rows, cols), zoom))
    grain = max(10.0, cell)
    low = survey.far_heights((left, bottom, left + round(cols * cell / grain) * grain, bottom + round(rows * cell / grain) * grain), (round(rows * cell / grain), round(cols * cell / grain)))
    low = np.nan_to_num(low.astype(np.float32))
    light = calm(light, low, grain, key == "lanzarote")
    # Slopes that look north-west lie in the light, as on every map.
    south, east = np.gradient(cv2.GaussianBlur(low, (0, 0), 1.0), grain)
    tall = 1.5 if np.ptp(low) > 1500 else 2.2
    n = np.stack([-east * tall, np.ones_like(low), south * -tall], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    sun = np.array([-0.5, 0.707, -0.5])
    shade = np.clip(0.42 + 0.58 * (n @ sun) / sun[1], 0.35, 1.5)
    light = light * cv2.resize(shade.astype(np.float32), (cols, rows), interpolation=cv2.INTER_LINEAR)[..., None]
    u, v = ((x - left) / cell - 0.5).astype(np.float32), ((bounds[3] - y) / cell - 0.5).astype(np.float32)
    out = cv2.remap(cv2.GaussianBlur(light.astype(np.float32), (0, 0), 0.6 * size / cell / 1.6 + 0.2), u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    # The whole picture as bright as a sunny day, and a little crisper.
    out = out * (0.16 / max(1e-3, np.median(out @ daylight.WEIGHT))) ** 0.7
    out = daylight.display(np.clip(out, 0, 1))
    out = np.clip(out + 0.6 * (out - cv2.GaussianBlur(out, (0, 0), 1.2)), 0, 1)
    file = STUDIO / "art" / f"map-{key}.webp"
    Image.fromarray(np.rint(out * 255).astype(np.uint8)).save(file, "WEBP", quality=74, method=6)
    print(key, f"{size:.0f} m per pixel", f"{file.stat().st_size // 1000} kB", flush=True)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--cache", type=Path, required=True)
    a.add_argument("courses", nargs="*")
    a = a.parse_args()
    for key in a.courses or ("zurich", "leman", "bielersee", "buchenegg", "chasseral", "scheidegg", "tremola", "alpine", "lanzarote"):
        picture(key, a.cache)
