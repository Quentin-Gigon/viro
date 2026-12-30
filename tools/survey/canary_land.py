"""What grows on Lanzarote and the low stone walls that keep the wind off it, from the aerial photos of 2024.

In the infrared photo every plant is a bright spot on dark ground. On the ash of La Geria each vine has a pit with a
crescent of lava stones on its windward side, which shows as a thin bright line in the daylight photo.
"""

import math

import cv2
import numba
import numpy as np

import daylight

CELL = 0.2  # metres per pixel in both photos
TILE, RIM = 250, 8


def views(survey, left, bottom, size=TILE, rim=RIM):
    """(brightness, infrared above red, greenness) of a tile with its rim, north at the top."""
    box = (left - rim, bottom - rim, left + size + rim, bottom + size + rim)
    n = round((size + 2 * rim) / CELL)
    day = survey.survey_photo(box, (n, n))
    red = survey.survey_photo(box, (n, n), "CIR").astype(np.float32)
    more = red[..., 0] - red[..., 1]
    return day, more, more / np.maximum(red[..., 0] + red[..., 1], 14)


def plants(more, green):
    """[(row, column, radius)] in metres from the upper left corner of the tile's rim: every single plant."""
    from scipy.ndimage import maximum_filter

    soft = cv2.GaussianBlur(more, (0, 0), 1.3)
    share = cv2.GaussianBlur(green, (0, 0), 1.6)
    on = ((soft > 6.5) & (share > 0.085)).astype(np.uint8)
    on = cv2.morphologyEx(on, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    if not on.any():
        return np.zeros((0, 4))
    inner = cv2.distanceTransform(on, cv2.DIST_L2, 5)
    inner = cv2.GaussianBlur(inner, (0, 0), 1.2)
    # A wide crown has one middle, not one for each branch.
    peak = (inner == maximum_filter(inner, 5)) & (inner > 0.9)
    i, j = np.nonzero(peak)
    r = inner[i, j]
    order = np.argsort(-r, kind="stable")
    keep = _apart(i[order].astype(np.float64), j[order].astype(np.float64), r[order].astype(np.float64), on.shape[0])
    i, j, r = (v[order][keep] for v in (i, j, r))
    # The area that is nearer to this plant than to any other says how wide it is.
    from scipy.spatial import cKDTree

    a, b = np.nonzero(on)
    owner = cKDTree(np.column_stack([i, j])).query(np.column_stack([a, b]))[1]
    area = np.bincount(owner, minlength=len(i))
    y, x = np.bincount(owner, a, len(i)) / np.maximum(area, 1), np.bincount(owner, b, len(i)) / np.maximum(area, 1)
    strong = np.bincount(owner, soft[a, b], len(i)) / np.maximum(area, 1)
    ok = area > 8
    return np.column_stack([(y + 0.5) * CELL, (x + 0.5) * CELL, np.sqrt(area / math.pi) * CELL, strong])[ok]


@numba.njit(cache=True)
def _apart(i, j, r, size):
    """Middles from the widest down, none inside a wider one."""
    keep = np.zeros(len(i), np.bool_)
    cell = 8
    grid = [[-1] for _ in range((size // cell + 1) ** 2)]
    wide = size // cell + 1
    for n in range(len(i)):
        a, b = int(i[n]) // cell, int(j[n]) // cell
        free = True
        for u in range(max(0, a - 4), min(wide, a + 5)):
            for v in range(max(0, b - 4), min(wide, b + 5)):
                for k in grid[u * wide + v]:
                    if k >= 0 and (i[k] - i[n]) ** 2 + (j[k] - j[n]) ** 2 < (0.62 * r[k] + 0.62 * r[n]) ** 2 + 4:
                        free = False
        if free:
            keep[n] = True
            grid[a * wide + b].append(n)
    return keep


WAYS = 48  # directions round a circle
SPAN = 9  # an arc of stones covers at least this many of them to both sides of its middle: 142 degrees


@numba.njit(cache=True, parallel=True)
def _circles(v, rows, cols, radii, ways, cap):
    """The best arc of bright stones round each middle: (score, radius, direction of its middle, how much of it shows)."""
    out = np.zeros((len(rows), 4), np.float32)
    sin = np.array([math.sin(2 * math.pi * k / WAYS) for k in range(WAYS)])
    cos = np.array([math.cos(2 * math.pi * k / WAYS) for k in range(WAYS)])
    height, width = v.shape
    n_ = 2 * SPAN + 1
    for n in numba.prange(len(rows)):
        line = np.zeros(WAYS, np.float32)
        for r in radii:
            for k in range(WAYS):
                total = 0.0
                for off, weight in ((0.0, 1.0), (-3.0, -0.5), (3.0, -0.5)):
                    a, b = rows[n] + sin[k] * (r + off), cols[n] + cos[k] * (r + off)
                    i, j = int(a), int(b)
                    if i < 0 or j < 0 or i >= height - 1 or j >= width - 1:
                        continue
                    s, t = a - i, b - j
                    total += weight * ((v[i, j] * (1 - t) + v[i, j + 1] * t) * (1 - s) + (v[i + 1, j] * (1 - t) + v[i + 1, j + 1] * t) * s)
                line[k] = max(-0.1, min(cap, total))
            for k in ways:
                run, seen = 0.0, 0
                for q in range(k - SPAN, k + SPAN + 1):
                    run += line[q % WAYS]
                    seen += line[q % WAYS] > 0.3 * cap
                # The inside of a pit is even. Rough lava has bright and dark spots everywhere.
                rest = 0.0
                for q in range(k + SPAN + 4, k - SPAN - 4 + WAYS + 1):
                    rest += max(0.0, line[q % WAYS])
                score = run / n_ - 0.35 * rest / (WAYS - n_ - 7)
                if score > out[n, 0]:
                    out[n, 0], out[n, 1], out[n, 2], out[n, 3] = score, r, k, seen / n_
    return out


@numba.njit(cache=True)
def _reach(v, row, col, r, way, cap):
    """How far the stones go to both sides of the middle of an arc, in directions."""
    height, width = v.shape
    out = np.zeros((len(row), 2), np.float32)
    for n in range(len(row)):
        for side in (-1, 1):
            last, gap = 4, 0
            for q in range(5, 22):
                a = 2 * math.pi * (way[n] + side * q) / WAYS
                total = 0.0
                for off, weight in ((0.0, 1.0), (-3.0, -0.5), (3.0, -0.5)):
                    i, j = int(row[n] + math.sin(a) * (r[n] + off) + 0.5), int(col[n] + math.cos(a) * (r[n] + off) + 0.5)
                    if 0 <= i < height and 0 <= j < width:
                        total += weight * v[i, j]
                if total > 0.28 * cap:
                    last, gap = q, 0
                else:
                    gap += 1
                    if gap > 3:
                        break
            out[n, (side + 1) // 2] = last
    return out


def contrast(day):
    """Logarithm of the brightness against that of the surroundings. Thin bright lines stand out."""
    value = np.log(daylight.linear(day) @ daylight.WEIGHT + 0.004)
    return np.clip(value - cv2.GaussianBlur(value, (0, 0), 7), -0.7, 0.7).astype(np.float32)


def crescents(v, on):
    """All arcs of stones in a tile: (row, column, radius, direction of the middle, spans before and after it, score).

    v: `contrast`, in which the stones of what has been found are taken out. on: True where vines grow. Rows, columns and radii in metres from the upper left corner of the rim, angles in
    radians, 0 to the east and growing to the south. The stones stand on the side that the wind comes from, so between
    north-west and east.
    """
    cap = 0.5
    ways = np.arange(-20, 4) % WAYS  # from north-west by north to a little south of east
    i, j = np.nonzero(on[1::2, 1::2])
    if not len(i):
        return np.zeros((0, 7))
    i, j = i * 2.0 + 1, j * 2.0 + 1
    parts = []
    for few in np.split(np.arange(6.0, 17.1, 1.0), 6):  # so that a place can be the middle of circles of several sizes
        found = _circles(v, i, j, few, ways, cap)
        good = (found[:, 0] > LEAST) & (found[:, 3] > 0.7)
        parts.append(np.column_stack([i, j, found])[good])
    found = np.concatenate(parts)
    order = np.argsort(-found[:, 2] * np.sqrt(found[:, 3]), kind="stable")
    found = found[order]
    found = found[(found[:, 3] > 7.6) | (found[:, 2] > 0.38)]
    left = v.copy()
    kept = _claim(left, found, cap, LEAST)
    best = found[kept]
    if not len(best):
        return np.zeros((0, 7))
    # Once more around each of them, in steps half as wide.
    for a in (-1.0, 0.0, 1.0):
        for b in (-1.0, 0.0, 1.0):
            for c in (-0.5, 0.0, 0.5):
                here = np.zeros((len(best), 4), np.float32)
                for r in np.unique(found[kept][:, 3]):
                    k = np.flatnonzero(found[kept][:, 3] == r)
                    here[k] = _circles(v, found[kept][k, 0] + a, found[kept][k, 1] + b, np.array([r + c]), ways, cap)
                more = here[:, 0] > best[:, 2]
                best[more] = np.column_stack([found[kept][:, 0] + a, found[kept][:, 1] + b, here])[more]
    span = _reach(v, best[:, 0], best[:, 1], best[:, 3], best[:, 4], cap)
    v[:] = left
    turn = 2 * math.pi / WAYS
    return np.column_stack([(best[:, 0] + 0.5) * CELL, (best[:, 1] + 0.5) * CELL, best[:, 3] * CELL, best[:, 4] * turn, span * turn, best[:, 2]])


LEAST = 0.20  # an arc has to be brighter than its surroundings by this much on average


@numba.njit(cache=True)
def _claim(v, found, cap, least):
    """Take the clearest arc, then the next one that is still clear without the stones of the arcs before it."""
    keep = np.zeros(len(found), np.bool_)
    height, width = v.shape
    cell = 16
    wide = max(height, width) // cell + 1
    grid = [[-1] for _ in range(wide * wide)]
    for n in range(len(found)):
        row, col, score, r, k0 = found[n, 0], found[n, 1], found[n, 2], found[n, 3], int(found[n, 4])
        a, b = int(row) // cell, int(col) // cell
        free = True
        for u in range(max(0, a - 2), min(wide, a + 3)):
            for w in range(max(0, b - 2), min(wide, b + 3)):
                for k in grid[u * wide + w]:
                    if k >= 0 and (found[k, 0] - row) ** 2 + (found[k, 1] - col) ** 2 < (0.6 * (found[k, 3] + r)) ** 2:
                        free = False
        if not free:
            continue
        run, seen = 0.0, 0
        for q in range(k0 - SPAN, k0 + SPAN + 1):
            angle = 2 * math.pi * q / WAYS
            total = 0.0
            for off, weight in ((0.0, 1.0), (-3.0, -0.5), (3.0, -0.5)):
                i, j = int(row + math.sin(angle) * (r + off) + 0.5), int(col + math.cos(angle) * (r + off) + 0.5)
                if 0 <= i < height and 0 <= j < width:
                    total += weight * v[i, j]
            total = max(-0.1, min(cap, total))
            run += total
            seen += total > 0.3 * cap
        if run / (2 * SPAN + 1) < max(least, 0.72 * score) or seen < 0.66 * (2 * SPAN + 1):
            continue
        keep[n] = True
        grid[a * wide + b].append(n)
        steps = int(2 * math.pi * r) + 1
        for q in range(steps):
            angle = 2 * math.pi * q / steps
            away = (angle * WAYS / (2 * math.pi) - k0 + WAYS / 2) % WAYS - WAYS / 2
            if abs(away) > SPAN + 5:
                continue
            for off in (-2, -1, 0, 1, 2):
                i, j = int(row + math.sin(angle) * (r + off) + 0.5), int(col + math.cos(angle) * (r + off) + 0.5)
                if 0 <= i < height and 0 <= j < width:
                    v[i, j] = min(v[i, j], 0.0)
    return keep


LINES = 36  # directions of straight walls, over half a circle


@numba.njit(cache=True, parallel=True)
def _straight(v, rows, cols, half, cap):
    """The best straight line of stones through each place: (score, direction, how much of it shows)."""
    out = np.zeros((len(rows), 3), np.float32)
    height, width = v.shape
    n_ = 2 * half + 1
    for n in numba.prange(len(rows)):
        for k in range(LINES):
            sin, cos = math.sin(math.pi * k / LINES), math.cos(math.pi * k / LINES)
            run, seen = 0.0, 0
            for q in range(-half, half + 1):
                a, b = rows[n] + sin * q, cols[n] + cos * q
                total = 0.0
                for off, weight in ((0.0, 1.0), (-3.2, -0.5), (3.2, -0.5)):
                    i, j = int(a + cos * off + 0.5), int(b - sin * off + 0.5)
                    if 0 <= i < height and 0 <= j < width:
                        total += weight * v[i, j]
                total = max(-0.1, min(cap, total))
                run += total
                seen += total > 0.3 * cap
            if run / n_ > out[n, 0]:
                out[n, 0], out[n, 1], out[n, 2] = run / n_, k, seen / n_
    return out


@numba.njit(cache=True)
def _lay(v, found, half, cap, least):
    """Take the clearest line as far as its stones go, then the next one. Returns both ends of each."""
    height, width = v.shape
    out = []

    def shows(a, b, sin, cos):
        total = 0.0
        for off, weight in ((0.0, 1.0), (-3.2, -0.5), (3.2, -0.5)):
            i, j = int(a + cos * off + 0.5), int(b - sin * off + 0.5)
            if 0 <= i < height and 0 <= j < width:
                total += weight * v[i, j]
        return max(-0.1, min(cap, total))

    for n in range(len(found)):
        row, col, score, k = found[n, 0], found[n, 1], found[n, 2], found[n, 3]
        sin, cos = math.sin(math.pi * k / LINES), math.cos(math.pi * k / LINES)
        run = 0.0
        for q in range(-half, half + 1):
            run += shows(row + sin * q, col + cos * q, sin, cos)
        if run / (2 * half + 1) < max(least, 0.75 * score):
            continue
        ends = [0, 0]
        for side in (0, 1):
            way = 2 * side - 1
            a, b, last, gap, q = row, col, half, 0, half
            # It may bend a little on its way: look for the stones to both sides.
            a, b = row + sin * way * half, col + cos * way * half
            while gap < 7 and q < 160:
                q += 1
                best, at = -1.0, 0.0
                for off in (0.0, -0.6, 0.6):
                    s_ = shows(row + sin * way * q + cos * off, col + cos * way * q - sin * off, sin, cos)
                    if s_ > best:
                        best, at = s_, off
                if best > 0.3 * cap:
                    last, gap = q, 0
                else:
                    gap += 1
            ends[side] = last
        out.append((row - sin * ends[0], col - cos * ends[0], row + sin * ends[1], col + cos * ends[1], run / (2 * half + 1)))
        for q in range(-ends[0] - 1, ends[1] + 2):
            for off in (-2.0, -1.0, 0.0, 1.0, 2.0):
                i, j = int(row + sin * q + cos * off + 0.5), int(col + cos * q - sin * off + 0.5)
                if 0 <= i < height and 0 <= j < width:
                    v[i, j] = min(v[i, j], 0.0)
    return out


def straight(v, on, least=0.24, half=11):
    """Straight walls in a tile, as (row, column, row, column, score) in metres. Takes their stones out of v."""
    i, j = np.nonzero(on[1::2, 1::2])
    if not len(i):
        return np.zeros((0, 5))
    i, j = i * 2.0 + 1, j * 2.0 + 1
    found = _straight(v, i, j, half, 0.5)
    good = (found[:, 0] > least) & (found[:, 2] > 0.75)
    found = np.column_stack([i, j, found])[good]
    if not len(found):
        return np.zeros((0, 5))
    found = found[np.argsort(-found[:, 2], kind="stable")]
    out = np.array(_lay(v, found, half, 0.5, least)).reshape(-1, 5)
    out[:, :4] = (out[:, :4] + 0.5) * CELL
    return out


def hide(v, line, wide=2):
    """Take the stones of a wall that is known already out of the picture. Returns how clearly they showed.

    line: (row, column) in metres.
    """
    p = np.asarray(line) / CELL - 0.5
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    at = np.arange(0, d[-1] + 0.5, 1.0)
    q = np.column_stack([np.interp(at, d, p[:, k]) for k in (0, 1)])
    t = np.gradient(q, axis=0) if len(q) > 1 else np.zeros_like(q)
    t /= np.maximum(1e-9, np.linalg.norm(t, axis=1, keepdims=True))
    side = np.column_stack([-t[:, 1], t[:, 0]])
    pick = lambda off: v[tuple(np.clip(np.rint(q + side * off).astype(int), 0, np.array(v.shape) - 1).T)]  # noqa: E731
    lines = {off: pick(off) - (pick(off - 3.2) + pick(off + 3.2)) / 2 for off in np.arange(-5, 5.1, 1.0)}
    best = max(lines, key=lambda k: np.clip(lines[k], -0.1, 0.5).mean())
    score = float(np.clip(lines[best], -0.1, 0.5).mean())
    for off in np.arange(-wide, wide + 0.1, 1.0) + best:
        i, j = np.clip(np.rint(q + side * off).astype(int), 0, np.array(v.shape) - 1).T
        v[i, j] = np.minimum(v[i, j], 0)
    return score, float(best) * CELL, side[0] if len(side) else np.zeros(2)
