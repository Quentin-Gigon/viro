"""A modern road bike, size 56. All shapes are made here; nothing is taken from a real maker's bike.

Every part is (paint, sheet). Measures as in studio/rider.mjs.
"""

import numpy as np
import shapes as s
from shapes import unit

WHEEL = 0.336
BB = np.array([0, 0.27, 0.0])
REAR, FRONT = np.array([0, WHEEL, 0.41]), np.array([0, WHEEL, -0.585])
CRANK = 0.1725
HEAD, LOW = np.array([0, 0.838, -0.391]), np.array([0, 0.690, -0.4345])
SEAT = np.array([0, 0.775, 0.150])
CLAMP = np.array([0, 0.868, -0.487])  # where the stem holds the bar
RINGS = 0.045  # how far right the chain runs
SIDES = (-1, 1)
DOWN = (LOW - BB) / np.linalg.norm(LOW - BB)  # along the down tube
OFF = np.array([0, -DOWN[2], DOWN[1]])  # across it, up and back


def turn_x(degrees):
    a = np.radians(degrees)
    return np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])


def frame():
    foot, neck = BB + (0, 0.012, -0.01), LOW + (0, 0.012, 0.012)

    def f(p):
        down = s.cone(p, foot, neck, 0.029, 0.0235, (1.12, 1, 1))
        top = s.cone(p, SEAT + (0, 0.004, 0), HEAD + (0, -0.026, 0.012), 0.0165, 0.0195, (1.05, 1, 1))
        seat = s.cone(p, BB, SEAT, 0.0205, 0.0165)
        head = s.cone(p, LOW, HEAD, 0.0255, 0.0225)
        body = s.join([s.join([down, seat, s.disc(p, BB, 0.026, 0.040, 0.004)], 0.018), top, head], 0.014)
        q = np.concatenate([np.abs(p[..., :1]), p[..., 1:]], -1)  # both sides are the same
        for line, radii in (
            ([BB + (0.026, -0.004, 0.012), (0.036, 0.284, 0.14), (0.054, 0.316, 0.29), (0.066, WHEEL, 0.405)], [0.0145, 0.012, 0.0095, 0.0085]),
            ([(0.006, 0.692, 0.128), (0.030, 0.640, 0.164), (0.058, 0.42, 0.340), (0.066, WHEEL + 0.004, 0.408)], [0.011, 0.0085, 0.0075, 0.0085]),
        ):
            body = s.smooth(body, s.chain(q, line, radii, step=0.05), 0.010)
        return body

    whole = s.solid(f, (-0.09, 0.22, -0.48), (0.09, 0.88, 0.44), 0.0042, None)
    p = whole.place
    # The down tube runs out into the kit's colour, along a line that goes on across the head tube. A band goes before.
    along, across = (p - BB) @ DOWN, (p - BB) @ OFF
    lean = along - 0.35 * across
    near = across - 0.055 - 0.05 * np.maximum(0, along - 0.5)
    band = np.maximum(np.maximum(0.300 - lean, lean - 0.318), near)
    colour = np.minimum(np.maximum(0.345 - lean, near), band)
    accent, plain = whole.cut(colour)
    yield "accent", accent.thinned(error=0.00025)
    yield "frame", plain.thinned(error=0.00025)
    # The name on both sides of the down tube, above the bottle.
    tall = 0.026
    word = s.stamp("VIRO", tall, 9, thin=False)
    long_, way = word.place[:, 0].max(), unit(neck - foot)
    for h in SIDES:
        u, v = word.place[:, 0], word.place[:, 1] - tall / 2
        at = 0.420 + (u if h > 0 else long_ - u)  # to be read from the left and from the right
        r = 0.029 + (0.0235 - 0.029) * at / np.linalg.norm(neck - foot) + 0.0005
        a = v / r
        out = np.stack([h * np.cos(a) * 1.12, np.sin(a) * -way[2], np.sin(a) * way[1]], 1)
        place, normal = s.onto(f, foot + at[:, None] * way + out * r[:, None], 0.0006)
        yield "decal", facing(word.put(place=place, normal=normal))


