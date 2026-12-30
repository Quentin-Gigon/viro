"""Draw the original travel posters. Run with Python, Pillow and NumPy. Name courses to draw only those."""

import argparse
import math as m
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageColor, ImageDraw

DEST = Path(__file__).resolve().parents[1] / "studio" / "art"
S = 2
W, H = 1600, 970


def color(c):
    return ImageColor.getrgb(c) if isinstance(c, str) else c


def blend(c, d, t):
    return tuple(round(a + (b - a) * t) for a, b in zip(color(c), color(d)))


def pt(p):
    return tuple(round(x * S) for x in p)


def poly(ps, c):
    draw.polygon([pt(p) for p in ps], fill=c)


def line(ps, c, w=1):
    draw.line([pt(p) for p in ps], fill=c, width=round(w * S), joint="curve")


def rect(x, y, w, h, c):
    draw.rectangle([pt((x, y)), pt((x + w, y + h))], fill=c)


def disc(x, y, r, c):
    draw.ellipse([pt((x - r, y - r)), pt((x + r, y + r))], fill=c)


def egg(x, y, a, b, c):
    draw.ellipse([pt((x - a, y - b)), pt((x + a, y + b))], fill=c)


def grad(a, b, c, d):
    for i in range(int(a * S), int(b * S)):
        draw.line([(0, i), (W * S, i)], fill=blend(c, d, (i / S - a) / (b - a)))


def curve(a, b, c, d, n=64):
    return [
        tuple(
            (1 - t) ** 3 * a[k] + 3 * (1 - t) ** 2 * t * b[k] + 3 * (1 - t) * t**2 * c[k] + t**3 * d[k]
            for k in range(2)
        )
        for t in np.linspace(0, 1, n)
    ]


def pine(x, y, h, c, light=None):
    rect(x - h * 0.013, y - h * 0.35, h * 0.026, h * 0.35, c)
    for i in range(9):
        u = i / 10
        w = (0.047 + u * 0.13) * h
        z = y - h * (1 - 0.875 * u)
        r = w * random.uniform(0.7, 1.25)
        poly([(x, z), (x - r, z + 0.22 * h), (x, z + 0.19 * h), (x + w, z + 0.205 * h)], c)
        if light:
            poly([(x, z), (x - r, z + 0.22 * h), (x - 0.035 * h, z + 0.15 * h)], light)


def ridge(coords, base, lit, snow=None, rough=22):
    def make(a, b, amp):
        if b[0] - a[0] < 7:
            return [a]
        mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5 + random.uniform(-amp, amp))
        return make(a, mid, amp * 0.59) + make(mid, b, amp * 0.59)

    allp = []
    for a, b in zip(coords, coords[1:]):
        allp.extend(make(a, b, rough))
    allp.append(coords[-1])
    poly(allp + [(W, H), (0, H)], base)
    for i, (a, b) in enumerate(zip(coords, coords[1:])):
        if b[1] >= a[1]:
            continue
        front = [p for p in allp if a[0] <= p[0] <= b[0]]
        if len(front) < 2:
            continue
        margin = min(120, (b[0] - a[0]) * 0.6)
        x, y = b
        poly(
            front
            + [
                (x - margin * 0.38, y + 80),
                (x - margin * 0.25, y + 104),
                (x - margin, y + 200),
                (a[0] + 12, a[1] + 96),
            ],
            lit,
        )
        if snow and b[1] < 370:
            flank = [p for p in allp if x - 165 <= p[0] <= x + 180 and p[1] < y + 104]
            if not flank:
                continue
            _bottom = [
                (xx, yy + random.randint(3, 18) + max(0, 1 - abs(xx - x) / 105) * 37) for xx, yy in flank
            ]
            for idx in range(0, len(flank) - 1):
                xx, yy = flank[idx]
                xx2, yy2 = flank[idx + 1]
                c = snow if xx < x else blend(snow, base, 0.32)
                if random.random() < 0.22:
                    continue
                j = 5 + random.uniform(0, 62) * (1 - min(1, abs(xx - x) / 145))
                poly(
                    [
                        (xx, yy),
                        (xx2, yy2),
                        (xx2 + random.uniform(0, 27), yy2 + j * 0.97),
                        (xx + random.uniform(-35, 15), yy + j * 1.4),
                    ],
                    c,
                )
            poly(
                [
                    (x, y),
                    (x - 90, y + 94),
                    (x - 38, y + 67),
                    (x - 87, y + 176),
                    (x - 5, y + 82),
                    (x + 12, y + 61),
                ],
                snow,
            )
            poly(
                [(x, y), (x + 28, y + 59), (x + 10, y + 49), (x + 74, y + 163), (x + 15, y + 105)],
                blend(snow, base, 0.3),
            )
    return allp


def town(x, y, s, clock=False):
    def block(x, y, w, h, wall, roof):
        rect(x, y - h, w, h, wall)
        rect(x + w * 0.61, y - h, w * 0.39, h, blend(wall, "#143347", 0.24))
        poly(
            [
                (x - 3 * s, y - h),
                (x + w * 0.19, y - h - w * 0.2),
                (x + w * 0.8, y - h - w * 0.2),
                (x + w + 3 * s, y - h),
            ],
            roof,
        )
        for j in range(int(h / (9 * s)) - 1):
            for k in range(int(w / (8 * s)) - 1):
                rect(x + (k + 1) * 7.7 * s, y - h + (j + 0.7) * 9 * s, 2.5 * s, 4 * s, "#356074")

    for i in range(28):
        w = random.uniform(12, 35) * s
        h = random.uniform(18, 54) * s
        block(
            x + i * s * 16,
            y,
            w,
            h,
            random.choice(["#edd8b4", "#f2ce9f", "#c7b097", "#e6ad89"]),
            random.choice(["#bb6347", "#965341", "#435469"]),
        )
    if clock:
        u = x + 194 * s
        block(u - 49 * s, y, 88 * s, 60 * s, "#f8dcb5", "#be6044")
        for j in [0, 29]:
            off = u + j * s
            z = y - 124 * s
            rect(off, z, 25 * s, 118 * s, "#f7deac")
            rect(off + 14 * s, z, 11 * s, 118 * s, "#be9778")
            for k in range(3):
                rect(off + (3 + 7 * k) * s, z + 7 * s, 3 * s, 14 * s, "#304853")
            rect(off - 3 * s, z - 4 * s, 31 * s, 5 * s, "#253c46")
            poly(
                [
                    (off - 2 * s, z - 4 * s),
                    (off + 3 * s, z - 12 * s),
                    (off + 7 * s, z - 26 * s),
                    (off + 18 * s, z - 26 * s),
                    (off + 22 * s, z - 12 * s),
                    (off + 27 * s, z - 4 * s),
                ],
                "#385960",
            )
            line([(off + 12 * s, z - 23 * s), (off + 12 * s, z - 33 * s)], "#35484d", 1.5)
        off = x + 86 * s
        z = y - 93 * s
        rect(off, z, 19 * s, 93 * s, "#fde1b6")
        rect(off + 13 * s, z, 7 * s, 93 * s, "#d4a27d")
        poly([(off - 3 * s, z), (off + 10 * s, z - 87 * s), (off + 23 * s, z)], "#24716c")
        disc(off + 9 * s, z + 12 * s, 7 * s, "#25495b")
        disc(off + 9 * s, z + 12 * s, 5 * s, "#ffcc75")


