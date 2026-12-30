"""Helmet, glasses and shoes, made from distance functions round the figure of figure.py.

Every part is (paint, sheet, bone): the bone of kit.BONES that carries it.
"""

import numpy as np
import shapes as s
from shapes import unit


def on_head(body, sheet):
    """From the standing figure to the head as it is on the bike."""
    turn = body.turn["head"]
    return sheet.moved(turn, body.place["head"] - turn @ body.bones["head"][0])


# The head of the standing figure: half as wide as .075, from z -.156 to .052, its top at 1.782.
MIDDLE = np.array([0, 1.690, -0.050])


def shell(p, more=0.0):
    """The outside of the helmet: an egg, longer at the back, with a flat underside. more: metres further out."""
    q = p - MIDDLE.astype(np.float32)
    z = q[..., 2]
    back = np.clip(z / 0.16, 0, 1)
    size = np.stack([0.0985 - 0.020 * back**2, np.full_like(z, 0.1175), np.where(z < 0, 0.1290, 0.1560)], -1) + more
    size[..., 1] -= 0.016 * back**2
    r = np.sqrt(((q / size) ** 2).sum(-1))
    g = np.sqrt(((q / size**2) ** 2).sum(-1))
    return r * (r - 1) / np.maximum(g, 1e-6)


def rim(p):
    """Height above the helmet's lower edge: over the brow at the front, round the ears, down to the nape."""
    z = p[..., 2]
    line = np.interp(z, [-0.20, -0.165, -0.12, -0.07, -0.03, 0.01, 0.05, 0.09, 0.13], [1.716, 1.716, 1.708, 1.692, 1.688, 1.674, 1.655, 1.650, 1.655]).astype(np.float32)
    return p[..., 1] - line


# Vents run from front to back: how far from the middle, from where to where (degrees up from the front), and half width.
VENTS = ((0.0, 24, 76, 0.0085), (0.031, 18, 82, 0.0088), (0.060, 24, 84, 0.0080), (0.0, 104, 142, 0.0100), (0.036, 106, 146, 0.0105), (0.066, 108, 140, 0.0085))


def helmet(body):
    slots = []
    for x, a, b, r in VENTS:
        for h in ((1,) if x == 0 else (1, -1)):
            t = np.radians(np.linspace(a, b, 7))
            z, y = -np.cos(t), np.sin(t)
            lean = 1 + 0.08 * np.sin(t)  # they spread a little on top
            wide = np.sqrt(np.clip(1 - (x * lean / np.where(z < 0, 0.0985, 0.0985 - 0.020 * z**2)) ** 2, 0.05, 1))
            line = np.column_stack([h * x * lean, y * 0.1175 * wide, np.where(z < 0, z * 0.1290, z * 0.1560) * wide]) + MIDDLE
            slots.append((line, np.interp(np.linspace(0, 1, 7), [0, 0.18, 0.8, 1], [r * 0.45, r, r, r * 0.5])))

    def f(p):
        out = shell(p)
        inner = shell(p, -0.026)
        body_ = -s.smooth(-s.carve(out, inner, 0.004), rim(p), 0.007)
        cuts = np.full(p.shape[:-1], 9.0, np.float32)
        for line, radii in slots:
            low, high = line.min(0) - 0.03, line.max(0) + 0.03
            near = ((p > low.astype(np.float32)) & (p < high.astype(np.float32))).all(-1)
            if near.any():
                cuts[near] = np.minimum(cuts[near], s.join([s.cone(p[near], a, b, ra, rb) for a, b, ra, rb in zip(line[:-1], line[1:], radii[:-1], radii[1:])]))
        # Vents go most of the way in. What one sees through them is dark.
        deep = -(out + 0.017)
        body_ = s.carve(body_, np.maximum(cuts, deep), 0.004)
        # A crease along each side gives the shell its shape.
        side = np.abs(p[..., 0])
        crease = 0.0022 * np.exp(-(((side - 0.047) / 0.0035) ** 2)) * np.clip((p[..., 1] - 1.70) / 0.03, 0, 1)
        return body_ + crease

    whole = s.solid(f, MIDDLE - (0.125, 0.07, 0.15), MIDDLE + (0.125, 0.14, 0.18), 0.0028, None)
    depth = -shell(whole.place.astype(np.float32))
    under = rim(whole.place.astype(np.float32))
    value = np.maximum(depth - 0.0062, 0.0055 - under)
    outside, inside = whole.cut(value)
    # The band along the lower edge in the second colour, wider at the back.
    x, y, z = outside.place.T
    stripe = np.maximum(np.abs(np.abs(x) - 0.047) - 0.0042, 1.735 - y)
    white, outside = outside.cut(stripe)
    yield "band", on_head(body, white.thinned(error=0.0003)), "head"
    yield "helmet", on_head(body, outside.thinned(error=0.00035)), "head"
    yield "liner", on_head(body, inside.thinned(error=0.0006)), "head"
    # The skull under it, so that one cannot look through the vents.
    cap = s.solid(lambda p: np.maximum(shell(p, -0.0235), 0.004 - rim(p)), MIDDLE - (0.1, 0.06, 0.14), MIDDLE + (0.1, 0.11, 0.15), 0.008, 0.0012)
    yield "liner", on_head(body, cap), "head"
    # The wheel at the back that tightens it.
    dial = np.array([0, 1.640, 0.066])
    yield "liner", on_head(body, s.solid(lambda p: s.join([s.box(p, dial + (0, 0.014, -0.003), (0.030, 0.014, 0.004), 0.004), s.ellipsoid(p, dial, (0.016, 0.016, 0.008))], 0.004), dial - 0.045, dial + 0.045, 0.0032, 0.0004)), "head"
    yield from straps(body)


