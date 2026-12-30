"""What stands along both edges of a road: retaining walls, parapets, rails and rows of posts.

Maps hardly know them. The height grids show walls and parapets, and posts repeat in the aerial photo at even distances.
"""

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d, map_coordinates, maximum_filter1d, median_filter, minimum_filter1d, uniform_filter1d

import daylight
import road as roads

ROW = 0.5  # metres along the road
OUT = np.arange(-0.75, 7.01, 0.25)  # metres beyond the edge of the asphalt
WALL = {"up": 0.9, "down": -1.1}  # a step in the ground at least this high, in metres


def spots(c, hand, d, out):
    """Places beside the road: rows along it, columns outwards from its edge. out may differ from row to row."""
    line = np.column_stack([np.interp(d, c.d, c.xy[:, k]) for k in (0, 1)])
    right = np.column_stack([np.interp(d, c.d, c.bed.right[:, k]) for k in (0, 1)])
    right /= np.maximum(1e-6, np.linalg.norm(right, axis=1, keepdims=True))
    edge = np.load(c.edges_file)[(hand + 1) // 2]
    edge = np.interp(d, np.arange(len(edge)) * 0.25, gaussian_filter1d(edge, 6, mode="nearest"))
    return line[:, None] + right[:, None] * hand * (edge[:, None] + (out if np.ndim(out) == 2 else out[None]))[..., None]


def read(survey, at, rim=4):
    """Bare ground and whatever stands on it at many places, read in squares of 500 m."""
    low, high = np.full(at.shape[:2], np.nan, np.float32), np.full(at.shape[:2], np.nan, np.float32)
    side = 500
    for e, n in np.unique(np.floor(at.reshape(-1, 2) / side).astype(int), axis=0):
        inside = (np.floor(at[..., 0] / side) == e) & (np.floor(at[..., 1] / side) == n)
        x0, y1 = e * side - rim, n * side + side + rim
        box = (x0, n * side - rim, e * side + side + rim, y1)
        q = at[inside]
        where = [(y1 - q[:, 1]) / 0.5 - 0.5, (q[:, 0] - x0) / 0.5 - 0.5]
        ground = survey.heights(*box)
        low[inside] = map_coordinates(ground, where, order=1, mode="nearest")
        high[inside] = map_coordinates(np.fmax(survey.surface(*box), ground), where, order=1, mode="nearest")
    return low, high


def runs(on, shortest):
    """Stretches of True, as pairs of row numbers. The last row belongs to them."""
    steps = np.flatnonzero(np.diff(np.r_[0, on.astype(np.int8), 0]))
    return [(a, b - 1) for a, b in zip(steps[::2], steps[1::2]) if b - a >= shortest]


def closed(on, gap):
    """Fill gaps of up to `gap` rows."""
    return cv2.morphologyEx(on.astype(np.uint8)[:, None], cv2.MORPH_CLOSE, np.ones((gap | 1, 1), np.uint8))[:, 0] > 0


def steady(offset, there, window):
    """How much an offset wanders inside a window, about its own slow drift. Man-made edges keep their line."""
    rows = np.arange(len(offset))
    known = np.where(there, offset, np.nan)
    ok = np.isfinite(known)
    if ok.sum() < 2:
        return np.full(len(offset), 9.0)
    filled = np.interp(rows, rows[ok], known[ok])
    drift = gaussian_filter1d(filled, window / 3, mode="nearest")
    return np.sqrt(uniform_filter1d((filled - drift) ** 2, window, mode="nearest"))


def step(low, least=0.95):
    """The step that matters in each profile: (rise, first column, last column). low: rows × columns, above the road.

    Where one step stands above another, the one near the road counts, and the line that goes on from row to row.
    """
    slope = (low[:, 2:] - low[:, :-2]) / (2 * (OUT[1] - OUT[0]))  # over half a metre
    rows, cols = slope.shape
    rise = np.zeros(rows)
    first, last = np.zeros(rows, int), np.zeros(rows, int)
    options = [[] for _ in range(rows)]
    for sign in (1, -1):
        steep = sign * slope > least
        steep[:, OUT[1:-1] > 5.2] = False
        for i in np.flatnonzero(steep.any(1)):
            for a, b in runs(steep[i], 1):
                options[i].append((low[i, b + 2] - low[i, a], a, b + 2))
    # The best way through all rows. State 0 is "no step here".
    best, came = [0.0], []
    before = []
    for row in options:
        now, back = [], []
        k = max(range(len(best)), key=lambda j: best[j] - (0.15 if j else 0))
        now.append(best[k] - (0.15 if k else 0))
        back.append(k)
        for r, a, b in row:
            face = OUT[a] + OUT[b]
            most, way = best[0] - 0.15, 0
            for j, (r2, a2, b2) in enumerate(before, 1):
                v = best[j] - 0.4 * min(5.0, abs(face - OUT[a2] - OUT[b2])) - (1.0 if r * r2 < 0 else 0)
                if v > most:
                    most, way = v, j
            now.append(most + max(0.05, abs(r) - 0.5 * max(0.0, OUT[a])))
            back.append(way)
        top = max(now)
        best, before = [v - top for v in now], row
        came.append(back)
    k = int(np.argmax(best))
    for i in range(rows - 1, -1, -1):
        if k:
            rise[i], first[i], last[i] = options[i][k - 1]
        k = came[i][k]
    return rise, first, last


def grown(a, b, face, low_rise, low_face, stop):
    """A wall goes on at both ends for as long as there is a low step on the same line. stop: rows it must not reach."""
    ends = []
    for at, way, limit in ((a, -1, stop[0]), (b, 1, stop[1])):
        line = face[at]
        while abs(at - (a if way < 0 else b)) < 30 and at + way != limit and 0 <= at + way < len(face):
            if low_rise[at + way] < 0.35 or abs(low_face[at + way] - line) > 0.5:
                break
            at += way
            line += 0.3 * (low_face[at] - line)
        ends.append(at)
    return ends


def even(top, rows):
    """The top of a wall without the humps and gaps, up to `rows` long, that come from the slope above it."""
    n = min(rows, len(top) - 1)
    if n < 2:
        return top
    v = np.pad(top, n, mode="reflect", reflect_type="odd")
    gap = max(2, n // 3)
    v = minimum_filter1d(maximum_filter1d(v, gap | 1), gap | 1)
    v = maximum_filter1d(minimum_filter1d(v, n | 1), n | 1)
    return gaussian_filter1d(v, max(1.0, n / 8))[n:-n]


def walls(low, d):
    """Retaining walls: [(up or down, first row, last row, offset of the face, height of its foot, of its top)]."""
    rise, first, last = step(low)
    small, small_first, small_last = step(low, 0.6)
    out = []
    rows = np.arange(len(low))
    for name, least in WALL.items():
        there = rise > least if least > 0 else rise < least
        face = (OUT[first] + OUT[last]) / 2
        near = OUT[first] < (3.4 if name == "up" else 2.6)
        wander = steady(face, there & near, 24)
        share = uniform_filter1d((there & near) * 1.0, 24, mode="nearest")
        tall = np.abs(rise)
        solid = there & near & (wander < 0.34) & (share > 0.72)
        steepness = tall / np.maximum(0.25, OUT[last] - OUT[first])
        solid &= uniform_filter1d(np.where(there, steepness, 0), 24, mode="nearest") > 1.15
        solid = closed(solid, 9)
        some = runs(solid, 12)
        for number, (a, b) in enumerate(some):
            if (there[a : b + 1] & near[a : b + 1]).sum() < 6:
                continue
            stop = some[number - 1][1] + 2 if number else -1, some[number + 1][0] - 2 if number + 1 < len(some) else len(low)
            a0, b0 = a, b
            a, b = grown(a, b, face, small * np.sign(least), (OUT[small_first] + OUT[small_last]) / 2, stop)
            k = np.arange(a, b + 1)
            core = (k >= a0) & (k <= b0)
            ok = np.where(core, there[k] & near[k], True)
            pick = lambda v, w: np.interp(k, k[ok], np.where(core, v[k], w[k])[ok])  # noqa: E731,B023
            smooth = lambda v: gaussian_filter1d(median_filter(v, 9, mode="nearest"), 2, mode="nearest")  # noqa: E731
            inner, outer = smooth(pick(OUT[first], OUT[small_first])), smooth(pick(OUT[last], OUT[small_last]))
            zi, zo = smooth(pick(low[rows, first], low[rows, small_first])), smooth(pick(low[rows, last], low[rows, small_last]))
            if name == "up":
                # The height grid is blurred and rises well before the stones do. The foot of a wall lies about level with
                # the road, or on the bank in front of it, and runs on evenly.
                zi = np.minimum(zi, 0.12 + 0.25 * np.maximum(0, inner - 0.3))
                zi = gaussian_filter1d(minimum_filter1d(zi, 17, mode="nearest"), 4, mode="nearest")
                zo = np.maximum(even(zo, 24), zi + 0.3)
            out.append((name, a, b, inner, outer, zi, zo))
    return out


def standing(c, hand, d, low):
    """`walls` without the banks where grass grows: green in the photo, and nowhere as steep as stones can stand. What is
    very steep somewhere in almost every profile is a wall, even below trees."""
    slope = np.abs(low[:, 2:] - low[:, :-2]) / (2 * (OUT[1] - OUT[0]))
    out = []
    for wall in walls(low, d):
        name, a, b, inner, outer, _, _ = wall
        rows = np.arange(a, b + 1)
        inside = (OUT[None, 1:-1] > inner[:, None] - 0.3) & (OUT[None, 1:-1] < outer[:, None] + 0.3)
        sharp = np.median(np.where(inside, slope[rows], 0).max(1))
        colour = daylight.linear(roads.sample(c.survey, spots(c, hand, d[rows], inner[:, None] + (outer - inner)[:, None] * np.linspace(0, 1, 5))))
        red, green, blue = np.median(colour.reshape(-1, 3), 0)
        lit = max(red, green, blue) > 0.05  # colours say little in deep shade
        grassy = green > 1.12 * max(red, blue) or green > 1.03 * red and red > 1.45 * blue
        least = 1.5 if not lit or grassy and name == "down" else 1.75 if grassy else 1.25
        if name == "up" and np.median(outer - inner) > 2.4:
            least = max(least, 1.7)  # high and evenly steep: the slope itself
        if sharp > least:
            out.append(wall)
    return out


def ledge(low, high):
    """A parapet or rail: how high something stands on the edge, above the road and above the ground behind it."""
    band = (OUT > -0.3) & (OUT < 1.6)
    behind = low[:, (OUT > 2.0) & (OUT < 3.0)].min(1)
    k = np.argmax(np.where(band, high, -99), 1)
    top = high[np.arange(len(high)), k]
    free = top - np.maximum(behind, low[:, 0])
    return np.where((behind < 0.25) & (top < 1.7), np.minimum(top, free), 0), OUT[k]


FINE = 0.1
BAND = np.arange(-2.6, 2.41, 0.1)  # metres beyond the edge, for the photo


def pictures(c, hand, d):
    """The photo beside the edge, 0.1 m a row and a column: brightness, and how colourful it is."""
    out = np.zeros((len(d), len(BAND), 3), np.uint8)
    for a in range(0, len(d), 6000):  # 600 m at a time
        at = spots(c, hand, d[a : a + 6000], BAND)
        out[a : a + 6000] = roads.sample(c.survey, at)
    light = daylight.linear(out)
    return light @ daylight.WEIGHT, light.max(-1) / np.maximum(light.min(-1), 0.004)


def pale(value, vivid):
    """Bright narrow strips along the edge, of stone or concrete: (inner, outer, how sure) for every ROW."""
    n = round(ROW / FINE)
    rows = len(value) // n
    v = np.median(value[: rows * n].reshape(rows, n, -1), 1)
    g = np.median(vivid[: rows * n].reshape(rows, n, -1), 1)
    v = median_filter(v, size=(9, 1), mode="nearest")  # 4.5 m: posts and their shadows drop out
    g = median_filter(g, size=(9, 1), mode="nearest")
    road = np.median(v[:, (BAND > -2.3) & (BAND < -0.9)], 1)
    road = median_filter(road, 41, mode="nearest")[:, None]
    grey = np.clip((1.75 - g) / 0.3, 0, 1)
    bright = np.clip((v / np.maximum(road, 0.02) - 1.06) / 0.22, 0, 1) * grey
    inside = (BAND > -0.75) & (BAND < 1.55)
    score = np.where(inside, bright, 0)
    # The best strip is 0.3 to 0.7 m wide with darker ground on both sides.
    wide = 5
    mean = uniform_filter1d(score, wide, axis=1, mode="constant")
    sides = np.minimum(np.roll(v, 5, 1), np.roll(v, -5, 1)) / np.maximum(uniform_filter1d(v, 3, axis=1), 0.01)
    gain = mean * np.clip((1.02 - sides) / 0.12, 0, 1)
    way = roads.follow(0.4 - gain + 0.02 * np.abs(BAND)[None], 0.25)
    k = np.arange(rows)
    strength = gain[k, way]
    share = uniform_filter1d((strength > 0.4) * 1.0, 15, mode="nearest")
    on = closed(share > 0.55, 11)
    width = np.zeros(rows)
    for i in np.flatnonzero(on):
        j = way[i]
        a = b = j
        while a > 0 and score[i, a - 1] > 0.35 and j - a < 6:
            a -= 1
        while b < len(BAND) - 1 and score[i, b + 1] > 0.35 and b - j < 6:
            b += 1
        width[i] = (b - a + 1) * FINE
    return on, BAND[way], median_filter(width, 25, mode="nearest"), v


def shine(value, rows, off):
    """Where a line along the edge is brighter than the ground on both sides of it, as a steel rail is in the photo.
    rows: numbers of rows ROW metres apart, off: metres beyond the edge."""
    row = np.minimum(np.round(rows * ROW / FINE).astype(int), len(value) - 1)
    at = lambda x: value[row, np.clip(np.round((off + x - BAND[0]) / FINE).astype(int), 0, len(BAND) - 1)]  # noqa: E731
    line, inner, outer = (at(-0.1) + at(0) + at(0.1)) / 3, *(np.min([at(s * x) for x in (0.3, 0.4, 0.5)], 0) for s in (-1, 1))
    return (line > 1.12 * (inner + outer) / 2) & (line > 1.06 * np.maximum(inner, outer))


def posts(value, d):
    """Rows of posts: [(metres along, offsets, distance between two, how clear)]. They repeat evenly in the photo."""
    v = np.log(value + 0.01)
    v = v - gaussian_filter1d(v, 12, axis=0)
    v = v / np.maximum(1e-6, np.sqrt(uniform_filter1d(v * v, 400, axis=0, mode="nearest")))
    v = np.clip(v, -3, 3)
    columns = np.flatnonzero((BAND > -0.45) & (BAND < 1.65))
    window, hop = 480, 120
    marks = []
    for a in range(0, max(1, len(v) - window + 1), hop):
        part = v[a : a + window][:, columns]
        part = (part + np.roll(part, 1, 1) + np.roll(part, -1, 1)) / 3
        f = np.fft.rfft(part, 1024, axis=0)
        same = np.fft.irfft(np.abs(f) ** 2, axis=0)[:130]
        same = same / np.maximum(1e-6, same[:1])
        # Even distances show at once, twice and three times the lag.
        lags = np.arange(26, 62)
        total = np.stack([same[lags], same[np.minimum(129, 2 * lags)]], -1).mean(-1)
        i, j = np.unravel_index(total.argmax(), total.shape)
        if total[i, j] < 0.2 or same[lags[i], j] < 0.24:
            continue
        lag, column = lags[i], columns[j]
        line = -part[:, j]  # posts are dark spots: we see their shadow
        best = max(range(lag), key=lambda s: line[s::lag].mean())
        if line[best::lag].mean() < 0.55:
            continue
        for k in range(best, window, lag):
            near = slice(max(0, k - 4), min(window, k + 5))
            q = near.start + int(np.argmax(line[near]))
            if line[q] > 0.3:
                marks.append((a + q, column, lag, float(total[i, j])))
    # The windows overlap, so most posts have been found several times.
    marks.sort()
    out = []
    for m in marks:
        if out and m[0] - out[-1][-1][0] < 9:
            out[-1].append(m)
        else:
            out.append([m])
    found = []
    for group in out:
        g = np.array(group)
        if len(g) > 1:
            found.append((float(np.median(g[:, 0])) * FINE + d[0], float(BAND[int(np.median(g[:, 1]))]), float(np.median(g[:, 2])) * FINE, len(g)))
    # A post stands in a row of posts.
    at = np.array([f[0] for f in found]) if found else np.zeros(0)
    keep = [f for f in found if ((np.abs(at - f[0]) < 4.4 * f[2] + 0.5).sum() > 4)]
    return keep