def facing(sheet):
    """Triangles turned to the side the normals point to."""
    p, f = sheet.place, sheet.faces
    n = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
    back = (n * sheet.normal[f].sum(1)).sum(1) < 0
    f = f.copy()
    f[back] = f[back][:, ::-1]
    return s.Sheet(f, **sheet.columns)


def fork():
    def f(p):
        q = np.concatenate([np.abs(p[..., :1]), p[..., 1:]], -1)
        crown = s.cone(p, (0, 0.676, -0.4385), (0, 0.655, -0.446), 0.0255, 0.021, (1.25, 1, 1))
        leg = s.chain(q, [(0.012, 0.670, -0.4425), (0.040, 0.640, -0.454), (0.053, 0.54, -0.490), (0.056, 0.44, -0.532), (0.056, 0.345, -0.578)], [0.018, 0.0150, 0.0125, 0.0105, 0.0085], wide=(0.85, 1, 1.15), step=0.02)
        return s.smooth(crown, leg, 0.012)

    whole = s.solid(f, (-0.08, 0.31, -0.62), (0.08, 0.72, -0.40), 0.0036, None)
    low, high = whole.cut(whole.place[:, 1] - 0.4 * (whole.place[:, 2] + 0.5), 0.575)
    yield "accent", low.thinned(error=0.00025)
    yield "frame", high.thinned(error=0.00025)


def cockpit():
    yield "frame", s.solid(lambda p: s.join([s.cone(p, HEAD + (0, 0.018, -0.005), CLAMP, 0.0175, 0.0165), s.cone(p, HEAD + (0, -0.004, 0.001), HEAD + (0, 0.030, -0.009), 0.021, 0.019), s.disc(p, CLAMP, 0.021, 0.026, 0.006)], 0.010), (-0.05, 0.81, -0.53), (0.05, 0.92, -0.35), 0.0036, 0.0003)
    tops = [(0, 0.868, -0.487), (0.08, 0.868, -0.487), (0.155, 0.867, -0.489), (0.190, 0.8655, -0.503), (0.2015, 0.863, -0.533), (0.202, 0.861, -0.560)]
    drop = [(0.202, 0.861, -0.558), (0.204, 0.846, -0.588), (0.206, 0.812, -0.602), (0.208, 0.776, -0.592), (0.210, 0.751, -0.563), (0.211, 0.741, -0.525), (0.212, 0.740, -0.470)]

    def bar(p):
        q = np.concatenate([np.abs(p[..., :1]), p[..., 1:]], -1)
        # Tape is wound round the bar: a hint of its overlaps.
        ribs = 0.00035 * np.sin((np.abs(p[..., 0]) + 0.6 * p[..., 1] - 0.6 * p[..., 2]) * 420)
        return s.smooth(s.chain(q, tops, [0.0138, 0.0135, 0.0155, 0.0158, 0.0158, 0.0155]), s.chain(q, drop, 0.0150), 0.005) + ribs * (np.abs(p[..., 0]) > 0.07)

    for h in SIDES:
        x = h * 0.2025
        low, high = (0, 0.71, -0.63), (0.24, 0.90, -0.44)
        yield "tape", s.solid(bar, (min(0, h * high[0]), *low[1:]), (max(0, h * high[0]), *high[1:]), 0.0040, 0.0004)
        hood = lambda p, x=x, h=h: s.join([  # noqa: E731
            s.chain(p, [(x, 0.866, -0.540), (x, 0.875, -0.585), (x - h * 0.002, 0.884, -0.628)], [0.0172, 0.0165, 0.0165], wide=(0.95, 1.10, 1)),
            s.chain(p, [(x - h * 0.002, 0.884, -0.628), (x - h * 0.004, 0.912, -0.644), (x - h * 0.005, 0.927, -0.645)], [0.0155, 0.0130, 0.0105]),
        ], 0.012)
        yield "rubber", s.solid(hood, (x - 0.03, 0.83, -0.67), (x + 0.03, 0.95, -0.51), 0.0032, 0.0003)
        lever = lambda p, x=x, h=h: s.chain(p, [(x, 0.882, -0.642), (x + h * 0.002, 0.845, -0.657), (x + h * 0.004, 0.795, -0.652), (x + h * 0.008, 0.752, -0.628)], [0.0066, 0.0062, 0.0058, 0.0050], wide=(1.35, 1, 0.8))  # noqa: E731
        yield "dark", s.solid(lever, (x - 0.025, 0.73, -0.68), (x + 0.025, 0.90, -0.61), 0.0026, 0.0003)
        # The end of the bar is closed with a plug.
        end = np.array([h * 0.212, 0.740, -0.4555])
        yield "metal", s.solid(lambda p, end=end: s.ellipsoid(p, end, (0.0125, 0.0125, 0.0035)), end - 0.018, end + 0.018, 0.0022, 0.0004)
    # A bike computer in front of the stem.
    tilt, at = turn_x(-18), np.array([0, 0.888, -0.553])
    yield "dark", s.solid(lambda p: s.join([s.box(p, at, (0.0265, 0.0085, 0.044), 0.006, tilt), s.cone(p, CLAMP, (0, 0.880, -0.540), 0.007, 0.006)], 0.004), (-0.04, 0.85, -0.61), (0.04, 0.92, -0.48), 0.0026, 0.0002)
    corners = np.array([[-0.0205, 0.0088, -0.034], [0.0205, 0.0088, -0.034], [0.0205, 0.0088, 0.022], [-0.0205, 0.0088, 0.022]]) @ tilt.T + at
    yield "screen", s.creased(corners, np.array([[0, 2, 1], [0, 3, 2]]))