def rider(x, y, s):
    # Road bike and rider in profile, lit from behind.
    def P(x0, y0):
        return (x + x0 * s, y + y0 * s)

    def L(ps, c, w):
        line([P(*p) for p in ps], c, w * s)

    def F(ps, c):
        poly([P(*p) for p in ps], c)

    def D(a, b, r, c):
        disc(*P(a, b), r * s, c)

    ink = "#102637"
    skin = "#e49b62"
    sun = "#ffd18c"
    jersey = "#ed4226"
    edge = "#a4221b"
    for a in [-75, 83]:
        cx, cy = P(a, -58)
        draw.ellipse(
            [pt((cx - 55 * s, cy - 55 * s)), pt((cx + 55 * s, cy + 55 * s))],
            outline=ink,
            width=round(7 * S * s),
        )
        draw.ellipse(
            [pt((cx - 51 * s, cy - 51 * s)), pt((cx + 51 * s, cy + 51 * s))],
            outline="#ead6ae",
            width=max(1, round(S * s * 1.5)),
        )
        for q in range(14):
            t = q * m.pi / 7
            L([(a, -58), (a + 51 * m.cos(t), -58 + 51 * m.sin(t))], "#394352", 0.85)
        D(a, -58, 5, ink)
    # far leg
    L([(-37, -137), (18, -117), (22, -64)], "#ab5b40", 16)
    L([(14, -61), (33, -61)], ink, 10)
    L([(-75, -58), (-30, -127), (54, -130), (61, -106), (83, -58)], ink, 5)
    L([(-75, -58), (-10, -49), (60, -109)], ink, 7)
    L([(-10, -49), (-35, -152)], ink, 6)
    L([(-75, -58), (-31, -128), (54, -130), (60, -111), (-10, -49), (-31, -128)], "#f9c272", 3.3)
    L([(-49, -149), (-22, -150)], ink, 6)
    D(-10, -49, 14, ink)
    D(-10, -49, 10, "#c78548")
    D(-10, -49, 6, ink)
    L([(-75, -64), (-11, -62)], ink, 1)
    L([(-75, -53), (-10, -35)], ink, 1)
    L(
        [(53, -131), (48, -144), (75, -148), (79, -143), (92, -143), (96, -136), (94, -128), (83, -124)],
        ink,
        5,
    )
    L([(-10, -49), (-25, -32)], ink, 4)
    # lower leg and sock
    F([(18, -85), (27, -77), (0, -57), (-30, -30), (-41, -34), (-24, -61), (-5, -83)], skin)
    L([(-34, -37), (-18, -58)], "#fff1d7", 12)
    F([(-42, -39), (-28, -32), (-11, -31), (-7, -25), (-12, -22), (-42, -25), (-46, -30)], ink)
    # thighs, shorts, far arm
    F(
        [(-29, -157), (-6, -141), (28, -112), (31, -91), (20, -82), (-1, -92), (-11, -108), (-55, -132)],
        skin,
    )
    F(
        [
            (-46, -167),
            (-12, -177),
            (4, -154),
            (21, -129),
            (0, -102),
            (-46, -130),
            (-56, -140),
            (-55, -153),
        ],
        ink,
    )
    F([(-49, -160), (-22, -165), (15, -129), (9, -123), (-19, -140), (-47, -146)], "#213d51")
    L([(28, -202), (55, -163), (77, -150)], "#995737", 12)
    # jersey
    F(
        [
            (-54, -159),
            (-42, -188),
            (-17, -205),
            (14, -217),
            (38, -217),
            (52, -207),
            (54, -189),
            (34, -181),
            (9, -172),
            (-8, -152),
            (-43, -153),
        ],
        jersey,
    )
    F(
        [(-54, -159), (-36, -164), (4, -181), (27, -210), (52, -198), (34, -181), (9, -172), (-8, -152)],
        edge,
    )
    L([(-45, -186), (-13, -205), (18, -215), (38, -215)], "#ff9652", 3)
    F([(-48, -180), (-42, -188), (-32, -184), (-40, -164), (-52, -167)], "#fd763c")
    # arms
    F([(43, -192), (53, -198), (64, -171), (84, -152), (78, -145), (49, -160), (36, -185)], skin)
    L([(55, -190), (62, -171), (82, -153)], sun, 3)
    F([(29, -207), (43, -214), (53, -203), (57, -187), (38, -181), (29, -191)], "#ff5835")
    L([(37, -185), (56, -191)], "#f7dfbd", 4)
    F([(77, -154), (88, -151), (89, -145), (81, -140), (74, -147)], ink)
    # head
    F(
        [
            (39, -217),
            (57, -226),
            (76, -232),
            (82, -218),
            (79, -211),
            (83, -207),
            (77, -206),
            (73, -198),
            (59, -203),
            (53, -209),
            (49, -207),
        ],
        skin,
    )
    F(
        [
            (47, -216),
            (50, -233),
            (77, -239),
            (84, -231),
            (81, -220),
            (73, -224),
            (64, -219),
            (61, -212),
            (55, -212),
        ],
        ink,
    )
    L([(67, -221), (84, -216)], ink, 4)
    F(
        [
            (46, -223),
            (41, -235),
            (50, -243),
            (68, -248),
            (81, -244),
            (89, -235),
            (91, -225),
            (70, -228),
            (57, -222),
        ],
        "#fff2cf",
    )
    F([(47, -228), (44, -235), (59, -242), (75, -244), (59, -236)], ink)
    L([(64, -230), (76, -235), (85, -233)], ink, 3)


def across(a, b, t):
    return tuple(p + (q - p) * t for p, q in zip(a, b))


def slope(pts, x):
    """Height of a line of points at x."""
    for a, b in zip(pts, pts[1:]):
        if a[0] <= x <= b[0]:
            return a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])
    return pts[-1][1]


def water(top, light, deep, glints, bottom=900):
    grad(top, bottom, light, deep)
    for _ in range(520):
        x, y = random.uniform(60, W), random.uniform(top + 3, 814)
        line([(x, y), (x + random.uniform(4, 82), y)], random.choice(glints), random.uniform(0.5, 2.4))


def sails(spots, second):
    for x, y, size in spots:
        line([(x, y), (x, y - 111 * size)], "#253745", 2)
        poly(
            [(x - 5, y - 106 * size), (x - 6, y - 12 * size), (x - 48 * size, y - 14 * size)], "#fff0ce"
        )
        poly([(x + 4, y - 80 * size), (x + 5, y - 12 * size), (x + 32 * size, y - 12 * size)], second)
        poly(
            [
                (x - 43 * size, y - 7 * size),
                (x + 49 * size, y - 9 * size),
                (x + 34 * size, y + 1 * size),
                (x - 29 * size, y + 2 * size),
            ],
            "#1b3b48",
        )


