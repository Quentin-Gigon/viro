"""The rows of a vineyard, one by one, as the aerial photo shows them.

Vines stand in rows 1 to 2.5 m apart, and every plot has its own direction. A window of 10 m holds enough rows to
measure direction, distance and place of the rows from their waves in the photo. The waves of neighbouring windows are
joined to one smooth field per plot, and a row runs wherever that field passes a whole number.
"""

import heapq
import math

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter, gaussian_filter1d, map_coordinates

import daylight
import pack

CELL = 0.2  # metres per pixel of the photo
WINDOW, STEP = 52, 15  # pixels: size of a window, and from one to the next
PAD = 128
CLOSE, WIDE = 0.95, 2.7  # metres between rows
SURE, FAINT = 0.17, 0.08  # share of what waves there are at such distances that the rows must have, and next to clear rows


def contrast(photo):
    """What tells a row from the ground beside it: leaves are greener, and the shade beside them is dark."""
    light = daylight.linear(photo)
    value = light @ daylight.WEIGHT
    green = (light[..., 1] - 0.5 * (light[..., 0] + light[..., 2])) / np.maximum(value, 0.01)
    out = []
    for v in (green, np.log(np.maximum(value, 0.004))):
        v = v.astype(np.float32)
        v = v - daylight.blur(v, 7)
        v = v / np.maximum(np.sqrt(daylight.blur(np.minimum(v * v, 9 * np.median(v * v)), 25)), 1e-3)
        out.append(np.clip(v, -2.2, 2.2))  # walls and paths stand out far more than any row
    return out


def waves(signals, mask):
    """The strongest wave in every window: [row, column, along x, along y, phase, strength], waves per pixel.

    The phase says where the rows are greenest.
    """
    from scipy import fft

    hann = np.outer(np.hanning(WINDOW), np.hanning(WINDOW)).astype(np.float32)
    # Only waves as long as rows are apart are looked at: `most` steps to each side of the middle of the spectrum.
    most = math.ceil(PAD * CELL / CLOSE) + 2
    fx, fy = np.meshgrid(np.arange(most + 1) / PAD, np.arange(-most, most + 1) / PAD)
    size = np.hypot(fx, fy)
    band = (size > CELL / WIDE) & (size < CELL / CLOSE)
    windows = lambda v: np.lib.stride_tricks.sliding_window_view(v, (WINDOW, WINDOW))[::STEP, ::STEP]  # noqa: E731
    share = np.pad(mask, ((1, 0), (1, 0))).astype(np.int32).cumsum(0).cumsum(1)
    share = share[WINDOW:, WINDOW:] - share[:-WINDOW, WINDOW:] - share[WINDOW:, :-WINDOW] + share[:-WINDOW, :-WINDOW]
    share = share[::STEP, ::STEP] / WINDOW**2
    lattice = np.full(share.shape, -1)
    spots = np.argwhere(share >= 0.4)
    if not len(spots):
        return np.zeros((0, 6)), lattice
    lattice[spots[:, 0], spots[:, 1]] = np.arange(len(spots))
    power = np.zeros((len(spots), *size.shape), np.float32)
    for a in range(0, len(spots), 256):
        i, j = spots[a : a + 256].T
        weight = windows(mask)[i, j] * hann
        for s in signals:
            part = windows(s)[i, j]
            part = (part - ((part * weight).sum((1, 2)) / weight.sum((1, 2)))[:, None, None]) * weight
            waves_ = fft.rfft2(part, (PAD, PAD))[..., : most + 1]
            power[a : a + 256] += np.abs(np.concatenate([waves_[:, -most:], waves_[:, : most + 1]], 1)) ** 2
    out = np.zeros((len(spots), 6))
    for n, (i, j) in enumerate(spots):
        # The window's own waves count most, those of its neighbours help where a path or a bush disturbs them.
        near = lattice[max(0, i - 1) : i + 2, max(0, j - 1) : j + 2]
        near = near[near >= 0]
        sum_ = 1.5 * power[n] + power[near].mean(0)
        inside = np.where(band, sum_, 0)
        a, b = np.unravel_index(inside.argmax(), inside.shape)
        # Shade makes a wave of half the length. The rows themselves are the longer one.
        half = (round((a - most) / 2) + most, round(b / 2))
        if size[half] > CELL / WIDE:
            around = [half[0] + p for p in (-1, 0, 1)], [max(half[1] + q, 0) for q in (-1, 0, 1)]
            best = max(((p, q) for p in around[0] for q in around[1]), key=lambda t: inside[t])
            if inside[best] > 0.45 * inside[a, b]:
                a, b = best

        def peak(v, k):
            low, high = float(v[k - 1]), float(v[k + 1])
            bend = low - 2 * float(v[k]) + high
            return min(0.5, max(-0.5, 0.5 * (low - high) / bend)) if bend < 0 else 0.0

        y = (a - most + peak(sum_[:, b], a)) / PAD
        x = (b + (peak(sum_[a], b) if b else 0)) / PAD
        ring = max(1e-9, float(sum_[band].sum()))
        close = sum_[np.hypot(fx - x, fy - y) < 2.6 / PAD].sum()
        # The phase at the middle of the window, straight from the pixels of the first signal.
        part = slice(i * STEP, i * STEP + WINDOW), slice(j * STEP, j * STEP + WINDOW)
        at = np.arange(WINDOW) - (WINDOW - 1) / 2
        own = np.exp(-2j * np.pi * at * y) @ (signals[0][part] * hann * mask[part]) @ np.exp(-2j * np.pi * at * x)
        out[n] = i, j, x, y, np.angle(own), close / ring
    return out, lattice