def seat(top):
    """top: height of the saddle where one sits."""
    clamp = np.array([0, top - 0.045, 0.207])
    yield "dark", s.solid(lambda p: s.join([s.cone(p, SEAT + (0, -0.02, 0.003), clamp + (0, -0.004, 0), 0.0135, 0.0135, (0.92, 1, 1.12)), s.box(p, clamp, (0.022, 0.009, 0.020), 0.006)], 0.008), (-0.04, 0.73, 0.11), (0.04, top, 0.26), 0.0032, 0.0003)
    rails = [(0.012, top - 0.020, 0.085), (0.021, top - 0.042, 0.150), (0.022, top - 0.042, 0.250), (0.032, top - 0.016, 0.300)]
    for h in SIDES:
        yield "metal", s.solid(lambda p, h=h: s.chain(p, np.array(rails) * (h, 1, 1), 0.0038), (h * 0.022 - 0.022, top - 0.06, 0.07), (h * 0.022 + 0.022, top, 0.32), 0.0024, 0.0004)
    # The saddle, loft from nose to tail.
    t = np.concatenate([[0, 0.006, 0.02, 0.045], np.linspace(0.08, 0.92, 19), [0.955, 0.98, 0.994, 1]])
    z = -0.145 + 0.265 * t
    wide = np.interp(t, [0, 0.006, 0.02, 0.05, 0.10, 0.30, 0.50, 0.68, 0.84, 0.93, 0.98, 1], [0.005, 0.010, 0.0145, 0.0170, 0.0185, 0.0215, 0.030, 0.052, 0.069, 0.070, 0.060, 0.044])
    crown = top + np.interp(t, [0, 0.05, 0.25, 0.55, 0.85, 1], [-0.012, -0.004, 0.000, -0.003, 0.006, 0.003])
    a = np.radians(np.linspace(-90, 270, 44, endpoint=False))
    rows = []
    for zi, w, y in zip(z, wide, crown):
        deep = 0.012 + 0.018 * min(1, w / 0.05)
        across = np.sign(np.cos(a)) * np.abs(np.cos(a)) ** 0.62 * w
        high = np.where(np.sin(a) > 0, np.sin(a) * 0.0085, np.sin(a) * deep) - 0.0085
        groove = -0.0045 * np.exp(-((across / 0.010) ** 2)) * (np.sin(a) > 0.4) * np.clip((zi + 0.08) / 0.05, 0, 1) * np.clip((0.11 - zi) / 0.03, 0, 1)
        rows.append(np.column_stack([across, y + high + groove, np.full(len(a), 0.208 + zi)]))
    p, faces, n = np.vstack(rows), [], len(a)
    for i in range(len(z) - 1):
        for j in range(n):
            k = (j + 1) % n
            faces += [[i * n + j, i * n + k, (i + 1) * n + j], [i * n + k, (i + 1) * n + k, (i + 1) * n + j]]
    ends = [len(p), len(p) + 1]
    p = np.vstack([p, rows[0].mean(0), rows[-1].mean(0)])
    for j in range(n):
        k = (j + 1) % n
        faces += [[ends[0], k, j], [ends[1], (len(z) - 1) * n + j, (len(z) - 1) * n + k]]
    whole = s.creased(p, s.outwards(p, np.array(faces)), 70)
    under, over = whole.cut(whole.normal[:, 1], -0.35)
    yield "dark", under.thinned(error=0.0004)
    yield "saddle", over.thinned(error=0.0003)


