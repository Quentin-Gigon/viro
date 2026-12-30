"""Sun and shade: taken out of the aerial photos, and worked out again for the time of day of the ride.

An aerial photo shows the light of the hour it was taken. Steep slopes on its shady side are nearly black. `Sun` finds
out where the sun stood from the way brightness follows the slope of the land. `even` divides that light out.
`sunshine` and `openness` say how much sun and sky each spot gets in the ride.
"""

import math

import numba
import numpy as np

RIDE = np.array([-0.66, 0.986, 0.59]) / np.linalg.norm([-0.66, 0.986, 0.59])  # east, up, south: the sun in the pictures of plants, as in light.mjs
HEIGHT = math.degrees(math.asin(RIDE[1]))  # of the sun on every course
WEIGHT = np.array([0.2126, 0.7152, 0.0722], np.float32)


def linear(rgb):
    v = np.arange(256) / 255
    table = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4).astype(np.float32)
    return table[rgb]


def display(light):
    v = np.clip(light, 0, 1)
    return np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.maximum(v, 1e-9) ** (1 / 2.4) - 0.055)


def blur(v, sigma):
    """A Gaussian blur. A wide one works on a smaller picture, which looks the same and takes a fraction of the time."""
    import cv2

    v = np.asarray(v, np.float32)
    less = 1
    while sigma / less > 6 and min(v.shape[:2]) / less > 100:
        less *= 2
    if less == 1:
        return cv2.GaussianBlur(v, (0, 0), sigma)
    rows, cols = v.shape[:2]
    small = cv2.resize(v, (cols // less, rows // less), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(small, (0, 0), sigma / less), (cols, rows), interpolation=cv2.INTER_LINEAR)


def direction(height, azimuth):
    """Unit vector (east, up, south) to a sun at these degrees, azimuth clockwise from north."""
    h, a = math.radians(height), math.radians(azimuth)
    return np.array([math.cos(h) * math.sin(a), math.sin(h), -math.cos(h) * math.cos(a)])


@numba.njit(parallel=True, cache=True)
def horizon(z, eye, cell, dx, dy, start, reach):
    """Tangent of the angle to the edge of what stands in one direction, seen from the heights `eye`.
    Both grids have north at the top, dx is east, dy south."""
    rows, cols = z.shape
    out = np.empty((rows, cols), np.float32)
    for i in numba.prange(rows):
        for j in range(cols):
            high, s, h = -1.0, start, eye[i, j]
            while s * cell < reach:
                x, y = j + dx * s, i + dy * s
                a, b = int(math.floor(x)), int(math.floor(y))
                if a < 0 or b < 0 or a >= cols - 1 or b >= rows - 1:
                    break
                u, v = x - a, y - b
                g = (z[b, a] * (1 - u) + z[b, a + 1] * u) * (1 - v) + (z[b + 1, a] * (1 - u) + z[b + 1, a + 1] * u) * v
                high = max(high, (g - h) / (s * cell))
                s += max(1.0, s * 0.06)
            out[i, j] = high
    return out


def shadow(z, cell, sun, reach, soft=0.05, eye=None):
    """1 where the sun reaches the heights `eye`, 0 in the shadow of what stands in the way, with a soft edge."""
    flat = math.hypot(sun[0], sun[2])
    z = z.astype(np.float32)
    edge = horizon(z, z if eye is None else eye.astype(np.float32), cell, sun[0] / flat, sun[2] / flat, 1.0, reach)
    return np.clip((sun[1] / flat - edge) / soft + 0.5, 0, 1)


def openness(z, cell, reach, ways=12, eye=None):
    """Share of the sky that is open above each spot, compared with a plain."""
    z = z.astype(np.float32)
    eye = z if eye is None else eye.astype(np.float32)
    total = 0
    for k in range(ways):
        a = 2 * math.pi * (k + 0.5) / ways
        t = np.maximum(0, horizon(z, eye, cell, math.cos(a), math.sin(a), 1.0, reach))
        total = total + 1 / (1 + t * t)  # cos² of the angle to the edge
    return total / ways


def normals(z, cell):
    """Unit normals (east, up, south) of a grid with north at the top."""
    south, east = np.gradient(z, cell)
    up = 1 / np.sqrt(1 + east**2 + south**2)
    return -east * up, up, -south * up


class Sun:
    """Where the sun stood in a photo, and how strong light and shade are in it."""

    def __init__(self, sun, ambient, direct, shade, lit):
        self.sun = np.asarray(sun, float)
        self.ambient, self.direct = np.asarray(ambient, float), np.asarray(direct, float)
        self.shade, self.lit = np.asarray(shade, float), np.asarray(lit, float)

    def save(self):
        return {k: np.asarray(getattr(self, k)).tolist() for k in ("sun", "ambient", "direct", "shade", "lit")}

    @classmethod
    def fit(cls, sun, normal, light, clear):
        """Strength of light and shade under a known sun.

        normal: N×3 (east, up, south), light: N×3 linear RGB, clear: share of sun after cast shadows.
        """
        face = normal @ sun
        value = light @ WEIGHT
        sunny, dark = (clear > 0.95) & (face > 0.25), (clear < 0.05) | (face < -0.05)
        if sunny.sum() < 400 or dark.sum() < 60:
            return None
        # Trees have grown and changed since. Where a shadow should be but is not, leave the spot out.
        dark &= value < math.sqrt(np.median(value[sunny]) * np.median(value[dark]))
        ambient = np.median(light[dark], 0)
        # Brightness of land that faces the sun squarely or less so, in steps.
        steps = [(face[k].mean(), np.median(light[k], 0), k.sum()) for k in (sunny & (face > a) & (face <= a + 0.1) for a in np.arange(0.25, 1, 0.1)) if k.sum() > 60]
        f, y, w = np.array([s[0] for s in steps]), np.array([s[1] for s in steps]), np.sqrt([s[2] for s in steps])
        direct = ((y - ambient) * (f * w**2)[:, None]).sum(0) / (f**2 * w**2).sum()
        direct = np.maximum(direct, 0.02)

        def spread(v):
            logs = np.log(v + 0.0012)
            return np.array([np.median(logs, 0), np.percentile(logs, 84, 0) - np.percentile(logs, 16, 0)])

        bright = sunny & (value > 0.03)
        level = light[bright] * ((ambient + direct * sun[1]) / (ambient + direct * np.maximum(0.3, face[bright])[:, None]))
        return cls(sun, ambient, direct, spread(light[dark]), spread(level))


def cast(tops):
    """The sun of a photo from the shadows in it: where trees, houses and ridges would throw them, it has to be dark.

    tops: [(surface, ground, light)] in cells of 1 m. Returns a direction and how sure it is.
    """
    ready = []
    for top, low, light in tops:
        value = np.log((light @ WEIGHT) + 0.002)
        ground = top - low < 0.4
        if ground.sum() > 2000:
            ready.append((top, low, value, ground))
    if not ready:
        return None, 0

    def score(height, azimuth):
        sun, apart, spread = direction(height, azimuth), 0.0, 0.0
        for top, low, value, ground in ready:
            clear = shadow(top, 1, sun, 90)[ground]
            v = value[ground]
            dark, lit = v[clear < 0.05], v[clear > 0.95]
            if min(len(dark), len(lit)) < 300:
                continue
            weight = math.sqrt(min(len(dark), len(lit)))
            apart += weight * (lit.mean() - dark.mean()) / math.sqrt((lit.var() + dark.var()) / 2 + 1e-6)
            spread += weight
        return apart / spread if spread else 0

    best = max(((score(h, a), h, a) for h in range(30, 68, 6) for a in range(100, 266, 10)), default=(0, 0, 0))
    for dh, da in ((3, 5), (1.5, 2.5), (0.75, 1.2)):
        _, h, a = best
        best = max([best, *((score(h + i * dh, a + j * da), h + i * dh, a + j * da) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j)])
    return direction(*best[1:]), float(best[0])


def even(light, face, reach, sun):
    """Take the light of the photo out of it.

    light: linear RGB. face: cosine between the ground and the photo's sun. reach: share of sun after shadows cast by
    other land. Gives the colours as if everything lay flat in the sun.
    """
    import cv2

    value = light @ WEIGHT
    flat = sun.ambient + sun.direct * sun.sun[1]
    clear = np.maximum(face, 0) * reach
    lit = light * np.clip(flat / (sun.ambient + sun.direct * np.maximum(face, 0.16)[..., None]), 0.55, 3.2)
    # In the shade only the sky lights the land. Compression spoils the colour of dark pixels first, so that comes from
    # a small neighbourhood.
    around = cv2.GaussianBlur(light, (0, 0), 1.8)
    calm = around * (value / np.maximum(around @ WEIGHT, 1e-5))[..., None]
    dim = np.clip((0.014 - value) / 0.010, 0, 1)[..., None]
    risen = (light * (1 - dim) + calm * dim) * flat / (sun.ambient + sun.direct * np.maximum(clear, 0.02)[..., None])
    # Trees have grown since the land was measured, and some shadows are not where they should be. What is really in the
    # shade is dark and bluish.
    logs = np.log((around + 0.0008) / flat)
    away = np.log(sun.ambient / flat)
    hue = away - away.mean()
    blue = (logs - logs.mean(-1, keepdims=True)) @ (hue / max(hue @ hue, 0.05))
    shaded = np.clip((logs.mean(-1) / away.mean() + 0.5 * np.clip(blue, -1, 2) - 0.62) / 0.4, 0, 1)
    w = (np.clip((0.3 - clear) / 0.22, 0, 1) * shaded)[..., None]
    return np.clip(lit * (1 - w) + risen * w, 0, 1.2)


# For land that is too flat to tell: late morning in summer.
USUAL = Sun(direction(55, 165), [0.006, 0.005, 0.016], [0.17, 0.18, 0.09], [[-4.4, -4.4, -4.2], [1.2] * 3], [[-1.95, -1.9, -2.5], [1.2, 1.1, 1.5]])