def vineyard(crest, foot, rows, soil, leaf, lit, wall):
    """Terraces between two lines of points: dry-stone walls with vines in rows between them."""
    x0, x1 = crest[0][0], crest[-1][0]
    xs = np.linspace(x0, x1, 90)

    def level(t):
        return [(x, slope(crest, x) + (slope(foot, x) - slope(crest, x)) * t) for x in xs]

    poly(level(0) + level(1)[::-1], soil[0])
    for k in range(rows):
        top, low = (k / rows) ** 1.25, ((k + 1) / rows) ** 1.25
        edge = level(low)
        poly(level(top) + edge[::-1], soil[k % len(soil)])
        depth = 3.5 + 8 * low
        lines = max(2, round(1.5 + 3 * low))
        for j in range(lines):
            u = top + (low - top) * (j + 0.55) / (lines + 0.35)
            size = 2.6 + 7.5 * low
            for (x, y), (x2, _) in zip(level(u), level(u)[1:]):
                n = max(1, round((x2 - x) / (size * 1.55)))
                for i in range(n):
                    a = x + (x2 - x) * i / n + random.uniform(-0.12, 0.12) * size
                    b = slope(level(u), a)
                    egg(a, b, size * 0.66, size * random.uniform(0.5, 0.72), leaf)
                    egg(a - size * 0.18, b - size * 0.2, size * 0.38, size * 0.3, lit)
        poly(edge + [(x, y - depth) for x, y in edge][::-1], wall)
        line([(x, y - depth) for x, y in edge], blend(wall, "#ffffff", 0.45), 1.2)
        for x, y in edge[::2]:
            line(
                [(x + random.uniform(-3, 3), y - depth * 0.55), (x + 7, y - depth * 0.5)],
                blend(wall, "#26343a", 0.3),
                1,
            )


def castle(x, y, s):
    """Château de Chillon on its rock, seen across the water."""
    wall, shade, roof, dim = "#f4dcb6", "#c39a7c", "#a9553f", "#7d3b34"

    def body(a, w, h, cut=0.62):
        rect(x + a * s, y - h * s, w * s, h * s, wall)
        rect(x + (a + w * cut) * s, y - h * s, w * (1 - cut) * s, h * s, shade)

    def cone(a, w, h, top):
        poly(
            [
                (x + (a - 4) * s, y - h * s),
                (x + (a + w / 2) * s, y - top * s),
                (x + (a + w + 4) * s, y - h * s),
            ],
            roof,
        )
        poly(
            [
                (x + (a + w * 0.58) * s, y - h * s),
                (x + (a + w / 2) * s, y - top * s),
                (x + (a + w + 4) * s, y - h * s),
            ],
            dim,
        )

    def ridgeroof(a, w, h, top):
        poly(
            [
                (x + (a - 4) * s, y - h * s),
                (x + (a + 12) * s, y - top * s),
                (x + (a + w - 12) * s, y - top * s),
                (x + (a + w + 4) * s, y - h * s),
            ],
            roof,
        )
        poly(
            [
                (x + (a + w * 0.7) * s, y - h * s),
                (x + (a + w * 0.72) * s, y - top * s),
                (x + (a + w - 12) * s, y - top * s),
                (x + (a + w + 4) * s, y - h * s),
            ],
            dim,
        )

    poly(
        [
            (x - 26 * s, y + 9 * s),
            (x - 12 * s, y - 13 * s),
            (x + 120 * s, y - 18 * s),
            (x + 282 * s, y - 12 * s),
            (x + 300 * s, y + 9 * s),
        ],
        "#3c5560",
    )
    body(112, 46, 176)
    cone(112, 46, 176, 226)
    body(0, 262, 62, 0.7)
    body(18, 92, 98)
    ridgeroof(18, 92, 98, 132)
    body(150, 100, 92)
    ridgeroof(150, 100, 92, 124)
    for a, w, h, top in [(-8, 34, 88, 136), (84, 32, 82, 128), (164, 32, 82, 126), (236, 34, 90, 138)]:
        body(a, w, h)
        cone(a, w, h, top)
    for a in range(12, 252, 21):
        rect(x + a * s, y - 46 * s, 3.4 * s, 10 * s, "#54606a")
    for a, h in [(128, 158), (128, 134), (40, 84), (64, 84), (182, 80), (212, 80)]:
        rect(x + a * s, y - h * s, 5 * s, 9 * s, "#54606a")


def village(x, y, s, church=True):
    """A handful of steep-roofed houses round a white church."""
    for i in range(11):
        a, w, h = x + i * 21 * s, random.uniform(17, 26) * s, random.uniform(13, 24) * s
        rect(a, y - h, w, h, random.choice(["#fbe9c9", "#f0d3a8", "#ead9c0"]))
        rect(a + w * 0.62, y - h, w * 0.38, h, "#b99c80")
        poly(
            [(a - 3 * s, y - h), (a + w * 0.5, y - h - 15 * s), (a + w + 3 * s, y - h)],
            random.choice(["#b2583f", "#8f4838", "#c26d4b"]),
        )
        rect(a + w * 0.25, y - h * 0.62, 3.2 * s, 5 * s, "#46616c")
    if church:
        a = x + 96 * s
        rect(a, y - 44 * s, 56 * s, 44 * s, "#fff3da")
        poly(
            [
                (a - 3 * s, y - 44 * s),
                (a + 8 * s, y - 66 * s),
                (a + 50 * s, y - 66 * s),
                (a + 60 * s, y - 44 * s),
            ],
            "#8f4838",
        )
        rect(a - 19 * s, y - 78 * s, 21 * s, 78 * s, "#fff3da")
        rect(a - 7 * s, y - 78 * s, 9 * s, 78 * s, "#d5b795")
        poly([(a - 22 * s, y - 78 * s), (a - 8.5 * s, y - 132 * s), (a + 5 * s, y - 78 * s)], "#5b6d72")
        disc(a - 9 * s, y - 67 * s, 5 * s, "#46616c")


def road(pts, wide=(2.5, 12), paint="#ead6ad", edge=None):
    for shade, drop in ((edge, 0.62), (paint, 0)):
        for i, (a, b) in enumerate(zip(pts, pts[1:]) if shade else ()):
            w = wide[0] + (wide[1] - wide[0]) * i / len(pts)
            line([(a[0], a[1] + w * drop), (b[0], b[1] + w * drop)], shade, w)
            disc(b[0], b[1] + w * drop, w * 0.48, shade)