def bottles():
    for foot, head in ((BB + (0, 0.115, -0.085), BB + (0, 0.258, -0.193)), (BB + (0, 0.135, 0.010), BB + (0, 0.313, 0.062))):
        way = unit(head - foot)
        out = np.cross((1, 0, 0), way)
        out = out * (1 if (out[1] > 0 if foot[2] < 0 else out[2] < 0) else -1)
        a, b = foot + out * 0.030, head + out * 0.030

        def f(p, a=a, b=b, way=way):
            t = (p - a) @ way.astype(np.float32)
            waist = 0.0035 * np.exp(-(((t - 0.095) / 0.010) ** 2))  # a groove for the hand
            body = np.maximum(s.cone(p, a, b, 0.0360, 0.0360) + waist, -0.024 - t)
            return s.join([body, s.cone(p, b + way * 0.004, b + way * 0.030, 0.031, 0.027)], 0.004)

        low, high = np.minimum(a, b) - 0.075, np.maximum(a, b) + 0.075
        whole = s.solid(f, low, high, 0.0042, None)
        body, lid = whole.cut((whole.place - b) @ way, 0.010)
        yield "bottle", body.thinned(error=0.0004)
        yield "rubber", lid.thinned(error=0.0004)
        cap = b + way * 0.062
        yield "rubber", s.solid(lambda p, cap=cap, way=way: s.cone(p, cap - way * 0.014, cap + way * 0.010, 0.0115, 0.008), cap - 0.035, cap + 0.035, 0.0030, 0.0004)
        # The cage: two arms round it.
        for h in SIDES:
            m = a + way * 0.060
            arm = [a - out * 0.036 + way * 0.02, m - out * 0.026 + np.array([h * 0.030, 0, 0]), m + np.array([h * 0.0390, 0, 0]) + way * 0.03, m + out * 0.020 + np.array([h * 0.0345, 0, 0]) + way * 0.055]
            yield "dark", s.solid(lambda p, arm=arm: s.chain(p, arm, 0.0034), np.min(arm, 0) - 0.01, np.max(arm, 0) + 0.01, 0.0026, 0.0005)


def bar(a, b, wide, high):
    """A long thin box from a to b."""
    d = unit(b - a)
    n = np.cross((1, 0, 0), d)
    p = np.array([e + np.array([x * wide, 0, 0]) + n * y * high for e in (a, b) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    f = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7]]
    for k in range(4):
        j = (k + 1) % 4
        f += [[k, j, 4 + k], [j, 4 + j, 4 + k]]
    return s.creased(p, s.outwards(p - p.mean(0), np.array(f)))


