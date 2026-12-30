"""Paint the pictures for the Lanzarote scenery. Run with Python, Pillow and NumPy. Name one to paint only that.

volcanoes.webp: a made-up field of cinder cones on the horizon, seen from the middle of a lava plain. It spans 3.2
radians from left to right, and TOP times its distance from the horizon to its upper edge.
canaries.webp: palms and a cactus spurge above, low plants below, each on the lower edge of its own cell. The light
comes from the left, as in forest.webp.
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

DEST = Path(__file__).resolve().parents[1] / "studio" / "scenery"
WIDTH, HEIGHT, FINE = 4096, 320, 2
TOP = 0.096
SUN = np.array([-0.72, -0.30, 0.52])  # to the right, away, up
rng = np.random.default_rng(1730)


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


class Noise:
    """Value noise on a repeating 256 x 256 lattice."""

    def __init__(self):
        self.grid = rng.random((256, 256))

    def __call__(self, x, y):
        i, j = np.floor(x).astype(int), np.floor(y).astype(int)
        u, v = smooth(x - i), smooth(y - j)
        g = self.grid
        i, j, k, m = i & 255, j & 255, (i + 1) & 255, (j + 1) & 255
        return (g[i, j] * (1 - u) + g[k, j] * u) * (1 - v) + (g[i, m] * (1 - u) + g[k, m] * u) * v


noise = Noise()


def layers(x, y, count=4):
    return sum(noise(x * 2**n + 17.3 * n, y * 2**n - 9.1 * n) * 0.5 ** (n + 1) for n in range(count))


def cones():
    """Where each cone stands: angle, distance, height, how wide its crater is, and its colours at the rim and below."""
    rust, ochre, plum, coal = (0.47, 0.25, 0.18), (0.56, 0.41, 0.28), (0.36, 0.25, 0.24), (0.25, 0.22, 0.215)
    listed = [
        (-1.40, 5600, 430, 0.27, rust, coal), (-1.13, 3500, 170, 0.36, coal, coal),
        (-0.95, 6900, 560, 0.20, ochre, rust), (-0.72, 4500, 270, 0.40, plum, coal),
        (-0.50, 8000, 560, 0.24, rust, plum), (-0.33, 5600, 250, 0.36, ochre, plum),
        (-0.12, 9400, 720, 0.18, plum, rust), (0.06, 5000, 370, 0.31, rust, coal),
        (0.27, 7300, 420, 0.28, coal, plum), (0.41, 4100, 190, 0.42, ochre, coal),
        (0.60, 6600, 610, 0.22, rust, ochre), (0.83, 8700, 640, 0.20, ochre, rust),
        (1.00, 4400, 260, 0.38, plum, coal), (1.19, 7100, 480, 0.26, rust, coal),
        (1.41, 5200, 390, 0.30, ochre, rust), (1.55, 7900, 560, 0.22, plum, rust),
    ]
    tones = [(rust, coal), (coal, coal), (ochre, plum), (plum, coal)]
    small = [
        (a, rng.uniform(2600, 9500), rng.uniform(40, 120), rng.uniform(0.25, 0.5), *tones[k % 4])
        for k, a in enumerate(np.linspace(-1.55, 1.55, 19) + rng.uniform(-0.07, 0.07, 19))
    ]
    return [(d * np.sin(a), d * np.cos(a), h, rim, np.array(c), np.array(e)) for a, d, h, rim, c, e in listed + small]


CONES = cones()


def land(x, y):
    """Height of the ground and its colour."""
    away = np.hypot(x, y)
    far = smooth((away - 9500) / 3500)
    height = -30 + 60 * layers(x / 1700, y / 1700) + far * 760 * np.maximum(0, layers(x / 4300 + 40, y / 4300) - 0.4)
    tint = np.empty(x.shape + (3,))
    tint[:] = np.array([0.25, 0.225, 0.22]) + far[..., None] * np.array([0.13, 0.07, 0.03])
    ground = height
    for n, (cx, cy, high, rim, crown, flank) in enumerate(CONES):
        dx, dy = x - cx, y - cy
        out = np.hypot(dx, dy)
        near = out < high * 4.2
        if not near.any():
            continue
        around = np.arctan2(dy, dx)
        wide = high * 2.95 * (1 + 0.34 * (noise(np.cos(around) * 1.3 + n * 7, np.sin(around) * 1.3 + 3) - 0.5))
        q = out / wide
        # Straight flanks of loose cinder run out into a wide foot. The rim is worn round, and lower on the side
        # where the lava broke out.
        side = (1 - q) / (1 - rim)
        flanks = np.where(side < 0.36, np.clip(side + 0.12, 0, None) ** 2 / 0.96, side - 0.12) / 0.88
        round_off = 0.045 * np.exp(-(((q - rim) / 0.055) ** 2))
        bowl = 1 - 0.36 * (1 - (q / rim) ** 2)
        breach = 0.34 * smooth(1.3 * np.cos(around - n * 2.4) - 0.3) * np.exp(-(((q - rim * 0.8) / 0.34) ** 2))
        gully = noise(around * 6.0 + n * 3.1, q * 1.1) - 0.5 + 0.55 * (noise(around * 15.0 + n, q * 1.9) - 0.5)
        worn = 0.085 * gully * smooth((q - rim) / 0.22) * smooth((1.05 - q) / 0.3)
        rise = high * (np.where(q < rim, bowl, flanks) - round_off - breach + worn)
        rise = np.where(q < 1.12, np.maximum(rise, 0), 0)
        taller = near & (ground + rise > height)
        height = np.where(taller, ground + rise, height)
        # Red and ochre near the vents, black ash blown over the rest in long patches.
        level = np.clip(rise / high, 0, 1)
        ash = smooth((layers(x / 420 + n, (y + 1.6 * rise) / 420 + n) - 0.62 + 0.62 * level) / 0.34)[..., None]
        streak = 0.88 + 0.26 * noise(around * 11.0, q * 2.5 + n)[..., None]
        paint = (crown * ash + flank * (1 - ash)) * streak
        part = smooth(level / 0.16)[..., None]
        tint = np.where(taller[..., None], tint * (1 - part) + paint * part, tint)
    return height, tint


def save(picture, name, **how):
    Image.fromarray((np.clip(picture, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA").save(DEST / name, method=6, **how)
    print(f"{name}: {(DEST / name).stat().st_size / 1000:.0f} kB")


def shrink(picture, fine):
    """Average blocks of premultiplied pixels. The page multiplies the colours by the alpha itself when it loads one."""
    high, wide = picture.shape[0] // fine, picture.shape[1] // fine
    picture = picture.reshape(high, fine, wide, fine, 4).mean((1, 3))
    picture[..., :3] /= np.maximum(picture[..., 3:], 1e-4)
    return picture


def volcanoes():
    wide, high = WIDTH * FINE, HEIGHT * FINE
    angle = (np.arange(wide) + 0.5) / wide * 3.2 - 1.6
    picture = np.zeros((high, wide, 3), np.float32)
    top = np.zeros(wide)
    sun = SUN / np.linalg.norm(SUN)
    rows = np.arange(high)[:, None]
    distance = 1500.0
    while distance < 17000:
        x, y = distance * np.sin(angle), distance * np.cos(angle)
        height, tint = land(x, y)
        reach = height / distance / TOP * high
        seen = reach > top
        if seen.any():
            columns = np.flatnonzero(seen)
            px, py, e = x[columns], y[columns], 9.0
            east = (land(px + e, py)[0] - land(px - e, py)[0]) / (2 * e)
            north = (land(px, py + e)[0] - land(px, py - e)[0]) / (2 * e)
            normal = np.stack([-east, -north, np.ones_like(east)], -1)
            normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
            light = np.clip(normal @ sun, 0, 1)[:, None]
            grit = 0.9 + 0.22 * layers(px / 45, py / 45, 3)[:, None]
            c = tint[columns] * grit * (np.array([0.50, 0.54, 0.66]) + light * np.array([1.30, 1.10, 0.86]))
            amber = np.exp(-(((angle[columns] + 0.383) / 0.5) ** 2))[:, None]
            haze = np.array([0.70, 0.77, 0.82]) * (1 - amber) + np.array([1.0, 0.82, 0.62]) * amber
            veil = 1 - np.exp(-((distance / 13500) ** 1.35))
            c = np.clip(c * (1 - veil) + haze * veil, 0, 1).astype(np.float32)
            block = (rows >= np.floor(top[columns])) & (rows < reach[columns])
            part = picture[:, columns]
            picture[:, columns] = np.where(block[..., None], c[None], part)
            top[columns] = reach[columns]
        distance *= 1.0008
    if top.max() > high:
        raise ValueError("A volcano stands above the picture")
    alpha = np.clip(top[None] - rows, 0, 1)
    save(shrink(np.dstack([picture * alpha[..., None], alpha])[::-1], FINE), "volcanoes.webp", quality=82)


LAMP = np.array([-0.62, 0.66, 0.42])  # the light on the plants: x right, y up, z towards the viewer
LAMP /= np.linalg.norm(LAMP)
FOOT = 2040  # where a tall plant stands in its cell, in fine pixels from the top


def paint(color, light=1.0):
    warm = np.array([1 + 0.06 * (light - 1), 1, 1 - 0.10 * (light - 1)])
    return *(int(c) for c in np.clip(np.array(color) * light * warm, 0, 1) * 255), 255


def unit(v):
    return v / max(1e-9, np.linalg.norm(v))


def palm(draw, height, crown, lean, count, thick, green):
    """A date palm: a scarred trunk, and fronds that bend under their own weight, the far ones first."""

    def trunk(t):
        return 512 + lean * t**1.7, FOOT - height * t

    rings = 90
    for k in range(rings):
        (x0, y0), (x1, y1) = trunk(k / rings), trunk((k + 1) / rings)
        w = thick * (1.12 - 0.3 * k / rings + 0.35 * max(0, 0.08 - k / rings) / 0.08)
        for n in range(9):
            a, b = -1 + 2 * n / 9, -1 + 2 * (n + 1) / 9
            light = 0.52 + 0.62 * max(0, math.sin((1 - (n + 0.5) / 9) * math.pi * 0.9)) + rng.uniform(-0.1, 0.1)
            light *= 0.87 if (k + n) % 2 else 1
            outline = [(x0 + a * w, y0 + 5), (x0 + b * w, y0 + 5), (x1 + b * w, y1 - 3), (x1 + a * w, y1 - 3)]
            draw.polygon(outline, fill=paint((0.47, 0.37, 0.27), light))
    top = np.array([trunk(1)[0], -trunk(1)[1], 0.0])
    fronds = []
    for n in range(count):
        up = 1.45 - 2.45 * ((n + 0.5) / count) ** 0.82 + rng.uniform(-0.1, 0.1)
        around = n * 2.39996 + rng.uniform(-0.2, 0.2)
        aim = np.array([math.cos(up) * math.cos(around), math.sin(up), math.cos(up) * math.sin(around)])
        fronds.append((aim, crown * rng.uniform(0.84, 1.06), up))
    for aim, reach, up in sorted(fronds, key=lambda frond: frond[0][2]):
        dry = np.clip((-0.5 - up) / 0.45, 0, 1) * 0.75  # the lowest fronds are old and brown
        color = (np.array(green) * (1 - dry) + np.array([0.52, 0.40, 0.22]) * dry) * rng.uniform(0.9, 1.1)
        bow = 0.30 + 0.34 * math.cos(up)

        def along(t):
            return top + reach * (aim * t + np.array([0, -bow * t**2.1, 0]))

        side = unit(np.cross(aim, [0, 1, 0]) + rng.normal(0, 0.12, 3))
        before, blades = along(0), 52
        for k in range(1, blades + 1):
            t = k / blades
            here = along(t)
            ahead = unit(here - before)
            face = unit(np.cross(side, ahead))
            lit = 0.5 * (aim @ LAMP) + 0.5 * ((here - top) / reach) @ LAMP
            for sign in (-1, 1):
                long = reach * 0.235 * math.sin(math.pi * (0.16 + 0.70 * t) ** 0.8)
                droop = np.array([0, -0.24, 0]) + rng.normal(0, 0.06, 3)
                blade = unit(sign * side * 0.86 + ahead * (0.55 + 0.5 * t) + droop) * long
                light = 0.60 + 0.34 * abs(face @ LAMP) + 0.48 * lit + 0.08 * sign * np.sign(ahead[0])
                a, b, c = here[:2], here[:2] + blade[:2] * 0.45, here[:2] + blade[:2]
                across = unit(np.array([-blade[1], blade[0]])) * 5.2
                outline = [a - across / 2, b - across, c, b + across, a + across / 2]
                draw.polygon([(x, -y) for x, y in outline], fill=paint(color, light + rng.uniform(-0.09, 0.09)))
            stem = [(before[0], -before[1]), (here[0], -here[1])]
            draw.line(stem, fill=paint((0.58, 0.56, 0.32), 0.95), width=max(3, round(11 * (1 - t))))
            before = here


def cactus(draw):
    """A candelabra spurge: ribbed columns that leave the foot sideways and then stand up."""
    stems = []
    for n in range(23):
        out = -1 + 2 * n / 22 + rng.uniform(-0.05, 0.05)
        high = rng.uniform(780, 1500) * (1 - 0.38 * abs(out))
        stems.append((rng.uniform(-1, 1), out * 400, high, rng.uniform(33, 43)))
    for depth, out, high, wide in sorted(stems):
        line = []
        for k in range(61):
            t = k / 60
            rise = high * max(0, t - 0.05 * abs(out) / 385) ** 1.06
            line.append((512 + out * min(1, t * 3.4) ** 0.62, FOOT - 20 - rise))
        for k, ((x0, y0), (x1, y1)) in enumerate(zip(line, line[1:])):
            w = wide * {57: 0.93, 58: 0.8, 59: 0.55}.get(k, 1)  # round at the top
            size = math.hypot(x1 - x0, y1 - y0) or 1
            nx, ny = (y0 - y1) / size, (x1 - x0) / size
            for n in range(10):
                a, b = (1 - 2 * n / 10) * w, (1 - 2 * (n + 1) / 10) * w
                light = (1.28 - 0.86 * (n + 0.5) / 10) * (0.8 if n % 3 == 2 else 1) * (0.78 + 0.22 * depth)
                outline = [(x0 - nx * a, y0 - ny * a), (x0 - nx * b, y0 - ny * b),
                           (x1 - nx * b, y1 - ny * b - 2), (x1 - nx * a, y1 - ny * a - 2)]
                draw.polygon(outline, fill=paint((0.36, 0.47, 0.30), light * rng.uniform(0.95, 1.05)))


def dome(wide, high, count, flat=1.0):
    """Points in half a ball, the far ones first."""
    points = []
    for _ in range(count):
        around, up = rng.uniform(0, 2 * math.pi), math.asin(rng.uniform(0, 1) ** flat)
        across = math.cos(up) * wide
        points.append(np.array([across * math.cos(around), math.sin(up) * high, across * math.sin(around)]))
    return sorted(points, key=lambda point: point[2])


def spurge(draw):
    """Tabaiba, a round grey-green shrub: bare forks with a tuft of leaves on every tip."""
    for tip in dome(890, 800, 330):
        tip = tip * (rng.uniform(0.86, 1.02) if rng.random() < 0.75 else rng.uniform(0.55, 0.85))
        root, elbow = tip * np.array([0.12, 0.02, 0.1]), tip * np.array([0.62, 0.42, 0.6])
        branch = [(1024 + q[0], 1016 - q[1]) for q in (root, elbow, tip)]
        draw.line(branch, fill=paint((0.47, 0.42, 0.35), 0.8 + 0.25 * (tip[2] > 0)), width=15, joint="curve")
        normal = unit(tip)
        light = 0.62 + 0.55 * max(-0.3, normal @ LAMP) + rng.uniform(-0.08, 0.08)
        color = np.array([0.52, 0.57, 0.33]) * rng.uniform(0.92, 1.08)
        x, y = branch[-1]
        for _ in range(17):
            a, long = rng.uniform(0, 2 * math.pi), rng.uniform(42, 76)
            dx = normal[0] * 34 + math.cos(a) * long
            dy = -normal[1] * 34 - (math.sin(a) * 0.9 + 0.25) * long
            nx, ny = unit(np.array([-dy, dx])) * 10
            leaf = [(x, y), (x + dx / 2 + nx, y + dy / 2 + ny), (x + dx, y + dy), (x + dx / 2 - nx, y + dy / 2 - ny)]
            draw.polygon(leaf, fill=paint(color, light * rng.uniform(0.88, 1.14)))


def thorns(draw):
    """Aulaga, a cushion of dry forked thorns with a few yellow flowers."""
    for spot in dome(920, 600, 1500, 0.8):
        r = rng.uniform(0.25, 1) ** 0.6
        spot = spot * r
        x, y = 1024 + spot[0], 1016 - spot[1]
        light = 0.55 + 0.5 * max(-0.25, unit(spot) @ LAMP) + 0.25 * r + rng.uniform(-0.13, 0.13)
        color = np.array([0.62, 0.55, 0.33]) * (1 - 0.35 * rng.random())
        aim = math.atan2(spot[1] + 120, spot[0]) + rng.normal(0, 0.7)
        for _ in range(4):
            long = rng.uniform(34, 70)
            nx, ny = x + math.cos(aim) * long, y - math.sin(aim) * long
            if ny > 1016:
                break
            draw.line([(x, y), (nx, ny)], fill=paint(color, light), width=8)
            fork = aim + rng.choice([-1, 1]) * rng.uniform(0.7, 1.1)
            tip = (nx + math.cos(fork) * 38, ny - math.sin(fork) * 38)
            draw.line([(nx, ny), tip], fill=paint(color, light * 1.05), width=6)
            x, y, aim = nx, ny, aim + rng.normal(0, 0.55)
        if rng.random() < 0.055 and spot[2] > -200:
            draw.ellipse((x - 13, y - 13, x + 13, y + 13), fill=paint((0.93, 0.78, 0.24)))


def aloe(draw):
    """Three rosettes of thick pointed leaves, and their flower spikes."""
    for middle, k in ((560, 0.72), (1530, 0.66), (1040, 1.0)):
        for _ in range(3 if k == 1 else 2):
            x, high, bend = middle + rng.uniform(-150, 150) * k, rng.uniform(760, 930) * k, rng.uniform(-60, 60)
            stalk = [(middle, 956), (x + bend * 0.4, 1016 - high * 0.6), (x + bend, 1016 - high)]
            draw.line(stalk, fill=paint((0.47, 0.45, 0.3)), width=14, joint="curve")
            for j in range(46):
                t = j / 46
                y = 1016 - high - 60 + 250 * (1 - t)
                for side in (-1, 1):
                    out = side * (38 * (1 - t) + 9) * rng.uniform(0.6, 1)
                    tip = (x + bend + out, y + 22 * (1 - t) + rng.uniform(-6, 6))
                    light = 1.08 - 0.3 * (side > 0) + rng.uniform(-0.1, 0.1)
                    draw.line([(x + bend, y), tip], fill=paint((0.90, 0.66, 0.22), light), width=11)
        leaves = [(rng.uniform(-1, 1), rng.uniform(0.12, 1.45), rng.choice([-1, 1]), rng.uniform(0.8, 1.05))
                  for _ in range(44)]
        for depth, up, side, long in sorted(leaves):
            reach, points = 560 * k * long, []
            for j in range(13):
                t = j / 12
                x = middle + side * (26 * k + math.cos(up) * reach * t * (1 + 0.10 * t))
                y = 1028 - math.sin(up) * reach * t + 90 * k * math.cos(up) * t**2.3 - 30 * k * t
                points.append(np.array([x, y]))
            light = 0.66 + 0.42 * (0.5 - 0.5 * side * math.cos(up)) + 0.22 * depth + rng.uniform(-0.07, 0.07)
            for j, (a, b) in enumerate(zip(points, points[1:])):
                w0, w1 = (39 * k * (1 - (i / 12) ** 1.7) for i in (j, j + 1))
                upper = unit(np.array([a[1] - b[1], b[0] - a[0]]))
                upper = -upper if upper[1] > 0 else upper
                for sign, color, share in ((1, (0.44, 0.56, 0.42), 1.16), (-1, (0.40, 0.52, 0.40), 0.78)):
                    outline = [a + sign * upper * w0, b + sign * upper * w1, b, a]
                    draw.polygon([tuple(q) for q in outline], fill=paint(color, light * share))


def vine(draw):
    """A vine without a frame, as they grow in the pits of La Geria, with long shoots lying on the ground."""
    for _ in range(7):
        x = 1024 + rng.uniform(-60, 60)
        draw.line([(x, 1016), (x + rng.uniform(-260, 260), 686)], fill=paint((0.36, 0.27, 0.2), 0.9), width=26)
    for spot in dome(900, 640, 1150, 1.2):
        spot = spot * rng.uniform(0.35, 1.03) ** 0.7
        x, y = 1024 + spot[0], 976 - spot[1]
        light = 0.56 + 0.62 * max(-0.2, unit(spot) @ LAMP) + rng.uniform(-0.13, 0.13)
        color = (0.50, 0.66, 0.22) if rng.random() < 0.8 else (0.63, 0.70, 0.25)
        size, turn, leaf = rng.uniform(34, 54), rng.uniform(0, 2 * math.pi), []
        for j in range(10):
            a, q = turn + j * math.pi / 5, size * (0.66 if j % 2 else 1)
            leaf.append((x + math.cos(a) * q, min(1016, y + math.sin(a) * q * 0.86)))
        draw.polygon(leaf, fill=paint(color, light))


def canaries():
    tall, low = (1024, 2048), (2048, 1024)
    cells = [
        (0, 0, tall, lambda d: palm(d, 1470, 470, 30, 78, 45, (0.42, 0.50, 0.22))),
        (1024, 0, tall, lambda d: palm(d, 1590, 400, -85, 66, 34, (0.46, 0.53, 0.25))),
        (2048, 0, tall, lambda d: palm(d, 640, 470, -14, 84, 56, (0.39, 0.48, 0.23))),
        (3072, 0, tall, cactus),
        (0, 2048, low, spurge),
        (2048, 2048, low, thorns),
        (0, 3072, low, aloe),
        (2048, 3072, low, vine),
    ]
    picture = Image.new("RGBA", (4096, 4096))
    for x, y, size, plant in cells:
        cell = Image.new("RGBA", size)
        plant(ImageDraw.Draw(cell))
        picture.paste(cell, (x, y))
    picture = np.asarray(picture, np.float32) / 255
    picture = np.concatenate([picture[..., :3] * picture[..., 3:], picture[..., 3:]], -1)
    save(shrink(picture, 2), "canaries.webp", quality=78)


if __name__ == "__main__":
    for name, work in (("volcanoes", volcanoes), ("canaries", canaries)):
        if name in sys.argv[1:] or not sys.argv[1:]:
            rng = np.random.default_rng(1730)
            noise, CONES = Noise(), cones()
            work()