def geneva():
    ridge(
        [
            (0, 330),
            (170, 262),
            (330, 345),
            (470, 300),
            (640, 398),
            (760, 352),
            (880, 402),
            (985, 268),
            (1012, 300),
            (1040, 238),
            (1068, 285),
            (1100, 222),
            (1132, 276),
            (1168, 214),
            (1204, 268),
            (1240, 232),
            (1290, 330),
            (1420, 292),
            (1600, 372),
        ],
        "#7c80ab",
        "#b39fbd",
        "#fff0df",
        12,
    )
    ridge(
        [(0, 470), (300, 420), (560, 500), (820, 452), (1040, 508), (1290, 452), (1600, 486)],
        "#575f8d",
        "#8d82a3",
        rough=11,
    )
    poly([(0, 548), (520, 536), (980, 552), (1600, 538), (1600, 580), (0, 580)], "#3e5475")
    water(566, "#f4b9a1", "#3b6a94", ["#ffe0bd", "#5f7fa8", "#f0a48c", "#ffd0ad"])
    castle(1092, 616, 1.02)
    for i in range(16):
        y = 632 + i * 7
        w = 270 * (1 - i / 22)
        line(
            [(1232 - w * random.uniform(0.35, 0.55), y), (1232 + w * random.uniform(0.35, 0.55), y)],
            "#c98f86" if i % 2 else "#e8bd9f",
            1.7,
        )
    sails([(842, 676, 0.72), (742, 612, 0.4)], "#e06a4c")
    vineyard(
        [(0, 330), (180, 402), (390, 520), (560, 640), (690, 742)],
        [(0, 742), (300, 748), (690, 800)],
        8,
        ["#a9a057", "#97964f"],
        "#4f7340",
        "#9db35a",
        "#d8c3a0",
    )


def biel():
    ridge(
        [
            (0, 430),
            (300, 392),
            (470, 400),
            (590, 352),
            (680, 392),
            (790, 340),
            (880, 386),
            (960, 356),
            (1050, 398),
            (1190, 330),
            (1290, 380),
            (1390, 346),
            (1480, 392),
            (1600, 362),
        ],
        "#9dbccb",
        "#c3d5d8",
        "#fffaf0",
        9,
    )
    poly([(0, 452), (1600, 446), (1600, 580), (0, 580)], "#b9d3cc")
    poly(curve((420, 505), (780, 452), (1200, 498), (1600, 446)) + [(1600, 580), (420, 580)], "#7fae8f")
    poly(curve((420, 540), (860, 506), (1240, 536), (1600, 500)) + [(1600, 580), (420, 580)], "#5b9479")
    water(562, "#a9ddd0", "#1d7f86", ["#f2f4d8", "#3a8f92", "#c5ebd9", "#7cc4bb"])
    # St. Peter's Island and the low spit that joins it to Erlach
    poly(
        [
            (960, 610),
            (1070, 598),
            (1150, 574),
            (1250, 568),
            (1350, 588),
            (1450, 600),
            (1600, 603),
            (1600, 614),
            (960, 614),
        ],
        "#3d7a5a",
    )
    for x in range(1062, 1392, 9):
        pine(
            x + random.uniform(-3, 3),
            606 - 26 * m.sin((x - 1050) / 350 * m.pi),
            random.uniform(22, 44),
            random.choice(["#2f6a50", "#46835d", "#5f9a63"]),
        )
    rect(1204, 575, 46, 17, "#fff1d4")
    poly([(1199, 575), (1212, 560), (1243, 560), (1255, 575)], "#a9553f")
    sails([(1190, 690, 0.95), (770, 646, 0.6), (1420, 652, 0.55)], "#e0a23f")
    vineyard(
        [(0, 300), (190, 352), (400, 462), (560, 590), (700, 738)],
        [(0, 746), (300, 750), (700, 800)],
        9,
        ["#8fb25c", "#7ea553"],
        "#3f7a45",
        "#b7d06a",
        "#e6d9b8",
    )
    village(262, 640, 1.18)


def chasseral():
    # The Alps above a sea of fog
    ridge(
        [
            (0, 430),
            (300, 420),
            (430, 352),
            (512, 404),
            (600, 330),
            (690, 396),
            (770, 344),
            (850, 402),
            (930, 360),
            (1040, 420),
            (1600, 470),
        ],
        "#8fb0c8",
        "#bfd2db",
        "#fffaf0",
        11,
    )
    poly(curve((0, 474), (420, 452), (700, 486), (1600, 462)) + [(1600, 700), (0, 700)], "#eef2ea")
    for i in range(46):
        x, y, w = random.uniform(150, 1100), random.uniform(484, 604), random.uniform(60, 260)
        line(
            [(x, y), (x + w, y - 1)],
            random.choice(["#ffffff", "#dbe6e6", "#cfdfe2"]),
            random.uniform(1.5, 5),
        )
    crest = curve((520, 640), (820, 470), (930, 286), (1130, 268)) + curve(
        (1130, 268), (1290, 250), (1440, 300), (1600, 268)
    )
    poly(crest + [(1600, H), (520, H)], "#8fae6b")
    band = [(x, y + 24 + 9 * m.sin(x / 23)) for x, y in crest if x > 905]
    poly([(x, y + 5) for x, y in crest if x > 905] + [(x, y + 26) for x, y in band][::-1], "#d9d2bb")
    for x, y in band[::2]:
        line([(x, y - 10), (x + random.uniform(-5, 7), y + random.uniform(4, 25))], "#aaa893", 1.6)
    # The transmitter on the crest
    x, y = 1158, 272
    poly([(x - 8, y), (x - 4.5, y - 124), (x + 4.5, y - 124), (x + 8, y)], "#f5f0e2")
    poly([(x + 1, y), (x + 1, y - 124), (x + 4.5, y - 124), (x + 8, y)], "#b7bdb8")
    for h, w in [(56, 15), (72, 13), (88, 12), (104, 10)]:
        rect(x - w, y - h, 2 * w, 5, "#e8e3d2")
        rect(x + 2, y - h, w - 2, 5, "#9aa5a3")
    for k in range(6):
        rect(x - 2, y - 124 - 9 * (k + 1), 4, 9, "#d8432f" if k % 2 == 0 else "#fbf3df")
    rect(x + 26, y - 13, 54, 16, "#f3e3c2")
    poly([(x + 21, y - 13), (x + 32, y - 25), (x + 74, y - 25), (x + 85, y - 13)], "#8f4838")
    poly(curve((560, 640), (900, 560), (1200, 420), (1600, 470)) + [(1600, H), (560, H)], "#a9c077")
    poly(curve((470, 700), (840, 610), (1230, 560), (1600, 640)) + [(1600, H), (470, H)], "#7fa562")
    poly(curve((520, 770), (900, 700), (1300, 700), (1600, 730)) + [(1600, H), (520, H)], "#c6c877")
    # Dry-stone walls over the pastures
    for a, b, c, d in [
        ((948, 378), (1060, 430), (1200, 440), (1390, 372)),
        ((720, 584), (960, 545), (1200, 500), (1590, 552)),
        ((610, 706), (900, 646), (1250, 640), (1590, 690)),
    ]:
        w = curve(a, b, c, d, 90)
        line([(p, q + 2.4) for p, q in w], "#7f8b72", 4.4)
        line(w, "#ece6d1", 3)
    for x, y, h in [
        (1002, 420, 34),
        (1030, 428, 44),
        (1238, 404, 40),
        (1262, 400, 30),
        (1340, 432, 52),
        (1490, 404, 46),
        (900, 520, 52),
        (930, 528, 66),
        (1110, 512, 46),
        (1420, 520, 72),
        (1448, 526, 56),
        (770, 640, 76),
        (1296, 620, 84),
        (1330, 628, 62),
        (1012, 640, 58),
    ]:
        pine(x, y, h, "#33624f", "#5c8a5c")
    road(
        curve((1190, 286), (1360, 350), (1000, 372), (1090, 430), 40)
        + curve((1090, 430), (1220, 500), (1560, 470), (1330, 560), 40)
        + curve((1330, 560), (1080, 640), (720, 650), (1060, 840), 50),
        (2.2, 15),
        "#f2e2bd",
        "#6f8a57",
    )