def plots(found, lattice):
    """Neighbouring windows with the same waves, joined: the phase as a number that goes on across the plot.

    Returns the number of the plot and the phase in rows for every window, -1 where there are no rows.
    """
    count = len(found)
    plot, phase = np.full(count, -1), np.zeros(count)
    wave = found[:, 2:4].copy()
    done, name = found[:, 5] < FAINT, 0
    for first in np.argsort(-found[:, 5]):
        if done[first] or found[first, 5] < SURE:
            continue
        queue, turn = [(-found[first, 5], 0, int(first), wave[first], found[first, 4] / (2 * np.pi))], 0
        members = []
        while queue:
            _, _, n, k, guess = heapq.heappop(queue)
            if done[n]:
                continue
            sign = 1 if wave[n] @ k >= 0 else -1
            own, at = wave[n] * sign, found[n, 4] * sign / (2 * np.pi)
            if np.linalg.norm(own - k) > 0.13 * np.linalg.norm(k):
                continue
            whole = at + round(guess - at)
            if members and abs(whole - guess) > 0.27:
                continue
            done[n] = True
            wave[n], phase[n], plot[n] = own, whole, name
            members.append(n)
            i, j = int(found[n, 0]), int(found[n, 1])
            for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                a, b = i + di, j + dj
                if 0 <= a < lattice.shape[0] and 0 <= b < lattice.shape[1] and lattice[a, b] >= 0 and not done[lattice[a, b]]:
                    m = int(lattice[a, b])
                    middle = (own + wave[m] * (1 if wave[m] @ own >= 0 else -1)) / 2
                    if np.linalg.norm(middle - own) > 0.08 * np.linalg.norm(own):
                        middle = own
                    turn += 1
                    heapq.heappush(queue, (-found[m, 5], turn, m, own, whole + STEP * (dj * middle[0] + di * middle[1])))
        if len(members) < 5:
            plot[members] = -1
            done[members] = True
        else:
            name += 1
    return plot, phase, wave