def straps(body):
    """Two ribbons on each side that meet under the ear and go on to the chin."""
    from scipy.spatial import cKDTree

    skin = np.unique(body.faces["body"])
    p = body.points[skin]
    skin = p[(p[:, 1] > 1.52) & (np.abs(p[:, 0]) < 0.08)]
    tree = cKDTree(skin)
    centre = np.array([0, 1.63, -0.06])
    for h in (-1, 1):
        joint = np.array([h * 0.074, 1.612, -0.050])
        for line in (
            [(h * 0.078, 1.700, -0.098), (h * 0.079, 1.660, -0.080), joint],
            [(h * 0.079, 1.690, -0.002), (h * 0.080, 1.640, -0.022), joint],
            [joint, (h * 0.066, 1.590, -0.066), (h * 0.046, 1.560, -0.088), (h * 0.020, 1.545, -0.104), (0, 1.541, -0.107)],
        ):
            path, _ = s.bow(np.array(line, float), 1.0, 0.007)
            rows, wide = [], 0.0065
            for i, q in enumerate(path):
                out = unit((q - centre) * (1, 0.6, 1))
                # Just outside the skin there.
                near = skin[tree.query(q, 6)[1]]
                q = q + out * (max(0.0, ((near - q) @ out).max()) + 0.0022)
                along = unit(path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)])
                across = unit(np.cross(out, along))
                rows += [q + across * wide, q - across * wide]
            rows = np.array(rows)
            faces = []
            for i in range(len(path) - 1):
                a, b, c, d = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
                faces += [[a, b, c], [b, d, c]]
            sheet = s.creased(rows, np.array(faces), 80)
            m = sheet.place.mean(0) - centre
            if (sheet.normal.mean(0) * m).sum() < 0:
                sheet = s.Sheet(sheet.faces[:, ::-1], place=sheet.place, normal=-sheet.normal)
            yield "strap", on_head(body, sheet), "head"