def tremola():
    ridge(
        [(0, 420), (210, 210), (380, 330), (520, 226), (660, 372), (800, 300), (930, 392), (1600, 420)],
        "#7f93a8",
        "#a9b6bd",
        "#fff3e2",
        20,
    )
    # The slope that carries the road
    ridge(
        [(560, 640), (760, 470), (930, 300), (1080, 196), (1230, 128), (1400, 226), (1600, 190)],
        "#5f7d78",
        "#87a092",
        "#f6ecdb",
        17,
    )
    poly(
        curve((520, 700), (820, 560), (900, 300), (1210, 208))
        + curve((1210, 208), (1360, 250), (1480, 300), (1600, 292))
        + [(1600, H), (520, H)],
        "#7f9a7c",
    )
    for _ in range(330):
        x, y = random.uniform(760, 1600), random.uniform(240, 770)
        if y < slope(curve((520, 700), (820, 560), (900, 300), (1210, 208)) + [(1600, 292)], x) + 14:
            continue
        r = random.uniform(2, 9)
        poly(
            [(x - r, y), (x - r * 0.4, y - r * 0.9), (x + r * 0.7, y - r * 0.6), (x + r, y)],
            random.choice(["#a7b09c", "#66816f", "#b9bba6", "#577267"]),
        )
    # Hairpins, one above the other
    pts, y = [(742, 806)], 742
    for k in range(13):
        u = k / 12
        step = 62 * (1 - u) + 17 * u
        x, out, r = (1010 + 118 * u, -1, step * 0.27) if k % 2 else (1420 - 128 * u, 1, step * 0.27)
        a = (x, y + r)
        pts += [across(pts[-1], a, q) for q in np.linspace(0.06, 0.94, 14)]
        pts += [(x + out * 1.7 * r * m.sin(q), y + r * m.cos(q)) for q in np.linspace(0, m.pi, 16)]
        y -= step
    pts += curve(pts[-1], (pts[-1][0] - 60, pts[-1][1] - 8), (1330, 232), (1366, 226), 20)
    road(pts[::-1], (3.2, 13), "#f0dfc0", "#4e645f")
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        w = 13 - 9.5 * i / len(pts)
        if i % 2 == 0 and w > 5:
            line([across(a, b, 0.3), across(a, b, 0.6)], "#c5b495", w * 0.5)
    for x, y, h in [
        (700, 700, 70),
        (742, 684, 92),
        (800, 712, 64),
        (850, 690, 80),
        (905, 716, 56),
        (640, 716, 84),
        (1500, 700, 74),
        (1462, 730, 60),
    ]:
        pine(x, y, h, "#2f5a56", "#5f8a6b")


def scheidegg():
    ridge(
        [(0, 430), (210, 300), (360, 392), (520, 330), (700, 430), (1600, 420)],
        "#6f9fb0",
        "#9fc1c4",
        "#fff7e4",
        16,
    )
    # The north wall of the Wetterhorn
    top = [
        (600, 474),
        (690, 372),
        (742, 330),
        (806, 226),
        (846, 188),
        (900, 128),
        (948, 96),
        (990, 122),
        (1032, 168),
        (1076, 152),
        (1118, 176),
        (1164, 214),
        (1214, 198),
        (1268, 238),
        (1330, 292),
        (1408, 330),
        (1500, 402),
        (1600, 440),
    ]
    poly(top + [(1600, 640), (600, 640)], "#3f6377")
    poly(
        [
            (948, 96),
            (990, 122),
            (1032, 168),
            (1010, 300),
            (1042, 430),
            (1000, 560),
            (900, 560),
            (872, 430),
            (922, 300),
        ],
        "#527a8a",
    )
    poly(
        [(1076, 152), (1118, 176), (1164, 214), (1150, 330), (1190, 470), (1110, 470), (1084, 320)],
        "#4b7283",
    )
    for x, _ in [(q, 0) for q in range(640, 1500, 11)]:
        y = slope(top, x)
        k = random.uniform(30, 190)
        line(
            [(x, y + random.uniform(24, 60)), (x + random.uniform(-10, 14), y + 40 + k)],
            random.choice(["#2e4f62", "#5d8595", "#35586b", "#6d94a0"]),
            random.uniform(1.2, 3.4),
        )
    snow = [(q, slope(top, q)) for q in range(806, 1300, 7)]
    poly(
        snow + [(x, y + 16 + 24 * abs(m.sin(x / 31)) + random.uniform(0, 20)) for x, y in snow][::-1],
        "#fdf6e6",
    )
    poly(
        [
            (1012, 196),
            (1052, 186),
            (1104, 198),
            (1136, 232),
            (1122, 262),
            (1100, 252),
            (1086, 292),
            (1070, 268),
            (1050, 322),
            (1036, 276),
            (1016, 258),
        ],
        "#e4eeea",
    )
    for x, y in [(1022, 262), (1044, 290), (1062, 252), (1084, 272), (1108, 240)]:
        line([(x, y - 40), (x + 3, y - 6)], "#b9d0d3", 2)
    poly(curve((420, 560), (760, 470), (1000, 520), (1600, 452)) + [(1600, H), (420, H)], "#4f8a63")
    poly(curve((420, 610), (800, 540), (1200, 590), (1600, 520)) + [(1600, H), (420, H)], "#7fb069")
    poly(curve((420, 700), (820, 610), (1180, 690), (1600, 612)) + [(1600, H), (420, H)], "#a4c56e")
    for x, y, h in [
        (640, 560, 60),
        (668, 566, 84),
        (704, 556, 66),
        (742, 552, 90),
        (1290, 560, 74),
        (1322, 552, 96),
        (1360, 556, 70),
        (1400, 546, 88),
        (1448, 540, 76),
        (846, 552, 50),
        (872, 556, 62),
    ]:
        pine(x, y, h, "#285a50", "#4f8a63")
    pts = (
        curve((1392, 498), (1210, 520), (1010, 512), (1050, 562), 40)
        + curve((1050, 562), (1100, 612), (1500, 580), (1400, 650), 40)
        + curve((1400, 650), (1290, 720), (860, 690), (700, 790), 50)
    )
    road(pts, (2.6, 17), "#efe0bd", "#5c8f55")
    # The yellow post bus
    x, y = 1186, 604
    rect(x, y - 25, 72, 21, "#ffc928")
    rect(x, y - 9, 72, 4, "#d8432f")
    rect(x + 4, y - 22, 58, 8, "#28505f")
    rect(x + 64, y - 22, 7, 11, "#28505f")
    for a in (14, 57):
        disc(x + a, y - 3, 5, "#1b3340")
    for x, y, s in [(880, 640, 1.0), (948, 654, 0.8)]:
        rect(x, y - 22 * s, 42 * s, 22 * s, "#8a5a3a")
        rect(x + 27 * s, y - 22 * s, 15 * s, 22 * s, "#603c2c")
        poly([(x - 7 * s, y - 21 * s), (x + 20 * s, y - 40 * s), (x + 49 * s, y - 21 * s)], "#5a4038")
        rect(x + 8 * s, y - 14 * s, 6 * s, 6 * s, "#ffe9b0")