def trace(shape, found, lattice, plot, phase, mask):
    """The rows as lines in pixels: [(points, plot)]."""
    from skimage.measure import find_contours

    out = []
    grid = lattice.shape
    # Every spot belongs to the plot of the nearest window.
    kind = np.full(shape, 255, np.uint8)
    at = np.rint(found[:, :2] * STEP + (WINDOW - 1) / 2).astype(int)
    on = plot >= 0
    kind[at[on, 0], at[on, 1]] = 0
    away, label = cv2.distanceTransformWithLabels(kind, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    of = np.zeros(label.max() + 1, np.int32)
    of[label[at[on, 0], at[on, 1]]] = plot[on]
    owner = np.where(away < 0.62 * WINDOW, of[label], -1)
    for name in range(plot.max() + 1):
        mine = np.flatnonzero(plot == name)
        i, j = found[mine, 0].astype(int), found[mine, 1].astype(int)
        top, left = max(0, i.min() - 2), max(0, j.min() - 2)
        bottom, right = min(grid[0], i.max() + 3), min(grid[1], j.max() + 3)
        # A plane through all phases, and the rest evened out over the neighbours.
        terms = np.column_stack([np.ones(len(mine)), i, j])
        weight = found[mine, 5]
        flat = np.linalg.lstsq(terms * weight[:, None], phase[mine] * weight, rcond=None)[0]
        rest, known = np.zeros((bottom - top, right - left)), np.zeros((bottom - top, right - left))
        rest[i - top, j - left] = (phase[mine] - terms @ flat) * weight
        known[i - top, j - left] = weight
        soft = lambda v, s: gaussian_filter(v, s, mode="constant")  # noqa: E731
        smooth = soft(rest, 0.8) / np.maximum(soft(known, 0.8), 1e-6)
        wide = soft(rest, 2.5) / np.maximum(soft(known, 2.5), 1e-6)
        sure = np.clip(soft(known, 0.8) / 0.02, 0, 1)
        rest = smooth * sure + wide * (1 - sure)
        # Pixels of this plot, a quarter as many. The rows go on a little beyond the middle of the last window.
        n_rows, n_cols = (bottom - top - 1) * STEP // 2 + 1, (right - left - 1) * STEP // 2 + 1
        y, x = np.meshgrid(np.arange(n_rows) * 2 / STEP, np.arange(n_cols) * 2 / STEP, indexing="ij")
        field = flat[0] + flat[1] * (y + top) + flat[2] * (x + left) + map_coordinates(rest, [y, x], order=1, mode="nearest")
        # The middle of window 0 lies half a window into the picture.
        offset = np.array([top, left]) * STEP + (WINDOW - 1) / 2
        rows, cols = (np.clip(np.rint(np.arange(n) * 2 + o).astype(int), 0, s - 1) for n, o, s in zip(field.shape, offset, shape))
        inside = (owner[np.ix_(rows, cols)] == name) & mask[np.ix_(rows, cols)]
        if inside.sum() < 40 or np.ptp(field[inside]) < 3:
            continue  # the shadow along a wall is no vineyard
        for whole in range(math.ceil(field[inside].min()), math.floor(field[inside].max()) + 1):
            for line in find_contours(field, whole, mask=inside):
                if len(line) > 3:
                    out.append((line * 2 + offset, name))
    return out


def turned(found, plot, phase, wave, green, mask):
    """In summer the rows are greener than the ground. In spring they are strips of bare soil in the grass. Vines take
    up less room than the way between them, so they are on the narrower side of the wave."""
    phase = phase.copy()
    at = np.arange(WINDOW) - (WINDOW - 1) / 2
    for name in range(plot.max() + 1):
        total, count = np.zeros(24), np.zeros(24)
        for n in np.flatnonzero(plot == name):
            i, j = (int(v) * STEP for v in found[n, :2])
            part = slice(i, i + WINDOW), slice(j, j + WINDOW)
            f = np.floor(((phase[n] + at[:, None] * wave[n, 1] + at[None] * wave[n, 0]) % 1) * 24).astype(int) % 24
            on = mask[part]
            total += np.bincount(f[on], green[part][on], 24)
            count += np.bincount(f[on], minlength=24)
        shape = total / np.maximum(count, 1)
        shape = np.fft.irfft(np.fft.rfft(shape)[:4], 24)
        shape -= shape.mean()
        side = 1 if (shape**3).sum() > -0.1 * (np.abs(shape) ** 3).sum() else -1
        phase[plot == name] -= ((shape * side).argmax() + 0.5) / 24
        yield name, side, phase


def keep(lines, green, tone, sides):
    """Leave out the parts of the lines where no vines stand: paths, walls, gaps. Points are row, column. sides: 1 for plots
    whose rows are greener than the ground, -1 where the ground is. Returns [(points, colour, plot)]."""
    parts = []
    for line, name in lines:
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(line, axis=0).T))]
        if d[-1] * CELL < 1.6:
            continue
        s = np.arange(0, d[-1] + 0.5, 1.5)
        p = np.column_stack([np.interp(s, d, line[:, k]) for k in (0, 1)])
        along = np.gradient(p, axis=0)
        across = np.column_stack([-along[:, 1], along[:, 0]])
        across /= np.maximum(1e-9, np.linalg.norm(across, axis=1, keepdims=True))
        at = lambda v, q: map_coordinates(v, q.T, order=1, mode="nearest")  # noqa: E731
        here = at(green, p)
        beside = (at(green, p + across * 3.2) + at(green, p - across * 3.2)) / 2
        parts.append((p, name, (here - beside) * sides[name], np.column_stack([at(tone[..., k], p) for k in range(3)])))
    if not parts:
        return []
    names = np.concatenate([np.full(len(q[0]), q[1]) for q in parts])
    gain = np.concatenate([q[2] for q in parts])
    usual = {n: np.median(gain[names == n]) for n in np.unique(names)}
    out = []
    for p, name, better, colour in parts:
        if usual[name] < 0.12:
            continue
        soft = gaussian_filter1d(better, 1.3 / (1.5 * CELL), mode="nearest")
        on = soft > 0.16 * usual[name]
        steps = np.flatnonzero(np.diff(np.r_[False, on, False].astype(int)))
        runs = [[a, b] for a, b in zip(steps[::2], steps[1::2])]
        # A missing vine or two does not end a row.
        joined = []
        for run in runs:
            if joined and (run[0] - joined[-1][1]) * 1.5 * CELL < 2.2:
                joined[-1][1] = run[1]
            else:
                joined.append(run)
        for a, b in joined:
            if (b - a) * 1.5 * CELL < 2.4:
                continue
            out.append((simple(p[a:b], 0.35), np.median(colour[a:b], 0), name))
    return out