def gears():
    """Chain, derailleur and brake calipers. The sprockets turn with the wheel and are elsewhere."""
    x = RINGS
    upper, lower = np.array([x, 0.232, 0.418]), np.array([x, 0.172, 0.392])
    for a, b in (
        (BB + (x, 0.101, 0.0), REAR + (x - 0.002, 0.040, 0.0)),
        (BB + (x, -0.101, 0.004), lower + (0, -0.018, 0.0)),
        (REAR + (x - 0.002, -0.028, -0.030), upper + (0, 0.012, -0.018)),
    ):
        yield "chain", bar(a, b, 0.0032, 0.0040)
    yield "dark", s.solid(lambda p: s.join([
        s.chain(p, [REAR + (0.066, -0.012, 0.010), (0.070, 0.268, 0.432), upper + (0.012, 0, 0)], [0.010, 0.013, 0.011]),
        s.chain(p, [upper + (0.007, 0, 0), lower + (0.007, 0, 0)], [0.012, 0.010], wide=(0.45, 1, 1)),
        s.disc(p, upper, 0.021, 0.004, 0.0015), s.disc(p, lower, 0.021, 0.004, 0.0015)], 0.004), (0.02, 0.13, 0.35), (0.10, 0.36, 0.48), 0.0030, 0.0003)
    for at, size, turn in (((-0.062, 0.372, 0.330), (0.012, 0.016, 0.026), 35), ((-0.056, 0.425, -0.530), (0.012, 0.030, 0.014), 24)):
        yield "dark", s.solid(lambda p, at=at, size=size, turn=turn: s.box(p, at, size, 0.006, turn_x(turn)), np.array(at) - 0.045, np.array(at) + 0.045, 0.0032, 0.0003)
    # A small lamp under the saddle.
    yield "lamp", s.solid(lambda p: s.box(p, (0, 0.862, 0.205), (0.013, 0.020, 0.010), 0.006, turn_x(-12)), (-0.03, 0.82, 0.17), (0.03, 0.90, 0.24), 0.0026, 0.0003)


def wheel(spokes=24, sides=84):
    """One wheel about its hub: tyre, rim, spokes, hub and brake disc."""
    a = np.radians(np.arange(0, 360, 30))
    yield "tyre", s.turned(np.column_stack([np.cos(a) * 0.0138, WHEEL - 0.0142 + np.sin(a) * 0.0142]), sides, 60)
    edge = [(0.0118, WHEEL - 0.026), (0.0138, WHEEL - 0.036), (0.0136, WHEEL - 0.052), (0.0100, WHEEL - 0.068), (0.0045, WHEEL - 0.077)]
    yield "rim", s.turned(np.array(edge + [(-x, r) for x, r in edge[::-1]]), sides, 50)
    # The name on the rim, so that one sees it turn.
    tall = 0.0145
    word = s.stamp("VIRO", tall, 9)
    middle = word.place[:, 0].max() / 2
    for h in SIDES:
        for start in (0, np.pi):
            r = WHEEL - 0.0515 + word.place[:, 1]
            t = start - h * (word.place[:, 0] - middle) / (WHEEL - 0.045)
            face = 0.0138 - (WHEEL - 0.036 - r) * (0.0002 / 0.016) + 0.0004
            place = np.column_stack([h * face, r * np.cos(t), r * np.sin(t)])
            yield "decal", facing(word.put(place=place, normal=np.tile((h * 1.0, 0, 0), (len(place), 1))))
    hub = [(0.052, 0.006), (0.052, 0.012), (0.040, 0.013), (0.036, 0.024), (0.030, 0.024), (0.026, 0.013)]
    yield "dark", s.turned(np.array(hub + [(-x, r) for x, r in hub[::-1]]), 16)
    points, faces = [], []
    for k in range(spokes):
        b = 2 * np.pi * k / spokes
        h = 1 if k % 2 else -1
        c = b + (0.42 if k % 4 < 2 else -0.42)
        inner = np.array([h * 0.033, 0.023 * np.cos(c), 0.023 * np.sin(c)])
        outer = np.array([0, (WHEEL - 0.076) * np.cos(b), (WHEEL - 0.076) * np.sin(b)])
        d = unit(outer - inner)
        u = unit(np.cross(d, (1, 0, 0)))
        w = np.cross(d, u)
        o = 6 * k
        for e in (inner, outer):
            points += [e + u * 0.0016, e - u * 0.0008 + w * 0.0011, e - u * 0.0008 - w * 0.0011]
        for i in range(3):
            j = (i + 1) % 3
            faces += [[o + i, o + j, o + 3 + i], [o + j, o + 3 + j, o + 3 + i]]
    points = np.array(points)
    round_ = points - np.repeat(points.reshape(-1, 3, 3).mean(1), 3, 0)
    yield "metal", facing(s.Sheet(faces, place=points, normal=unit(round_)))
    yield "metal", s.turned(np.array([(-0.0445, 0.070), (-0.0425, 0.070), (-0.0425, 0.052), (-0.0445, 0.052)]), 40)