def cinder(x, y, wide, high, rim, base, lit, glow):
    """A volcano of loose cinder with a notch in its rim, lit from the left."""
    left, right, top = x - rim * wide, x + rim * wide, y - high
    flank = curve(
        (x - wide, y), (x - wide * 0.62, y - high * 0.12), (left - wide * 0.1, top + 6), (left, top), 24
    )
    lee = curve(
        (right, top + 10),
        (right + wide * 0.1, top + 16),
        (x + wide * 0.62, y - high * 0.12),
        (x + wide, y),
        24,
    )
    bowl = curve(
        (left, top),
        (left + rim * wide * 0.7, top + high * 0.2),
        (x, top + high * 0.24),
        (right, top + 10),
        16,
    )
    poly(flank + bowl + lee, base)
    poly(flank + bowl[:7] + [(x - wide * 0.08, y - high * 0.42), (x - wide * 0.22, y)], lit)
    poly(
        flank[8:] + bowl[:4] + [(x - wide * 0.24, y - high * 0.55), (x - wide * 0.52, y - high * 0.16)], glow
    )
    poly(bowl + [(x + rim * wide * 0.3, top + 4)], blend(base, "#201a20", 0.35))
    for i in range(15):
        a = random.uniform(-0.9, 0.9)
        t, u = random.uniform(0.2, 0.45), random.uniform(0.6, 0.94)
        inner, outer = x + a * rim * wide, x + a * wide * 0.92
        line(
            [
                (inner + (outer - inner) * t, top + high * (t + 0.06)),
                (inner + (outer - inner) * u, top + high * u),
            ],
            blend(lit if a < 0 else base, "#201a20", 0.22),
            random.uniform(1.2, 2.6),
        )


def datepalm(x, y, h, c, light=None, trunk=None):
    lean = random.uniform(-0.06, 0.06) * h
    poly(
        [
            (x - h * 0.022, y),
            (x + lean - h * 0.013, y - h),
            (x + lean + h * 0.013, y - h),
            (x + h * 0.022, y),
        ],
        trunk or c,
    )
    x, y = x + lean, y - h
    for i in (0, 12, 1, 11, 2, 10, 3, 9, 4, 8, 5, 7, 6):
        a = m.pi * (1.13 - 1.26 * i / 12) + random.uniform(-0.05, 0.05)
        r = h * random.uniform(0.36, 0.44)
        tip = (x + r * m.cos(a), y - r * 0.8 * m.sin(a) + r * 0.36)
        bow = (x + r * 0.5 * m.cos(a), y - r * 1.05 * m.sin(a) - r * 0.08)
        spine = [across(across((x, y), bow, t), across(bow, tip, t), t) for t in np.linspace(0, 1, 13)]
        # Leaflets hang from the spine like the teeth of a comb.
        comb = []
        for k, ((x0, y0), (x1, y1)) in enumerate(zip(spine, spine[1:])):
            drop = h * 0.085 * m.sin(m.pi * (0.1 + 0.85 * (k + 1) / 12)) ** 0.7
            comb += [(x1 + (x1 - x) * 0.05, y1 + drop), (x1, y1 + drop * 0.35)]
        poly(spine + comb[::-1], light if light and m.cos(a) < 0.3 and i % 2 else c)
        line(spine, blend(light or c, "#ffffff", 0.12) if light else c, h * 0.006)


def cubes(x, y, s, count):
    """White flat-roofed houses with green shutters, and the church that looks over them."""
    for i in range(count):
        a, w, h = x + i * 31 * s, random.uniform(26, 38) * s, random.choice([13, 14, 15, 23]) * s
        b = y + random.uniform(-3, 3) * s
        rect(a, b - h, w, h, "#fffaf0")
        rect(a + w * 0.62, b - h, w * 0.38, h, "#cfc4c1")
        rect(a, b - h - 1.6 * s, w, 1.8 * s, "#ffffff")
        for k in (0.12, 0.38, 0.72):
            rect(a + w * k, b - h * 0.62, 3.6 * s, 5.4 * s, "#2f7355")
        rect(a + w * 0.2, b - h - 6 * s, 3 * s, 6 * s, "#ffffff")
        disc(a + w * 0.2 + 1.5 * s, b - h - 6.5 * s, 2.4 * s, "#ffffff")
    a = x + (count * 0.42) * 31 * s
    rect(a, y - 34 * s, 30 * s, 34 * s, "#fffaf0")
    rect(a + 19 * s, y - 34 * s, 11 * s, 34 * s, "#cfc4c1")
    rect(a - 2 * s, y - 62 * s, 14 * s, 62 * s, "#fffaf0")
    rect(a + 7 * s, y - 62 * s, 5 * s, 62 * s, "#cfc4c1")
    rect(a + 1 * s, y - 56 * s, 5 * s, 9 * s, "#4b4347")
    poly([(a - 4 * s, y - 62 * s), (a + 5 * s, y - 73 * s), (a + 14 * s, y - 62 * s)], "#4b4347")