def glasses(body):
    """One curved lens in front of both eyes, a rim along its top, and arms to the ears."""
    eye = 1.6665
    a = np.radians(np.linspace(-66, 66, 45))
    v = np.linspace(-1, 1, 9)
    rows = []
    for vi in v:
        x = 0.0755 * np.sin(a)
        z = -0.066 - 0.1005 * np.cos(a) ** 0.85 * (1 - 0.02 * vi)
        drop = 0.0215 * (1 - 0.25 * (np.abs(a) / 1.15) ** 3)
        notch = 0.0125 * np.exp(-((x / 0.0125) ** 2)) * np.clip(-vi, 0, 1)
        y = eye + np.where(vi > 0, vi * 0.0200 * (1 - 0.18 * (np.abs(a) / 1.15) ** 2), vi * drop) + notch
        z = z + 0.004 * np.clip(-vi, 0, 1)  # the lower edge comes back to the cheeks
        rows.append(np.column_stack([x, y, z]))
    p, n = np.vstack(rows), len(a)
    faces = []
    for i in range(len(v) - 1):
        for j in range(n - 1):
            q = i * n + j
            faces += [[q, q + n, q + 1], [q + 1, q + n, q + n + 1]]
    lens = s.creased(p, np.array(faces), 80)
    if lens.normal[:, 2].mean() > 0:
        lens = s.Sheet(lens.faces[:, ::-1], place=lens.place, normal=-lens.normal)
    yield "lens", on_head(body, lens), "head"
    back = s.Sheet(lens.faces[:, ::-1], place=lens.place - lens.normal * 0.0015, normal=-lens.normal)
    yield "liner", on_head(body, back), "head"
    top = rows[-1][::4]
    for h in (-1, 1):
        half = top[top[:, 0] * h >= -1e-6]
        half = half[np.argsort(np.abs(half[:, 0]))]
        end = half[-1]
        arm = np.vstack([half + (0, 0.0005, 0), [end + (h * 0.0035, -0.004, 0.012), (h * 0.0815, eye + 0.008, -0.055), (h * 0.0820, eye + 0.004, -0.030)]])
        low, high = arm.min(0) - 0.012, arm.max(0) + 0.012
        yield "liner", on_head(body, s.solid(lambda p, arm=arm: s.chain(p, arm, 0.0024, wide=(1, 1.5, 1)), low, high, 0.0022, 0.0005)), "head"


# Shoes ------------------------------------------------------------------------------------------------------------

SOLE = 0.0135  # from the spindle's axis up to the sole


