"""Draw the four original travel posters. Run with Python, Pillow and NumPy."""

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


def poster(theme):
    global img, draw
    random.seed(123 + len(theme))
    img = Image.new("RGB", (W * S, H * S))
    draw = ImageDraw.Draw(img)
    night = theme == "aurora"
    lake = theme == "zurich"
    green = theme == "buchenegg"
    alpine = theme == "alpine"
    sky, glow, sun = {
        "zurich": ("#80cadd", "#ffdeb4", "#fff1c9"),
        "buchenegg": ("#fac48b", "#fff0bc", "#ffecba"),
        "alpine": ("#4a96c6", "#cbe4ea", "#fff5cc"),
        "aurora": ("#100f3a", "#9b7fa7", "#f6ecff"),
    }[theme]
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
    disc(1080 if lake else 1080, 204 if not night else 170, 102 if not night else 54, sun)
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
    for x in list(range(-30, 520, 18)) + list(range(1490, 1670, 24)):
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
    ]:
        pine(x, 848, h, dark, "#17464c" if not night else None)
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
    DEST.mkdir(parents=True, exist_ok=True)
    for theme in ["zurich", "buchenegg", "alpine", "aurora"]:
        poster(theme)