def timanfaya():
    grad(560, 740, "#5fa9bd", "#1f6f92")
    poly([(0, 566), (1010, 566), (1120, 604), (960, 660), (0, 700)], "#b98a66")
    for x, wide, high, rim, tones in [
        (1130, 250, 150, 0.24, ("#9a6a6a", "#c08a78", "#dba98c")),
        (330, 330, 238, 0.2, ("#83454a", "#b65a45", "#e0835a")),
        (905, 330, 214, 0.27, ("#a14f3f", "#cf6a43", "#f29a62")),
        (560, 250, 142, 0.34, ("#5b3b48", "#83505a", "#a96c66")),
        (60, 250, 168, 0.3, ("#a55f43", "#d58a52", "#f3b978")),
        (735, 150, 84, 0.36, ("#6d3f45", "#9c5548", "#c8784f")),
    ]:
        cinder(x, 574, wide, high, rim, *tones)
    for _ in range(170):
        x, y = random.uniform(1080, W), random.uniform(572, 690)
        line([(x, y), (x + random.uniform(6, 70), y)], random.choice(["#d9eee2", "#2f86a3", "#8fcbd0"]), 1.4)
    sails([(1395, 640, 0.62), (1210, 604, 0.36)], "#e0603f")
    # The lava reached the sea, and lies there as it cooled
    edge = [(0, 612)]
    while edge[-1][0] < 1180:
        x = edge[-1][0] + random.uniform(9, 26)
        edge.append((x, 606 + 0.04 * x + random.uniform(-9, 7)))
    poly(edge + [(1330, 700), (1600, 716), (1600, H), (0, H)], "#3d3038")
    for _ in range(900):
        x = random.uniform(0, W)
        y = random.uniform(max(630, 0.04 * x + 622), 806)
        w = random.uniform(5, 22) * (0.4 + (y - 600) / 170)
        tone = random.choice(["#2b2229", "#57444b", "#4a3a42", "#6b5452", "#332830"])
        poly(
            [(x - w, y), (x - w * 0.3, y - w * 0.42), (x + w * 0.5, y - w * 0.34), (x + w, y + w * 0.06)],
            tone,
        )
    # Vines in their pits, each behind half a ring of stones
    for row in range(6):
        y = 668 + row * 23 + row * row * 1.4
        k = 0.6 + row * 0.17
        for i in range(12):
            x = 26 + (i + 0.5 * (row % 2)) * 62 * k
            if x > 700 - row * 22:
                break
            egg(x, y, 23 * k, 9.5 * k, "#8a6d66")
            egg(x, y + 3.2 * k, 21 * k, 7.6 * k, "#221b22")
            egg(x, y + 0.6 * k, 11 * k, 5.6 * k, "#5f9a43")
            egg(x - 3 * k, y - 1 * k, 6.5 * k, 3.4 * k, "#a5cf5a")
    cubes(1085, 690, 1.35, 11)
    for x, y, h in [(1062, 700, 92), (1180, 694, 74), (1328, 692, 98), (1424, 696, 80), (1500, 700, 104)]:
        datepalm(x, y, h, "#2f6a4a", "#6fa652", "#7a5a48")
    pts = curve((1080, 640), (840, 640), (760, 672), (930, 700)) + curve(
        (930, 700), (1130, 732), (1080, 770), (900, 792)
    )
    road(pts, (3, 16), "#ead6ad", "#241c23")


def classic(theme):
    night, lake, green, alpine = (theme == k for k in ("aurora", "zurich", "buchenegg", "alpine"))
    if alpine:
        pc = [
            (0, 505),
            (420, 200),
            (578, 383),
            (812, 255),
            (907, 328),
            (1220, 63),
            (1402, 292),
            (1600, 150),
        ]
    else:
        pc = [
            (0, 456),
            (220, 278),
            (371, 370),
            (458, 321),
            (609, 427),
            (794, 298),
            (896, 372),
            (1001, 330),
            (1156, 414),
            (1334, 230),
            (1444, 333),
            (1522, 244),
            (1600, 294),
        ]
    if green:
        pc = [(x, y + 109) for x, y in pc]
    ridge(
        pc,
        "#25426c" if night else "#5e94af" if not green else "#999779",
        "#475784" if night else "#94bdc7" if not green else "#cdab82",
        "#a7acce" if night else "#fff2d9",
        25 if alpine else 16,
    )
    ridge(
        [
            (0, 382),
            (322, 362),
            (524, 466),
            (856, 536),
            (1070, 464),
            (1168, 486),
            (1405, 404),
            (1600, 361),
        ],
        "#112e4b" if night else "#40778b" if not green else "#648169",
        "#235675" if night else "#6d9393" if not green else "#97aa68",
        rough=13,
    )
    if lake:
        town(605, 561, 1.05)
        town(888, 560, 1.42, True)
        town(1290, 567, 0.82)
        rect(0, 557, W, 12, "#314f59")
    if lake or night:
        grad(568, 900, "#5f68a0" if night else "#70bbb9", "#162751" if night else "#17758b")
        for i in range(520):
            x = random.uniform(60, W)
            y = random.uniform(570, 814)
            c = (
                random.choice(["#e6dfc4", "#337788", "#aad4c4", "#87cdca"])
                if lake
                else random.choice(["#7490b3", "#34908f", "#8db5cc"])
            )
            line([(x, y), (x + random.uniform(4, 82), y)], c, random.uniform(0.5, 2.4))
        for x, y, size in [(1259, 682, 1.1), (1440, 623, 0.58), (516, 644, 0.8), (737, 609, 0.37)]:
            line([(x, y), (x, y - 111 * size)], "#253745", 2)
            poly(
                [(x - 5, y - 106 * size), (x - 6, y - 12 * size), (x - 48 * size, y - 14 * size)],
                "#fff0ce",
            )
            poly(
                [(x + 4, y - 80 * size), (x + 5, y - 12 * size), (x + 32 * size, y - 12 * size)],
                "#d26744" if lake else "#91e3df",
            )
            poly(
                [
                    (x - 43 * size, y - 7 * size),
                    (x + 49 * size, y - 9 * size),
                    (x + 34 * size, y + 1 * size),
                    (x - 29 * size, y + 2 * size),
                ],
                "#1b3b48",
            )
    else:
        for j, c in enumerate(
            ["#689779", "#9eac68", "#457e57", "#d2b462"]
            if green
            else ["#376687", "#518698", "#28586a", "#799a80"]
        ):
            a = 400 + j * 84
            pts = (
                curve((0, a), (700, a + 280), (900, a - 120), (1600, a + 129))
                if j % 2 == 0
                else curve((0, a + 260), (980, a + 40), (902, a + 330), (1600, a - 135))
            )
            poly(pts + [(1600, H), (0, H)], c)
            for x, y in pts:
                if random.random() > 0.72:
                    pine(x, y + 4, random.randrange(26, 85), c)
        pts = curve((1570, 512), (920, 529), (1040, 623), (1350, 614)) + curve(
            (1350, 614), (1710, 612), (1610, 715), (992, 769)
        )
        for a in range(len(pts) - 1):
            line([pts[a], pts[a + 1]], "#ead6ad", 3 + a / 7)
        if green:
            town(695, 590, 0.72, True)


BACKDROPS = {
    "leman": (geneva, ("#7fa3d4", "#ffd6b4", "#fff2d4")),
    "bielersee": (biel, ("#8fcbd6", "#fdf2cf", "#fff6d8")),
    "chasseral": (chasseral, ("#5fb0dc", "#fdf4d6", "#fff3c9")),
    "tremola": (tremola, ("#7aa3c4", "#f9dcba", "#fff0cf")),
    "scheidegg": (scheidegg, ("#4a9fb8", "#e6f0dc", "#fff5cc")),
    "lanzarote": (timanfaya, ("#5cabd0", "#ffe4bd", "#fff3cf")),
}