def sprockets():
    out = []
    for k, r in enumerate((0.052, 0.046, 0.041, 0.036, 0.032, 0.028, 0.025)):
        x = 0.0265 + k * 0.0036
        out += [(x, r - 0.004), (x, r), (x + 0.0018, r), (x + 0.0018, r - 0.004)]
    yield "metal", s.turned(np.array([(0.026, 0.016), *out, (0.053, 0.016)]), 36)


def crank():
    """About the bottom bracket. The right arm points up, the left one down."""
    x = RINGS

    def rings(p):
        big = s.carve(s.disc(p, (x, 0, 0), 0.1035, 0.0022, 0.0008), s.disc(p, (x, 0, 0), 0.086, 0.01), 0)
        for k in range(4):
            a = np.radians(45 + 90 * k)
            big = np.minimum(big, s.cone(p, (x + 0.004, 0, 0), (x, 0.092 * np.cos(a), 0.092 * np.sin(a)), 0.012, 0.0065, (0.42, 1, 1)))
        r = np.sqrt(p[..., 1] ** 2 + p[..., 2] ** 2)
        teeth = np.maximum(np.abs(p[..., 0] - x) - 0.0014, r - 0.1035 - 0.0028 * np.cos(np.arctan2(p[..., 2], p[..., 1]) * 50))
        return np.minimum(big, np.maximum(teeth, 0.098 - r))

    yield "dark", s.solid(rings, (0.03, -0.112, -0.112), (0.06, 0.112, 0.112), 0.0021, 0.0006)

    def arms(p):
        axle = s.disc(p, (0, 0, 0), 0.0145, 0.062, 0.004)
        for h in SIDES:
            axle = s.smooth(axle, s.chain(p, [(h * 0.058, 0, 0), (h * 0.066, h * 0.09, 0), (h * 0.073, h * CRANK, 0)], [0.0165, 0.0125, 0.0115], wide=(0.62, 1, 1), step=0.03), 0.006)
        return axle

    yield "frame", s.solid(arms, (-0.09, -0.195, -0.03), (0.09, 0.195, 0.03), 0.0036, 0.0003)


def pedal(h):
    """Belongs to the shoe: seen from the spindle, which is the origin. h: which side."""
    yield "dark", s.solid(lambda p: s.join([s.box(p, (0, 0.004, 0), (0.030, 0.0065, 0.034), 0.005), s.cone(p, (0, 0, 0), (-h * 0.046, 0, 0), 0.0085, 0.0075), s.box(p, (0, 0.012, 0.004), (0.022, 0.006, 0.026), 0.004)], 0.004), (-0.058, -0.02, -0.05), (0.058, 0.03, 0.05), 0.0030, 0.0004)
