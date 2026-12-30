"""Terrain meshes for squares of land: fine beside the road and where the land is rough, coarse where it is not.

A mesh starts from a wide net of points. Net after net, each twice as fine, adds the points where the surface would
otherwise be wrong by more than `allowed` metres. The points on a square's border depend on the border alone, so
neighbouring squares meet.
"""

import numpy as np
from scipy.ndimage import map_coordinates
from scipy.spatial import Delaunay, cKDTree

STEPS = 32768  # a square's side in storage units


class Relief:
    """A height grid with north at the top. Coarser nets read it evened out, so that single boulders do not count."""

    def __init__(self, z, left, top, cell):
        self.left, self.top = left, top
        self.levels = [(z.astype(np.float32), cell)]
        while min(self.levels[-1][0].shape) > 32:
            z, cell = self.levels[-1]
            z = z[: z.shape[0] // 2 * 2, : z.shape[1] // 2 * 2]
            self.levels.append(((z[::2, ::2] + z[1::2, ::2] + z[::2, 1::2] + z[1::2, 1::2]) / 4, cell * 2))

    def at(self, x, y, spread=0.0):
        """Heights, averaged over about `spread` metres."""
        z, cell = next(((z, c) for z, c in reversed(self.levels) if c <= max(spread, self.levels[0][1])), self.levels[0])
        return map_coordinates(
            z, [(self.top - y) / cell - 0.5, (x - self.left) / cell - 0.5], order=1, mode="nearest"
        )

    def shared(self, side):
        """The widest mean that neighbouring squares of this side take over the same places."""
        return max(c for _, c in self.levels if side / c % 1 == 0)

    def slope(self, x, y, reach):
        """Unit normals (east, up, south), measured over `reach` metres."""
        e = (self.at(x + reach, y, reach) - self.at(x - reach, y, reach)) / (2 * reach)
        n = (self.at(x, y + reach, reach) - self.at(x, y - reach, reach)) / (2 * reach)
        up = 1 / np.sqrt(1 + e * e + n * n)
        return np.column_stack([-e * up, up, n * up])


def interpolate(points, z, faces, where):
    """Heights of a triangle net at some points. faces: a Delaunay object over `points`."""
    k = faces.find_simplex(where)
    ok = k >= 0
    out = np.full(len(where), np.nan)
    m = faces.transform[k[ok]]
    b = np.einsum("nij,nj->ni", m[:, :2], where[ok] - m[:, 2])
    w = np.column_stack([b, 1 - b.sum(1)])
    out[ok] = (z[faces.simplices[k[ok]]] * w).sum(1)
    return out


def border(relief, allowed, a, b, coarse, fine):
    """Fractions along the straight line a-b that a net needs, ends included."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    length = np.linalg.norm(b - a)
    t = np.linspace(0, 1, coarse + 1)
    n, widest = coarse, relief.shared(length)
    while n < fine:
        n *= 2
        new = (np.arange(1, n, 2)) / n
        at, spread = a + (b - a) * new[:, None], min(0.6 * length / n, widest)
        z = relief.at(*at.T, spread)
        known = a + (b - a) * t[:, None]
        have = np.interp(new, t, relief.at(*known.T, spread))
        t = np.sort(np.r_[t, new[np.abs(z - have) > allowed(at, length / n)]])
    return t


def net(relief, square, allowed, coarse, fine, must=None, keep_out=None, floor=None, walls=None):
    """Triangles for a square (left, bottom, side).

    allowed(points, spacing): the error that may stay. must: points (x, y, z) that have to be in it.
    keep_out(points): True where the net may not add its own points. floor(points, z): last word on the heights.
    walls: `Walls` whose rows of points go on across the border. Returns points (x, y), heights and triangles.
    """
    left, bottom, side = square
    corners = [(left, bottom), (left + side, bottom), (left + side, bottom + side), (left, bottom + side)]
    rim = []
    for i in range(4):
        a, b = corners[i], corners[(i + 1) % 4]
        turn = (b[0] < a[0]) or (b[1] < a[1])  # always walk east or north, so that both neighbours do the same
        a, b = (np.array(v, float) for v in ((b, a) if turn else (a, b)))
        t = border(relief, allowed, a, b, coarse, fine)
        if walls is not None:
            ends = (t == 0) | (t == 1)
            t = np.unique(np.r_[t[ends | ~walls.inside(a + (b - a) * t[:, None])], walls.crossings(a, b)])
        p = a + (b - a) * t[:, None]
        rim.append(p[::-1][:-1] if turn else p[:-1])
    rim = np.vstack(rim)

    def height(p, spacing):
        z = relief.at(*p.T, 0.6 * spacing)
        return floor(p, z) if floor else z

    points, heights, wide = [rim], [height(rim, 0)], [np.zeros(len(rim))]  # wide: the spacing each height was read for
    if must is not None and len(must):
        inside = (np.abs(must[:, :2] - (left + side / 2, bottom + side / 2)) < side / 2 - 0.25).all(1)
        points.append(must[inside, :2])
        heights.append(must[inside, 2])
        wide.append(np.zeros(inside.sum()))
    g = left + side * np.arange(1, coarse) / coarse, bottom + side * np.arange(1, coarse) / coarse
    first = np.stack(np.meshgrid(*g), -1).reshape(-1, 2)
    if keep_out is not None and len(first):
        first = first[~keep_out(first)]
    points.append(first)
    heights.append(height(first, side / coarse))
    wide.append(np.full(len(first), side / coarse))
    n = coarse
    while n < fine:
        n *= 2
        s = side / n
        i = np.arange(1, n)
        x, y = np.meshgrid(i, i)
        fresh = ((x | y) & 1).astype(bool)
        new = np.column_stack([left + s * x[fresh], bottom + s * y[fresh]])
        limit = allowed(new, s)
        new, limit = new[np.isfinite(limit)], limit[np.isfinite(limit)]
        if keep_out is not None and len(new):
            ok = ~keep_out(new)
            new, limit = new[ok], limit[ok]
        if not len(new):
            continue
        p, z, w = np.vstack(points), np.concatenate(heights), np.concatenate(wide)
        want = height(new, s)
        add = np.abs(want - interpolate(p, z, Delaunay(p), new)) > limit
        if add.any():
            # A point of a wider net was read evened out. Between closer points it would stick out of the ground like a
            # cone, or be a pit, so it is read again as closely as they are.
            again = (w > s) & np.isfinite(cKDTree(new[add]).query(p, distance_upper_bound=1.6 * s)[0])
            if again.any():
                z[again], w[again] = height(p[again], s), s
        points, heights, wide = [p, new[add]], [z, want[add]], [w, np.full(add.sum(), s)]
    p, z = np.vstack(points), np.concatenate(heights)
    # Whole storage units from here on. Two points on the same spot would make a triangle without area.
    unit = side / STEPS
    q = np.rint((p - (left, bottom)) / unit).astype(np.int64)
    _, one = np.unique(q[:, 0] * (STEPS + 1) + q[:, 1], return_index=True)
    one.sort()
    q, z = q[one], z[one]
    faces = Delaunay(q.astype(float)).simplices
    a, b, c = (q[faces[:, k]] for k in range(3))
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    faces = faces[area != 0]
    flip = area[area != 0] < 0
    faces[flip] = faces[flip][:, [0, 2, 1]]
    return q * unit + (left, bottom), z, faces


def settled(z, roofed, cell=0.5):
    """The ground without the lumps along the walls of houses, where the laser took a hedge, a stair or the wall itself for
    ground. There it follows the yard: planes fitted to what lies a little farther out. roofed: True under roofs."""
    import cv2

    if not roofed.any():
        return z
    away = cv2.distanceTransform((~roofed).astype(np.uint8), cv2.DIST_L2, 5) * cell
    i, j = np.nonzero(away < 14)
    cut = slice(i.min(), i.max() + 1), slice(j.min(), j.max() + 1)
    low, away = z[cut].astype(np.float64), away[cut]
    level, scale = low.mean(), 2.4 / cell
    low = low - level
    v, u = np.meshgrid(np.arange(low.shape[0]) / scale, np.arange(low.shape[1]) / scale, indexing="ij")
    soft = lambda a: cv2.GaussianBlur(a, (0, 0), scale)  # noqa: E731
    share = np.clip((away - 0.5) / 0.8, 0, 1)
    fit = None
    for _ in range(3):
        w = share if fit is None else share * np.exp(-(((low - fit) / 0.16) ** 2))
        total = soft(w) + 1e-9
        mu, mv, mz = (soft(w * a) / total for a in (u, v, low))
        uu, uv, vv = soft(w * u * u) / total - mu * mu + 0.12, soft(w * u * v) / total - mu * mv, soft(w * v * v) / total - mv * mv + 0.12
        zu, zv = soft(w * u * low) / total - mu * mz, soft(w * v * low) / total - mv * mz
        a, b = (vv * zu - uv * zv) / (uu * vv - uv * uv), (uu * zv - uv * zu) / (uu * vv - uv * uv)
        fit = mz + a * (u - mu) + b * (v - mv)
    gap = np.abs(fit - low)
    # Cellar ramps, terraces and garden walls stay.
    trust = np.clip((3.6 - away) / 2.4, 0, 1) * np.clip((1.0 - gap) / 0.4, 0, 1) * np.clip(total * 200, 0, 1)
    out = z.copy()
    out[cut] = (low + (fit - low) * trust + level).astype(z.dtype)
    return out


def terraced(z, roofed, cell=0.5, reach=45):
    """Yards, gardens and ramps near houses are held by walls. The height grid turns each wall into a bank a metre or two
    wide. Here such a step in otherwise even ground stands upright again. roofed: True under roofs."""
    import cv2

    if not roofed.any():
        return z
    near = cv2.distanceTransform((~roofed).astype(np.uint8), cv2.DIST_L2, 5) * cell < reach
    i, j = np.nonzero(near)
    rim = round(5 / cell)
    cut = slice(max(0, i.min() - rim), i.max() + 1 + rim), slice(max(0, j.min() - rim), j.max() + 1 + rim)
    part = z[cut].astype(np.float32)
    level = float(part.mean())
    part = part - level

    def within(a, metres, most):
        size = 2 * round(metres / cell) + 1
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
        return cv2.dilate(a, kernel) if most else cv2.erode(a, kernel)

    low, high = within(part, 1.5, False), within(part, 1.5, True)
    step = high - low
    whole = within(part, 4.0, True) - within(part, 4.0, False)
    # A slope goes on rising farther out, a wall does not.
    alone = np.clip((1.5 - (whole + 0.05) / np.maximum(step, 0.05)) / 0.25, 0, 1) * np.clip((step - 0.4) / 0.2, 0, 1)
    alone = cv2.GaussianBlur(alone, (0, 0), 1.0) * near[cut]
    share = (part - low) / np.maximum(step, 0.05)
    upright = low + step * np.clip((share - 0.5) * 5 + 0.5, 0, 1)
    out = z.copy()
    out[cut] = (part + (upright - part) * alone + level).astype(z.dtype)
    return out


class Walls:
    """Walls that hold the ground. The height grid turns each into a steep bank that would lie in front of the stones.
    Here the ground is low up to the wall's face and high right behind it."""

    def __init__(self, rows):
        """rows: east, north, the way to the higher side (east, north), height of the foot, of the top, thickness."""
        rows = np.asarray(rows, float).reshape(-1, 7)
        self.xy, self.way, self.foot, self.top, self.thick = rows[:, :2], rows[:, 2:4], rows[:, 4], rows[:, 5], rows[:, 6]
        self.tree = cKDTree(self.xy) if len(rows) else None

    def across(self, p, reach=2.6):
        """For each place: the nearest piece of wall (or -1), and how far the place lies behind its face."""
        p = np.asarray(p, float)
        none = np.full(len(p), -1)
        if self.tree is None or not len(p):
            return none, np.zeros(len(p))
        d, i = self.tree.query(p, distance_upper_bound=reach)
        ok = np.isfinite(d)
        i = np.where(ok, i, 0)
        v = p - self.xy[i]
        along = np.abs(v[:, 0] * -self.way[i, 1] + v[:, 1] * self.way[i, 0])
        return np.where(ok & (along < 0.8), i, -1), (v * self.way[i]).sum(1)

    def level(self, p, z):
        """Heights with the ground kept back behind the walls."""
        i, s = self.across(p)
        on = i >= 0
        front = np.minimum(z, self.foot[i] + 0.08 + 0.45 * np.maximum(0, -s)) if len(self.xy) else z
        fade = np.clip((-s - 1.4) / 0.9, 0, 1)
        behind = np.maximum(z, self.top[i] - 0.12 - 0.35 * np.maximum(0, s - self.thick[i])) if len(self.xy) else z
        middle = np.maximum(0.145, self.thick[i] * 0.5) if len(self.xy) else 0
        return np.where(on, np.where(s < middle, front + (z - front) * fade, np.where(s < 2.0, behind, z)), z)

    def sides(self, p):
        """True right in front of a wall, true on the ground right behind it, the way to there, and true up to 3.6 m behind."""
        i, s = self.across(p, 3.6)
        middle = np.maximum(0.145, self.thick[i] * 0.5) if len(self.xy) else 0
        near = (i >= 0) & (np.linalg.norm(np.asarray(p, float) - self.xy[i], axis=1) < 2.6) if len(self.xy) else i >= 0
        way = self.way[np.maximum(i, 0)] if len(self.xy) else np.zeros((len(p), 2))
        return near & (s < middle), near & (s >= middle) & (s < 2.0), way, (i >= 0) & (s >= middle)

    def inside(self, p, front=0.45, back=0.35):
        """True right at a wall, where only its own rows of points may lie."""
        i, s = self.across(p)
        return (i >= 0) & (s > -front) & (s < (self.thick[i] if len(self.xy) else 0) + back)

    def both(self):
        """The points along the foot and those along the top of all walls. Both rows lie inside the stones."""
        return self.xy + self.way * 0.12, self.xy + self.way * np.maximum(0.17, self.thick - 0.10)[:, None]

    def rows(self, box):
        """Points along the foot and the top of the walls inside (left, bottom, side)."""
        left, bottom, side = box
        if self.tree is None:
            return np.empty((0, 2))
        k = np.flatnonzero(((self.xy > (left - 2, bottom - 2)) & (self.xy < (left + side + 2, bottom + side + 2))).all(1))
        return np.vstack([row[k] for row in self.both()])

    def crossings(self, a, b):
        """Where a line to the east or to the north crosses both rows, as shares of its length. Without points there the
        ground on a square's border would run up to the top of a wall in front of it."""
        if self.tree is None:
            return np.zeros(0)
        run = int(abs(b[1] - a[1]) > abs(b[0] - a[0]))
        out = []
        for row in self.both():
            p, q = row[:-1], row[1:]
            off, to = p[:, 1 - run] - a[1 - run], q[:, 1 - run] - a[1 - run]
            k = np.flatnonzero((off * to < 0) & (np.hypot(*(q - p).T) < 1.7))
            at = p[k, run] + (q[k, run] - p[k, run]) * off[k] / (off[k] - to[k])
            out.append((at - a[run]) / (b[run] - a[run]))
        t = np.concatenate(out)
        return t[(t > 0.0005) & (t < 0.9995)]


class Bed:
    """The road and the ground right beside it."""

    def __init__(self, xy, z, wide, deck, stay=None, walls=(), paths=None):
        """wide: metres from the line to the left and to the right edge. deck: 1 on a bridge. stay: how far beyond the
        left and right edge the ground keeps its measured height at once, because a wall stands there. walls: see Walls.
        paths: the raised ground beside the road, see pavements.py."""
        self.xy, self.z, self.wide, self.deck, self.paths, self.beside = xy, z, wide, deck, paths, None
        self.walls = Walls(walls)
        self.stay = np.full((2, len(xy)), 9.0) if stay is None else stay
        self.tree, self.twice = cKDTree(xy), None
        t = np.gradient(xy, axis=0)
        self.along = t / np.maximum(1e-9, np.linalg.norm(t, axis=1, keepdims=True))
        self.right = np.column_stack([self.along[:, 1], -self.along[:, 0]])

    def shared(self):
        """Where another part of the course passes within 30 m, and where the course is on a bridge or right before one."""
        if self.twice is None or self.twice[0] is not self.deck:
            thin = np.arange(0, len(self.xy), 4)
            _, k = cKDTree(self.xy[thin]).query(self.xy[thin], k=min(32, len(thin)), distance_upper_bound=30)
            far = (k < len(thin)) & (np.abs(k - np.arange(len(thin))[:, None]) > 15)
            near = np.convolve(np.repeat(far.any(1), 4)[: len(self.xy)], np.ones(17), "same") > 0
            self.twice = self.deck, near, np.convolve(self.deck > 0, np.ones(17), "same") > 0
        return self.twice[1:]

    def beyond(self, p, i):
        """How far places lie beyond the edge of the asphalt near point i of the course, and the road's height there."""
        v = p - self.xy[i]
        d, s = np.linalg.norm(v, axis=1), (v * self.along[i]).sum(1)
        j = np.clip(i + np.sign(s).astype(int), 0, len(self.xy) - 1)
        t = np.clip(np.abs(s) / np.maximum(1e-6, np.linalg.norm(self.xy[j] - self.xy[i], axis=1)), 0, 1)
        off = np.where((i == 0) | (i == len(self.xy) - 1), d, np.sqrt(np.maximum(0, d * d - s * s)))
        return off - self.wide[self.hand(p, i), i], self.z[i] + (self.z[j] - self.z[i]) * t

    def nearest(self, p):
        """Distance beyond the edge of the asphalt, road height there, whether the road is a bridge there, and the point of
        the course. Of two parts of the course side by side it is the one whose edge is nearest. Where one runs under a
        bridge of the other, the road below shapes the ground."""
        p = np.asarray(p, float)
        d, i = self.tree.query(p)
        beyond, z = self.beyond(p, i)
        near, high = self.shared()
        two = np.flatnonzero((d < 16) & near[i])
        if len(two):
            _, k = self.tree.query(p[two], k=min(48, len(self.xy)))
            other = np.abs(k - i[two][:, None]) > 60
            two, k, other = two[other.any(1)], k[other.any(1)], other[other.any(1)]
            k = np.take_along_axis(k, other.argmax(1)[:, None], 1)[:, 0]
            there, height = self.beyond(p[two], k)
            under = lambda low, top, gap: high[top] & (self.deck[low] == 0) & (self.z[top] > self.z[low] + 2) & (gap < 1.7)  # noqa: E731
            take = under(k, i[two], there) | (there < beyond[two]) & ~under(i[two], k, beyond[two])
            two, k = two[take], k[take]
            i[two], beyond[two], z[two] = k, there[take], height[take]
        return beyond, z, self.deck[i], i

    def hand(self, p, i):
        """0 for places to the left of the road, 1 to the right."""
        return (((p - self.xy[i]) * self.right[i]).sum(1) > 0).astype(int)

    def level(self, p, z):
        """Ground heights with the road cut in: level to 0.45 m beyond the asphalt, natural from 1.7 m on.

        Beside the road it lies 8 cm lower than the asphalt, and deeper underneath, so that nothing pokes through.
        """
        front, behind, way, back = self.walls.sides(p)
        z = self.walls.level(p, z)
        beyond, road, deck, i = self.nearest(p)
        near = beyond < 1.7
        w = np.clip((beyond - 0.45) / 1.25, 0, 1)
        w = w * w * (3 - 2 * w)
        hand = self.hand(p, i)
        bed = road - 0.08 - 0.08 * np.clip(-beyond / np.maximum(1, self.wide[hand, i]), 0, 1)
        # At the foot of a wall the ground must not rise over the road, or it would poke through the asphalt there. Behind
        # a wall that looks at the road it keeps its height.
        held = beyond > self.stay[hand, i]
        looks = (way * self.right[i]).sum(1) * (hand * 2 - 1) > 0.3
        held = np.where(z > bed, held & ~front | behind & looks & (beyond > 0), held)
        w = np.where((deck > 0) & (z < bed) | held, 1, w)
        out = np.where(near, bed + (z - bed) * w, z)
        if self.paths is None:
            return out
        # A pavement lies one kerb higher than the road. Farther in it meets the yard behind it, which goes on level with it.
        # A wall behind it keeps the ground at its own height.
        up, inner = self.paths.lift(p)
        high, kerb = (v[hand, i] for v in self.kerbed())
        w = np.clip((beyond - np.maximum(kerb, 0.1) - 0.9) / 2.2, 0, 1)
        w = w * w * (3 - 2 * w)
        beside = road + up + 0.015 * np.clip(beyond, 0, 3)
        out = np.where((up > 0) & (beyond > -0.4), beside + (z + inner - beside) * w, out)
        beside = road + high + 0.015 * np.clip(beyond, 0, 3)
        level = (up == 0) & (high > 0) & ~(back & looks) & (beyond > np.maximum(kerb, 0.3)) & (beyond < kerb + 3.1)
        out = np.where(level, beside + (z - beside) * w, out)
        # The street goes on up to a kerb that stands farther out.
        return np.where((up == 0) & (beyond < kerb) & (deck == 0), bed, out)

    def kerbed(self):
        """How high the pavement at the left and the right edge is, for every metre of the road, and how far beyond the edge
        it begins. 0 where there is none."""
        if self.beside is None or self.beside[0] is not self.paths:
            reach = np.arange(0.1, 1.4, 0.15)
            up = np.stack([[self.paths.lift(self.xy + self.right * (s * (self.wide[k] + r))[:, None])[0] for r in reach] for k, s in enumerate((-1, 1))])
            first, some = (up > 0).argmax(1), (up > 0).any(1)
            self.beside = self.paths, (np.take_along_axis(up, first[:, None], 1)[:, 0], np.where(some, reach[first], 0.0))
        return self.beside[1]

    def rows(self, box):
        """Points on the bed, on both edges and where the cut ends, for the stretch inside (left, bottom, side)."""
        left, bottom, side = box
        inside = ((self.xy > (left - 12, bottom - 12)) & (self.xy < (left + side + 12, bottom + side + 12))).all(1)
        index = np.flatnonzero(inside)
        if not len(index):
            rows = self.walls.rows(box)
            return np.vstack([rows, self.paths.rows(box)]) if self.paths is not None else rows, index
        bend = np.abs(np.gradient(np.unwrap(np.arctan2(self.along[:, 1], self.along[:, 0]))))
        # Every 2.4 m on a straight, every metre in a hairpin.
        gap = np.clip(0.16 / np.maximum(1e-4, np.convolve(bend, np.ones(5) / 5, "same")), 1, 2.4)
        walk = np.cumsum(1 / gap)
        pick = index[np.diff(np.floor(walk[index]), prepend=-1) != 0]
        rows = []
        for beyond in (None, 0.45, 1.05, 1.75):
            if beyond is None:
                rows.append(self.xy[pick])
                continue
            for hand in (-1, 1):
                p = self.xy[pick] + self.right[pick] * (hand * (self.wide[(hand + 1) // 2, pick] + beyond))[:, None]
                # On the inside of a bend a row can cross the road again.
                rows.append(p[self.nearest(p)[0] > beyond - 0.12])
        rows = np.vstack(rows)
        rows = np.vstack([rows[~self.walls.inside(rows, 0.3, 0.15)], self.walls.rows(box)])
        if self.paths is not None:
            rows = np.vstack([rows[~self.paths.crowded(rows)], self.paths.rows(box)])
        return rows, index

    def crowded(self, p):
        """True where the net must not add points of its own."""
        full = (self.nearest(p)[0] < 2.1) | self.walls.inside(p)
        return full | self.paths.crowded(p) if self.paths is not None else full


def ordered(q, faces):
    """Triangles and points in an order that packs well and draws fast."""
    centre = q[faces].mean(1)
    cell = np.floor(centre / centre.max() * 255.99).astype(np.int64)
    code = np.zeros(len(faces), np.int64)
    for bit in range(8):
        code |= ((cell[:, 0] >> bit) & 1) << (2 * bit) | ((cell[:, 1] >> bit) & 1) << (2 * bit + 1)
    faces = faces[np.argsort(code, kind="stable")]
    _, first, inverse = np.unique(faces.ravel(), return_index=True, return_inverse=True)
    rank = np.argsort(np.argsort(first))
    order = np.argsort(first)
    points = faces.ravel()[first[order]]
    return points, rank[inverse].reshape(-1, 3)