# Where the sun or moon stands, and how large it is
SUNS = {
    "aurora": (1080, 170, 54),
    "leman": (735, 246, 66),
    "bielersee": (1130, 214, 84),
    "chasseral": (760, 214, 74),
    "tremola": (720, 222, 70),
    "scheidegg": (560, 206, 70),
    "lanzarote": (690, 226, 78),
}


def poster(theme):
    global img, draw
    random.seed(123 + len(theme))
    img = Image.new("RGB", (W * S, H * S))
    draw = ImageDraw.Draw(img)
    night = theme == "aurora"
    alpine = theme == "alpine"
    backdrop, new = BACKDROPS.get(theme, (None, None))
    sky, glow, sun = (
        new
        or {
            "zurich": ("#80cadd", "#ffdeb4", "#fff1c9"),
            "buchenegg": ("#fac48b", "#fff0bc", "#ffecba"),
            "alpine": ("#4a96c6", "#cbe4ea", "#fff5cc"),
            "aurora": ("#100f3a", "#9b7fa7", "#f6ecff"),
        }[theme]
    )
    grad(0, 615, sky, glow)
    if night:
        for i in range(620):
            disc(
                random.randrange(W),
                random.randrange(570),
                random.uniform(0.25, 1.8),
                random.choice(["#999dc0", "#dad8d0", "#918fc4"]),
            )
        for i in range(3):
            for x in range(0, W, 2):
                u = x / 180 + i * 1.53
                z = 145 + 65 * i + 78 * m.sin(u) + 25 * m.sin(u * 2.6) - x * 0.03
                for j in range(50):
                    v = j / 50
                    c = blend(
                        blend(sky, glow, max(0, (z - 3 * j) / 615)),
                        ["#65ffd8", "#41e0b6", "#b490ff"][i],
                        (0.6 + 0.25 * m.cos(u * 4)) * (1 - v) ** 2,
                    )
                    line([(x, z - 3 * j), (x + 1, z - 3 * j - 3)], c, 2.8)
    disc(*SUNS.get(theme, (1080, 204, 102)), sun)
    if not night:
        for x, y, w in [
            (370, 156, 320),
            (660, 224, 215),
            (1200, 249, 435),
            (580, 138, 163),
            (1450, 130, 112),
            (59, 290, 510),
            (903, 87, 190),
        ]:
            poly(
                [
                    (x - w * 0.6, y + 7),
                    (x - w * 0.1, y - 8),
                    (x + w * 0.03, y - 15),
                    (x + w * 0.12, y - 13),
                    (x + w * 0.17, y - 7),
                    (x + w * 0.28, y - 4),
                    (x + w * 0.61, y + 4),
                    (x + w * 0.04, y + 3),
                ],
                "#ffebc9" if not alpine else "#e1eced",
            )
            line([(x - w * 0.25, y + 15), (x + w * 0.3, y + 14)], "#ffebd1", 1.8)
    if backdrop:
        backdrop()
    else:
        classic(theme)
    for i in range(9):
        x = random.randint(457, 924)
        y = random.randint(126, 272)
        w = random.randrange(9, 21)
        line(
            [(x - w, y - 4), (x - 4, y - 2), (x, y + 2), (x + 6, y - 3), (x + w, y - 7)],
            "#f6eff2" if night else "#285267",
            1.9,
        )
    # foreground
    dark = "#102c3a" if not night else "#0c1431"
    pineC = "#185154" if not night else "#112345"
    vines = theme in ("leman", "bielersee")
    dry = theme == "lanzarote"
    for x in (
        []
        if dry
        else list(range(1490, 1670, 24)) if vines else list(range(-30, 520, 18)) + list(range(1490, 1670, 24))
    ):
        pine(
            x,
            805 + random.randrange(-5, 25),
            random.randrange(130, 404) + abs(x - 940) * 0.14,
            pineC,
            "#417361" if not night else None,
        )
    for x, h in [
        (4, 840),
        (123, 710),
        (204, 394),
        (282, 645),
        (363, 429),
        (504, 343),
        (604, 194),
        (1558, 490),
        (1495, 280),
        (1610, 696),
    ][10 if dry else 7 if vines else 0 :]:
        pine(x, 848, h, dark, "#17464c" if not night else None)
    if dry:
        for x, h in [(-6, 560), (96, 420), (1572, 470), (1496, 300)]:
            datepalm(x, 860, h, dark, "#1f5450")
    poly(
        [
            (0, 693),
            (383, 752),
            (535, 760),
            (730, 800),
            (1110, 799),
            (1347, 790),
            (1600, 763),
            (1600, H),
            (0, H),
        ],
        "#102c33" if not night else "#101733",
    )
    for i in range(150):
        x = random.randrange(W)
        y = 810 + min(x, 880) / 28
        if dry:
            # Low shrubs, and now and then the columns of a cactus
            r = random.randrange(8, 26)
            for k in range(9):
                a = m.pi * (k + 0.5) / 9
                line([(x, y - 18), (x + r * m.cos(a), y - 24 - r * m.sin(a))], dark, 3.4)
            if i % 13 == 0:
                for k in range(-3, 4):
                    line([(x + k * 7, y), (x + k * 9, y - random.uniform(52, 96))], dark, 6.5)
        else:
            pine(x, y, random.randrange(25, 80), dark)
    poly(
        [(0, 724), (690, 803), (1600, 838), (1600, 970), (0, 970)], "#41515a" if not night else "#282542"
    )
    line([(0, 739), (690, 810), (1600, 843)], "#fae3ac", 4)
    poly([(410, 845), (935, 902), (1537, 945), (827, 921)], "#dbc393" if not night else "#7586b1")
    for x in [1200, 1400, 685]:
        y = 810 + (x - 690) * 0.04
        rect(x, y - 68, 10, 66, "#f3ddbc")
        rect(x, y - 59, 10, 19, dark)
        rect(x + 1, y - 55, 6, 4, "#ec593d")
    thumb = img.crop((S * 250, S * 60, S * 1510, S * 792)).resize((720, 408), Image.Resampling.LANCZOS)
    thumb.save(DEST / (theme + "-small.webp"), quality=92)
    egg(891, 883, 214, 9, "#203645")
    rider(938, 883, 1.38)
    img = img.resize((W, H), Image.Resampling.LANCZOS)
    a = np.asarray(img).astype(np.int16)
    noise = np.random.default_rng(371).normal(0, 3.75, (H, W, 1))
    img = Image.fromarray(np.clip(a + noise, 0, 255).astype(np.uint8))
    img.save(DEST / (theme + ".webp"), quality=88)


if __name__ == "__main__":
    themes = [
        "zurich",
        "leman",
        "bielersee",
        "buchenegg",
        "chasseral",
        "scheidegg",
        "tremola",
        "alpine",
        "lanzarote",
        "aurora",
    ]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("course", nargs="*", help="draw only these, for example leman")
    parser.add_argument("--to", type=Path, default=DEST, help="folder for the pictures")
    args = parser.parse_args()
    DEST = args.to
    DEST.mkdir(parents=True, exist_ok=True)
    for theme in args.course or themes:
        poster(theme)