def simple(p, reach):
    """A line with only the points it needs (Douglas and Peucker), as pieces of at most 60 m."""
    line = cv2.approxPolyDP(p.astype(np.float32)[:, None], reach, False)[:, 0]
    out = [line[0]]
    for a, b in zip(line[:-1], line[1:]):
        n = math.ceil(np.linalg.norm(b - a) * CELL / 60)
        out += [a + (b - a) * k / n for k in range(1, n + 1)]
    return np.array(out)


def find(photo, mask):
    """All rows of vines in a photo of CELL metres per pixel with north at the top. mask: True where vines may stand.

    Returns [(points in metres from the top left corner as x, y, colour, plot)]. The colour is None where the photo was
    taken before the vines had leaves.
    """
    if mask.sum() * CELL * CELL < 60:
        return []
    signals = contrast(photo)
    found, lattice = waves(signals, mask)
    if not len(found):
        return []
    plot, phase, wave = plots(found, lattice)
    if plot.max() < 0:
        return []
    soft = cv2.GaussianBlur(signals[0], (0, 0), 1.0)
    tone = cv2.GaussianBlur(daylight.linear(photo), (0, 0), 1.0)
    sides = {}
    for name, side, phase in turned(found, plot, phase, wave, signals[0], mask):
        sides[name] = side
    lines = keep(trace(mask.shape, found, lattice, plot, phase, mask), soft, tone, sides)
    return [((p[:, ::-1] + 0.5) * CELL, colour if sides[name] > 0 else None, name) for p, colour, name in lines]


def block(rows, tall, tint, side):
    """Bytes for the app: straight pieces of rows. rows: (points, …) in metres from the top left corner."""
    ends = [np.column_stack([p[:-1], p[1:]]) for p, *_ in rows]
    count = [len(e) for e in ends]
    last = np.cumsum(count) - 1
    marks = np.zeros(last[-1] + 1, int)  # 1 where a row begins, 2 where it ends
    marks[last - np.array(count) + 1] += 1
    marks[last] += 2
    ends = np.rint(np.concatenate(ends) / side * 65535).clip(0, 65535).astype(np.int64)
    tall, tint = np.repeat(tall, count), np.repeat(tint, count, 0)
    order = np.lexsort((ends[:, 1] // 2048, ends[:, 0] // 2048))
    ends, tall, tint, marks = ends[order], tall[order], tint[order], marks[order]
    steps = [ends[:, 0], ends[:, 1], ends[:, 2] - ends[:, 0], ends[:, 3] - ends[:, 1]]
    small = [np.rint(tall / 0.02), marks, *np.rint(128 + 64 * np.log2(tint)).T]
    return b"".join(pack.deltas(c, 3) for c in steps) + b"".join(np.clip(c, 0, 255).astype(np.uint8).tobytes() for c in small), len(ends)