def shoe(body, h):
    """A road shoe round the foot, and the pedal under it. h: -1 left, 1 right. Returns the parts and the spindle's place."""
    side = "L" if h < 0 else "R"
    ankle = body.head_of(f"foot.{side}")
    ball = (body.head_of(f"toe1-1.{side}") + body.head_of(f"toe5-1.{side}")) / 2
    # The figure's bare foot in the shoe's own measures: x outwards, y up from the sole, z from the ball, back is +.
    points = body.skinned()[np.unique(body.faces["body"])]
    rest = body.points[np.unique(body.faces["body"])]
    foot = points[(rest[:, 1] < 0.09) & (rest[:, 0] * h > 0)]
    low = np.percentile(foot[:, 1], 1)
    origin = np.array([ankle[0] * 0.5 + ball[0] * 0.5, low, ball[2] + 0.012])
    heel, toe = foot[:, 2].max() - origin[2], foot[:, 2].min() - origin[2]
    top = ankle[1] - low

    def outline(z):
        """Half width of the sole, and how far its middle lies outwards."""
        t = (z - toe) / (heel - toe)  # 0 at the toes, 1 at the heel
        half = np.interp(t, [-0.05, 0.0, 0.06, 0.16, 0.32, 0.50, 0.68, 0.84, 0.95, 1.02, 1.05], [0.012, 0.023, 0.035, 0.0440, 0.0480, 0.0410, 0.0330, 0.0335, 0.0310, 0.020, 0.008])
        aside = np.interp(t, [0, 0.15, 0.35, 0.6, 1.0], [-0.012, -0.006, 0.002, 0.004, 0.000])
        return half.astype(np.float32), (aside * h).astype(np.float32)

    def roof(z):
        """Height of the upper above the sole."""
        t = (z - toe) / (heel - toe)
        return np.interp(t, [-0.05, 0.0, 0.08, 0.2, 0.35, 0.5, 0.62, 0.72, 0.85, 1.0, 1.05], [0.012, 0.030, 0.044, 0.054, 0.066, 0.083, 0.098, 0.106, 0.104, 0.098, 0.09]).astype(np.float32)

    def upper(p):
        half, aside = outline(p[..., 2])
        high = roof(p[..., 2])
        x, y = p[..., 0] - aside, p[..., 1]
        # An arch over the foot, narrower at the top.
        w = half * np.where(y > 0, np.sqrt(np.clip(1 - (np.clip(y / high, 0, 1)) ** 2.3, 0.0, 1)) * 0.78 + 0.22, 1)
        side_ = (np.abs(x) - w) * 0.86
        lid = (y - high) * 0.86
        floor = 0.0035 - y
        d = np.maximum(np.maximum(side_, lid), floor)
        # Ends of the shoe. The heel leans forward towards the top.
        ends = np.maximum(toe - 0.010 - p[..., 2], p[..., 2] - heel - 0.006 + 0.30 * np.clip(p[..., 1] - 0.035, 0, 1))
        return np.maximum(d, ends)

    neck = np.array([0, top + 0.014, ankle[2] - origin[2] - 0.002])  # where the leg comes out
    aside = (ankle[0] - origin[0])

    def opening(p):
        q = (p - np.array([aside, neck[1], neck[2]], np.float32)) / np.array([0.0330, 0.036, 0.042], np.float32)
        return (np.sqrt((q * q).sum(-1)) - 1) * 0.034

    def f(p):
        return s.carve(upper(p), opening(p), 0.004)

    low_, high_ = np.array([-0.075, -0.004, toe - 0.03]), np.array([0.075, 0.135, heel + 0.03])
    raw = s.solid(f, low_, high_, 0.0036, None).relaxed(10)
    raw = raw.with_normals()
    # Seam and strap lines: a dark band round the heel, and a dial with its wire on the top of the foot.
    collar = opening(raw.place.astype(np.float32)) - 0.0035
    lip, upper_ = raw.cut(collar)
    x, y, z = upper_.place.T
    t = (z - toe) / (heel - toe)
    heelcup = np.maximum(0.86 - t + 0.25 * (y - 0.05), y - 0.075)
    dark, upper_ = upper_.cut(heelcup)
    place = lambda q: q.moved(None, origin)  # noqa: E731
    yield "shoe", place(upper_.thinned(error=0.0004)), f"foot.{side}"
    yield "accentcloth", place(dark.thinned(error=0.0004)), f"foot.{side}"
    yield "grip", place(lip.thinned(error=0.0004)), f"foot.{side}"

    def sole(p):
        half, aside_ = outline(p[..., 2])
        t_ = (p[..., 2] - toe) / (heel - toe)
        lift = np.interp(t_, [-0.05, 0.0, 0.12, 0.3, 0.55, 0.8, 1.05], [0.012, 0.007, 0.002, 0.0, 0.0035, 0.002, 0.003]).astype(np.float32)
        q = np.maximum((np.abs(p[..., 0] - aside_) - half - 0.0015) * 0.9, np.abs(p[..., 1] - lift - 0.0005) - 0.0045)
        q = np.maximum(q, np.maximum(toe - 0.0115 - p[..., 2], p[..., 2] - heel - 0.0075))
        heelpad = s.box(p, (0, -0.0055, heel - 0.022), (0.021, 0.0055, 0.020), 0.004)
        return s.smooth(q, heelpad, 0.004)

    yield "sole", place(s.solid(sole, (-0.075, -0.018, toe - 0.03), (0.075, 0.016, heel + 0.03), 0.0034, 0.0005)), f"foot.{side}"
    for z_, r in ((toe + 0.36 * (heel - toe), 0.0098), (toe + 0.54 * (heel - toe), 0.0098)):
        y_ = float(roof(np.array(z_))) * 0.90
        lean = np.radians(28)
        at = np.array([h * 0.012 + float(outline(np.array(z_))[1]), y_ + 0.0035, z_])
        way = np.array([h * 0.35, np.cos(lean), -np.sin(lean)])
        way /= np.linalg.norm(way)
        yield "metal", place(s.solid(lambda p, at=at, way=way, r=r: np.maximum(np.linalg.norm(np.cross(p - at.astype(np.float32), way.astype(np.float32)), axis=-1) - r, np.abs((p - at.astype(np.float32)) @ way.astype(np.float32)) - 0.0045), at - 0.02, at + 0.02, 0.0024, 0.0005)), f"foot.{side}"


def spindle(body, h):
    """Where the pedal's axis is under the shoe: below the ball of the foot."""
    side = "L" if h < 0 else "R"
    ankle = body.head_of(f"foot.{side}")
    ball = (body.head_of(f"toe1-1.{side}") + body.head_of(f"toe5-1.{side}")) / 2
    points = body.skinned()[np.unique(body.faces["body"])]
    rest = body.points[np.unique(body.faces["body"])]
    low = np.percentile(points[(rest[:, 1] < 0.09) & (rest[:, 0] * h > 0)][:, 1], 1)
    return np.array([ankle[0] * 0.5 + ball[0] * 0.5, low - SOLE, ball[2] + 0.012])
