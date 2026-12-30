"""The surface of the road as the aerial photo shows it: its tone, patch by patch, and everything painted on it.

The photo is pulled straight along the road. Cars, riders, shadows, tree crowns and bridges overhead are taken out.
Tone and paint are then stored apart, because paint needs sharp edges and tone does not.
"""

import cv2
import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter1d, median_filter, percentile_filter, uniform_filter1d

import daylight
import road as roads

PIECE = 512  # metres of road per picture
REACH = 6.4  # metres to each side
STEP = 0.25  # metres along
ACROSS = 0.1
LINE = 0.15  # width of a painted line
KIND = {"asphalt": 0, "sett": 1, "cobblestone": 1, "unhewn_cobblestone": 1, "gravel": 2, "compacted": 2, "fine_gravel": 2, "concrete": 3, "paving_stones": 3}


def straight(survey, xy, d):
    """The photo and the heights of what stands there, along the road. Rows every STEP metres, columns left to right."""
    fine = np.arange(0, d[-1] + STEP / 2, STEP)
    line = np.column_stack([np.interp(fine, d, xy[:, k]) for k in (0, 1)])
    offsets, photo = roads.strip(survey, line, REACH, ACROSS)
    return fine, line, offsets, photo


def above(survey, line, offsets, road_height, sun):
    """How far whatever covers the road stands above it, where trees, houses or hills kept the sun off it, and how far the
    bare ground lies above it."""
    from scipy.ndimage import map_coordinates

    right = roads.rightward(line)
    at = line[::2, None] + right[::2, None] * offsets[None, ::4, None]
    out, dark, bare = (np.zeros(at.shape[:2], np.float32) for _ in range(3))
    side, rim = 500, 90
    cells = np.unique(np.floor(at.reshape(-1, 2) / side).astype(int), axis=0)
    for e, n in cells:
        inside = (np.floor(at[..., 0] / side) == e) & (np.floor(at[..., 1] / side) == n)
        x0, y1 = e * side - rim, n * side + side + rim
        box = (x0, n * side - rim, e * side + side + rim, y1)
        low = survey.heights(*box)
        top = np.fmax(survey.surface(*box), low)
        q = at[inside]
        spot = lambda grid, cell: map_coordinates(grid, [(y1 - q[:, 1]) / cell - 0.5, (q[:, 0] - x0) / cell - 0.5], order=1, mode="nearest")  # noqa: E731
        out[inside], bare[inside] = spot(top, 0.5), spot(low, 0.5)
        thin = lambda z, how: how(z.reshape(z.shape[0] // 2, 2, -1, 2), axis=(1, 3))  # noqa: E731
        dark[inside] = 1 - spot(daylight.shadow(thin(top, np.max), 1, sun(e * side // 4000, n * side // 4000).sun, rim, 0.12, thin(low, np.mean)), 1)
    out = np.where(out > 1, out - road_height[::2, None], 0)
    size = (len(offsets), len(line))
    return tuple(cv2.resize(v, size, interpolation=cv2.INTER_LINEAR) for v in (out, dark, bare - road_height[::2, None]))


def banks(ground, offsets, coarse):
    """How far to the left and to the right the road can reach at most. No asphalt climbs a bank or runs over a step, even
    where rock beside it is as grey. ground: heights above the road. coarse: whether they come from cells of 2 m, in
    which the ground begins to fall long before the wall that holds the road."""
    level = np.median(ground[:, np.abs(offsets) < 1.3], axis=1)[:, None]
    off = ground - level
    off = (off if coarse else np.abs(off)) > 0.35 + 0.05 * np.abs(offsets)[None]
    off = uniform_filter1d(off * 1.0, round(3 / STEP) | 1, axis=0, mode="nearest") > 0.6
    out = []
    for sign in (-1, 1):
        beyond = np.sort(offsets[offsets * sign > 1.4] * sign)
        rows = off[:, offsets * sign > 1.4][:, :: sign]
        first = np.where(rows.any(1), beyond[rows.argmax(1)] - (0.5 if coarse else 0.1), REACH + 1)
        out.append(gaussian_filter1d(median_filter(np.maximum(first, 1.4), round(5 / STEP) | 1, mode="nearest"), 1 / STEP, mode="nearest"))
    return tuple(out)


def clean(photo, offsets, wide_, cover, shade):
    """photo: rows × columns × RGB. wide_: half widths to the left and to the right per row. cover: metres above the road.
    shade: 1 without sun.

    Returns tone (linear RGB), white and yellow paint (0 to 1), paint of either colour, how much yellower each spot is than
    the road beside it, where the road is hidden, how shady it is, and how much brighter each spot is than beside it.
    """
    light = daylight.linear(photo)
    value = light @ daylight.WEIGHT
    rows = len(photo)
    away = np.abs(offsets)[None] - np.where(offsets[None] < 0, wide_[0][:, None], wide_[1][:, None])
    on = away < -0.05
    lab = cv2.cvtColor(photo, cv2.COLOR_RGB2LAB).astype(np.float32)
    green = (lab[..., 1] < 122) & (lab[..., 2] > 134) & (lab[..., 0] < 180)  # yellow paint is brighter, and narrow
    green = cv2.morphologyEx(green.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 6), np.uint8)) > 0
    wider = lambda v, rows, columns: cv2.dilate(v.astype(np.uint8), np.ones((rows, columns), np.uint8)) > 0  # noqa: E731
    green = wider(green, 9, 9)
    hidden = wider(cover > 1.6, 9, 9) | green
    # The pale top of a wall is no paint.
    inner = (away < -1.2) | (np.abs(offsets)[None] < 0.8)
    with np.errstate(all="ignore"):
        level = np.nanmedian(np.where(inner & (cover < 1.6), cover, np.nan), axis=1)
    level = median_filter(np.where(np.isfinite(level), level, 0), 41, mode="nearest")
    raised = wider(cover - level[:, None] > 0.45, 5, 3)

    # The road's own brightness: what is common over 50 m, without shade.
    thin = 8
    small = np.where(on & ~hidden & (shade < 0.3), value, np.nan)[::thin]
    with np.errstate(all="ignore"):
        per_row = np.nanpercentile(small, 60, axis=1)
    ok = np.isfinite(per_row) & (np.isfinite(small).sum(1) > 6)
    per_row = np.interp(np.arange(len(per_row)), np.flatnonzero(ok), per_row[ok]) if ok.any() else np.full(len(per_row), 0.2)
    usual = percentile_filter(per_row, 72, size=max(3, round(60 / STEP / thin) | 1), mode="nearest")
    usual = uniform_filter1d(usual, round(20 / STEP / thin), mode="nearest")
    usual = np.interp(np.arange(rows), np.arange(len(usual)) * thin, usual)[:, None]

    # Paint: brighter than the road half a metre to its sides, in the sun as well as in the shade.
    around = median_filter(value, size=(5, 13), mode="nearest")
    ratio = value / np.maximum(around, 0.004)
    wide = cv2.morphologyEx(value, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 5)))
    pale = (wide > 1.45 * usual).astype(np.uint8)
    strip = wider(cv2.morphologyEx(pale, cv2.MORPH_OPEN, np.ones((round(14 / STEP), 3), np.uint8)), 9, 5)  # laid in the road
    blob = wider((pale > 0) & ~strip, 13, 9)  # a white car is wide in every direction
    white = np.clip((ratio - 1.13) / 0.33, 0, 1)
    # A solid line can be as wide as the window of the median. Compare with the usual road as well.
    white = np.maximum(white, np.clip((value / usual - 1.42) / 0.4, 0, 1) * (ratio > 1.03))
    # Yellow paint is often pale. What counts is how much yellower it is than the asphalt beside it.
    warm = lab[..., 2] - median_filter(lab[..., 2], size=(5, 15), mode="nearest")
    fair = (lab[..., 0] > 70) * (np.abs(lab[..., 1] - 128) < 14)
    yellow = np.clip((warm - 5) / 7, 0, 1) * np.clip((ratio - 1.02) / 0.1, 0, 1) * fair
    # Beside something pale it is not brighter than both its sides, but still yellower.
    tinted = np.clip((warm - 6) / 3, 0, 1) * (value > 0.9 * usual) * fair * (away < -0.3)
    any_ = white
    white = white * np.clip((9 - warm) / 4, 0, 1)
    # Paint is brighter than the road on both sides. Where dark asphalt meets light asphalt, one side is as bright.
    aside = cv2.GaussianBlur(value, (0, 0), sigmaX=1.0, sigmaY=1.0)
    aside = np.maximum(np.roll(aside, 5, 1), np.roll(aside, -5, 1))
    stands = value / np.maximum(aside, 0.004)
    alone = np.clip((stands - 1.08) / 0.1, 0, 1)
    solid = cv2.GaussianBlur(alone, (0, 0), sigmaX=0.6, sigmaY=5)  # a car next to a line must not break it
    free = np.maximum(alone, np.clip(solid * 2 - 0.6, 0, 1))
    bad = hidden | blob | raised
    # Yellow dashes can lie outside of what was taken for the edge: a cycle lane goes on beyond them.
    either = np.where((away < 0.45) | (away < 1.2) & (warm > 4), np.maximum.reduce([any_ * free, yellow, tinted]), 0)
    white, yellow = np.where(away < 0.45, white * free, 0), np.where(away < 0.45, yellow, 0)
    # In spring one sees the road through the bare trees above it, and at least its yellow dashes are plain there.
    masked = bad & ~(hidden & ~green & ~blob & (cover > 1.6) & (warm > 6))
    masked |= cv2.erode(strip.astype(np.uint8), np.ones((1, 11), np.uint8)) > 0  # cracks and joints
    white, yellow, either = (np.where(off, 0, v).astype(np.float32) for v, off in ((white, bad), (yellow, bad), (either, masked)))
    # Dark is what lies in the shade. New asphalt is dark as well, but nothing stands between it and the sun.
    dim = cv2.GaussianBlur(((value < 0.62 * usual) & wider(shade > 0.25, 25, 41)).astype(np.float32), (0, 0), 6)

    # Tone: evened out over a few metres, never far from the usual road.
    paint = cv2.dilate(((white > 0.15) | (yellow > 0.15)).astype(np.uint8), np.ones((3, 5), np.uint8)) > 0
    tone = np.empty_like(light)
    car = cv2.dilate((blob | (wide < 0.45 * usual) & (cover > 0.7)).astype(np.uint8), np.ones((15, 21), np.uint8)) > 0
    keep = on & ~hidden & ~paint & ~car & (shade < 0.3) & (value > 0.72 * usual) & ((value < 1.5 * usual) | strip)
    if keep.any():
        i, j = distance_transform_edt(~keep, sampling=(STEP, ACROSS * 3), return_distances=False, return_indices=True)
        filled = light[i, j]
        for k in range(3):
            tone[..., k] = cv2.GaussianBlur(median_filter(filled[..., k], size=(9, 5), mode="nearest"), (0, 0), 1.6)
        # Tyre tracks and patches stay, spots that were filled from far away fade to the usual tone.
        colour = np.median(light[keep], 0)
        colour = colour / (colour @ daylight.WEIGHT)
        tone = np.clip(tone, 0.7 * usual[..., None] * colour, np.where(strip, 2.4, 1.4)[..., None] * usual[..., None] * colour)
    else:
        tone[:] = 0.2
    return tone, white, yellow, either, warm, bad | strip, dim, stands


def strokes(paint, offsets, dim, stands, warm):
    """Painted lines along the road: [(first row, last row, offsets per row, colour)], with 0 for white and 1 for yellow.

    A line is narrow, runs along the road and stands out over its whole length. Sun flecks do not.
    """
    rows = len(paint)
    n = 9  # 2.2 m
    run = uniform_filter1d(paint, n, axis=0, mode="constant")
    side = np.maximum(np.roll(run, 4, 1), np.roll(run, -4, 1))
    peak = run * (run - side > 0.18) * (run >= np.maximum(np.roll(run, 1, 1), np.roll(run, -1, 1)))
    # Follow each peak from row to row.
    open_, done = [], []
    for i in range(rows):
        spots = np.flatnonzero(peak[i] > 0.42)
        used = set()
        for track in open_:
            j = track["at"]
            near = [k for k in spots if abs(k - j) <= 2 and k not in used]
            if near:
                k = min(near, key=lambda k: abs(k - j))
                used.add(k)
                w = paint[max(0, i - 2) : i + 3, max(0, k - 2) : k + 3].sum(0)
                o = offsets[max(0, k - 2) : k + 3]
                track["rows"].append((i, float((w * o).sum() / w.sum()) if w.sum() > 0.2 else float(offsets[k]), float(run[i, k])))
                track["at"], track["last"] = k, i
        for track in [t for t in open_ if i - t["last"] > 3]:
            open_.remove(track)
            done.append(track)
        open_ += [{"at": k, "last": i, "rows": [(i, float(offsets[k]), float(run[i, k]))]} for k in spots if k not in used]
    done += open_
    out = []
    for track in done:
        r = np.array(track["rows"])
        first, last = int(r[0, 0]), int(r[-1, 0])
        at = np.interp(np.arange(first, last + 1), r[:, 0], r[:, 1])
        # The mean over 2.2 m reaches past the ends of a dash. The paint itself says where it stops.
        column = np.clip(np.rint((at - offsets[0]) / ACROSS).astype(int), 1, len(offsets) - 2)
        k = np.arange(first, last + 1)
        here = np.maximum(np.maximum(paint[k, column - 1], paint[k, column]), paint[k, column + 1]) > 0.4
        if here.sum() * STEP < 0.7:
            continue
        inside = np.flatnonzero(here)
        first, at = first + inside[0], at[inside[0] : inside[-1] + 1]
        if len(at) * STEP < 0.8 or here[inside[0] : inside[-1] + 1].mean() < 0.55:
            continue
        smooth = uniform_filter1d(at, min(len(at), 17), mode="nearest")
        k = np.arange(first, first + len(at))
        column = np.clip(np.rint((at - offsets[0]) / ACROSS).astype(int), 1, len(offsets) - 2)
        bright = np.median(np.maximum(np.maximum(stands[k, column - 1], stands[k, column]), stands[k, column + 1]))
        # Old yellow paint is pale, but white paint is always bluer than the road.
        hue = np.median(np.maximum(np.maximum(warm[k, column - 1], warm[k, column]), warm[k, column + 1]))
        plain = bright >= (1.16 if len(at) * STEP > 12 else 1.12 if hue > 8 else 1.3)
        if not plain and (hue < 7 or not 1 < len(at) * STEP < 5):
            continue
        out.append([first, first + len(at) - 1, smooth, float(dim[k[len(k) // 2], column[len(column) // 2]]), bright - 1, int(hue > 4), plain])
    # Flecks of sun: short, in the shade, and nothing like them up and down the road. Or weak, next to real paint.
    middle = np.array([(t[0] + t[1]) / 2 * STEP for t in out]) if out else np.zeros(0)
    place = np.array([t[2].mean() for t in out]) if out else np.zeros(0)
    long_ = np.array([(t[1] - t[0]) * STEP for t in out]) if out else np.zeros(0)
    shady, strong, seen, plain = (np.array([t[k] for t in out]) if out else np.zeros(0) for k in (3, 4, 5, 6))
    # All dashes of a line have the same colour, whatever a leaf or a shadow does to one of them.
    colour = seen.copy()
    for i in np.flatnonzero(long_ < 12):
        near = (np.abs(middle - middle[i]) < 40) & (np.abs(place - place[i]) < 0.6) & (long_ < 12)
        if near.sum() > 3:
            colour[i] = np.median(seen[near]) > 0.5
    keep = []
    for i, t in enumerate(out):
        gap, aside = np.abs(middle - middle[i]) - long_ / 2 - long_[i] / 2, np.abs(place - place[i])
        rival = (gap < 25) & (aside > 0.42) & (aside < 2.5) & (strong > 1.6 * strong[i]) & (colour == colour[i])
        if np.minimum(long_[rival], 60).sum() > 5:
            continue
        alike = (gap < 45) & (aside < 0.45) & (shady < 0.4) & (colour == colour[i])
        support = long_[alike].sum() - (long_[i] if alike[i] else 0)
        if not plain[i]:  # one of many equal dashes, or nothing
            near = np.abs(middle - middle[i]) < 40
            same = near & (np.abs(place - place[i]) < 0.35) & (np.abs(long_ / max(long_[i], 0.1) - 1) < 0.5) & (seen > 0)
            if len(np.unique(np.round(middle[same] / 2))) < 5:
                continue
        if long_[i] > 12 or (support > 6 and (long_[i] > 1.4 or shady[i] < 0.2)) or (long_[i] > 5 and shady[i] < 0.3):
            keep.append([*t[:3], int(colour[i])])
    # One line can have been followed twice, side by side.
    alone = []
    for t in sorted(keep, key=lambda t: t[0] - t[1]):
        shared = [min(t[1], o[1]) - max(t[0], o[0]) for o in alone if abs(o[2].mean() - t[2].mean()) < 0.42]
        if not any(v > -3 and v > 0.4 * (t[1] - t[0]) for v in shared):
            alone.append(t)
    return alone


def lanes(photo, offsets, wide, dashes):
    """Half the width of the road to the left and to the right, with its cycle lanes. A dashed yellow line always has such a
    lane beside it, so the asphalt goes on for more than a metre beyond it, whatever the first search took for the edge."""
    rows = np.arange(len(photo))
    out = []
    lines, least, near = [], [], []
    for sign, half in zip((-1, 1), wide):
        at = np.full(len(photo), np.nan)
        for first, last, offset in dashes:
            if sign * offset.mean() > 1.3 and (last - first) * STEP < 12:
                at[first : last + 1] = np.fmax(at[first : last + 1], sign * offset)
        known = np.flatnonzero(np.isfinite(at))
        if len(known) < 4:
            lines.append(half + 0)
            near.append(np.zeros(len(photo), bool))
        else:
            k = np.clip(np.searchsorted(known, rows), 1, len(known) - 1)
            between = known[k] - known[k - 1] < 14 / STEP  # from one dash to the next
            close = np.minimum(np.abs(rows - known[k - 1]), np.abs(known[k] - rows)) < 3 / STEP
            near.append(((rows >= known[0]) & (rows <= known[-1]) & between | close) & (half < np.interp(rows, known, at[known]) + 2.2))
            lines.append(np.interp(rows, known, at[known]))
        least.append(np.where(near[-1], lines[-1] + 0.95, 1.1))
    if not any(v.any() for v in near):
        return tuple(wide)
    again = roads.edges(offsets, photo, tuple(np.where(on, at + 1.5, half) for on, at, half in zip(near, lines, wide)), STEP, tuple(least))
    for on, at, edge, sign, half in zip(near, lines, again, (-1, 1), wide):
        beyond = np.clip(sign * edge, at + 1.0, np.minimum(at + 2.3, REACH - 0.15))
        share = gaussian_filter1d(on * 1.0, 1.5 / STEP, mode="nearest")
        out.append(half + (beyond - half) * share)
    return tuple(out)


def edge_lines(photo, offsets, wide, bad, stop, yellow, tracks=()):
    """The white lines along both edges: [(first row, last row, offsets)], and half widths that take them in.

    Each side is one path down the strip, always where bright paint begins next to the dark road. wide: half widths to the
    left and to the right. stop: rows that cannot have lines.
    """
    light = daylight.linear(photo)
    value = cv2.GaussianBlur(light @ daylight.WEIGHT, (0, 0), sigmaX=0.6, sigmaY=2.0)
    lab = cv2.cvtColor(photo, cv2.COLOR_RGB2LAB).astype(np.float32)
    pale = np.clip((13 - np.abs(lab[..., 2] - 128)) / 6, 0, 1) * (cv2.dilate(yellow, np.ones((9, 5), np.uint8)) < 0.3)
    seen_line = np.zeros(value.shape, np.float32)
    for first, last, at in tracks:
        if (last - first) * STEP > 8:
            rows = np.arange(first, last + 1)
            seen_line[rows, np.clip(np.rint((at - offsets[0]) / ACROSS).astype(int), 0, len(offsets) - 1)] = 1
    seen_line = cv2.dilate(seen_line, np.ones((1, 3), np.uint8))
    lines, edge = [], []
    thin = 4  # rows of a metre
    for side, half in zip((-1, 1), wide):
        o = offsets * side
        v, p, b, known = (x[:, np.argsort(o)] for x in (value, pale, bad, seen_line))
        o = np.sort(o)
        inner = np.roll(v, 4, 1)  # 0.4 m nearer to the middle of the road
        outer = np.roll(v, -3, 1)
        gain = np.clip((v / np.maximum(inner, 0.004) - 1.1) / 0.35, 0, 1) * p
        gain *= np.clip(0.55 + (v / np.maximum(outer, 0.004) - 1) * 2, 0.35, 1)
        gain[b] = 0
        gain = np.maximum(gain, known * 1.4 * (o[None] > half[:, None] - 1.3))
        far = (o[None] - (half[:, None] - 0.3)) / 0.8
        cost = -gain + 0.055 * far**2
        cost[:, o < min(1.6, np.median(half) - 0.6)] = 30
        cost += 3 * ((o[None] > half[:, None] + 1.0) | (o[None] > REACH - 0.25))
        n = len(cost) // thin * thin
        way = roads.follow(cost[:n].reshape(-1, thin, len(o)).mean(1), 0.12)
        k = np.minimum(np.arange(len(v)) // thin, len(way) - 1)
        strength = gain[np.arange(len(v)), way[k]]
        at = np.interp(np.arange(len(v)), np.arange(len(way)) * thin + thin / 2, o[way])
        at = uniform_filter1d(at, 13, mode="nearest")
        seen = ~b[np.arange(len(v)), way[k]]
        # Painted where most of the last and next 15 m that can be seen shows paint.
        w = round(30 / STEP) | 1
        share = uniform_filter1d((strength > 0.35) * seen * 1.0, w, mode="nearest") / np.maximum(uniform_filter1d(seen * 1.0, w, mode="nearest"), 0.08)
        # Sure where most of it shows, and from there on for as long as something of it does.
        sure, some = share > 0.62, share > 0.26
        part = np.cumsum(np.diff(some.astype(np.int8), prepend=0) != 0)
        painted = some & np.isin(part, part[sure & some])
        painted = median_filter(painted.astype(np.uint8), round(8 / STEP) | 1, mode="nearest") > 0
        steps = np.flatnonzero(np.diff(np.r_[0, painted.astype(np.int8), 0]))
        for last, first in zip(steps[1:-1:2], steps[2::2]):
            if (first - last) * STEP < 45 and not stop[last:first].any():  # a short piece that is hard to see
                painted[last:first] = True
        steps = np.flatnonzero(np.diff(np.r_[0, painted.astype(np.int8), 0]))
        rise = v[np.arange(len(v)), way[k]] / np.maximum(inner[np.arange(len(v)), way[k]], 0.004)
        # The coping of a wall or a broad kerb is pale as well, but much wider than a painted line.
        broad = np.zeros(len(v))
        for i in range(0, len(v), 4):
            if painted[i]:
                j = max(3, min(len(o) - 4, way[k[i]] + int(np.argmax(v[i, max(0, way[k[i]] - 2) : way[k[i]] + 4])) - 2))
                limit = (v[i, j] + min(inner[i, j], v[i, max(0, j - 5) : j].min())) / 2
                a, b_ = j, j
                while a > 0 and j - a < 12 and v[i, a - 1] > limit:
                    a -= 1
                while b_ < len(o) - 1 and b_ - j < 12 and v[i, b_ + 1] > limit:
                    b_ += 1
                broad[i : i + 4] = (b_ - a + 1) * ACROSS
        for first, last in zip(steps[::2], steps[1::2] - 1):
            if (last - first) * STEP > 12:
                # Paint is much brighter than asphalt, a kerb only a little.
                shows = seen[first : last + 1]
                bright = np.median(rise[first : last + 1][shows]) if shows.any() else 2
                thick = np.median(broad[first : last + 1][shows]) if shows.any() else 0
                lines.append([int(first), int(last), at[first : last + 1] * side, 0 if bright > 1.42 and thick < 0.45 else 2])
        rest = half - at
        edge.append(np.where(painted, at + np.clip(rest, 0.12, 0.7), half))
    return lines, edge


def joined(lines, bad, offsets, longest=60):
    """Close gaps in a solid line, and carry solid and dashed lines on where the photo cannot see the road."""
    lines = sorted(lines, key=lambda t: t[0])
    solid = [t for t in lines if (t[1] - t[0]) * STEP > 7]
    short = [t for t in lines if (t[1] - t[0]) * STEP <= 7]
    changed = True
    while changed:
        changed = False
        for a in solid:
            best = None
            for b in solid:
                gap = (b[0] - a[1]) * STEP
                if b is a or gap <= -1 or gap > longest or abs(b[2][0] - a[2][-1]) > 0.25 + 0.03 * gap:
                    continue
                rows = np.arange(max(0, a[1]), min(len(bad), b[0] + 1))
                column = np.clip(np.rint((np.linspace(a[2][-1], b[2][0], len(rows)) - offsets[0]) / ACROSS).astype(int), 0, len(offsets) - 1)
                if gap < 4 or (len(rows) and bad[rows, column].mean() > 0.55):
                    if best is None or gap < best[0]:
                        best = gap, b
            if best:
                b = best[1]
                first = max(a[1] + 1, b[0])
                bridge = np.linspace(a[2][-1], b[2][first - b[0]] if first - b[0] < len(b[2]) else b[2][-1], max(0, b[0] - a[1] - 1) + 2)[1:-1]
                solid = [t for t in solid if t is not a and t is not b]
                solid.append([a[0], max(a[1], b[1]), np.concatenate([a[2], bridge, b[2][first - b[0] :]])])
                changed = True
                break
    # Dashes: where one is missing under a tree, repeat the pattern.
    short.sort(key=lambda t: t[0])
    extra = []
    for a in short:
        ahead = [b for b in short if 0 < (b[0] - a[0]) * STEP < longest and abs(b[2].mean() - a[2].mean()) < 0.7]
        behind = [b for b in short if 0 < (a[0] - b[0]) * STEP < 14 and abs(b[2].mean() - a[2].mean()) < 0.6]
        if not ahead or not behind:
            continue
        b = min(ahead, key=lambda t: t[0])
        period = a[0] - max(behind, key=lambda t: t[0])[0]
        gap = b[0] - a[0]
        if gap < 1.6 * period or period * STEP < 3:
            continue
        times = round(gap / period)
        regular = abs(gap / period - times) < 0.12 and times < 4
        for k in range(1, times):
            first = round(a[0] + gap * k / times)
            at = a[2].mean() + (b[2].mean() - a[2].mean()) * k / times
            column = int(np.clip(round((at - offsets[0]) / ACROSS), 0, len(offsets) - 1))
            if first < len(bad) and (regular or bad[first : first + 8, column].mean() > 0.4):
                extra.append([first, first + (a[1] - a[0]), np.full(a[1] - a[0] + 1, at)])
    # Dashes of one line are equally long. The photo shows some of them only in part.
    dashes = sorted(short + extra, key=lambda t: t[0])
    even = []
    for t in dashes:
        alike = [o[1] - o[0] + 1 for o in short if abs(o[0] - t[0]) * STEP < 60 and abs(o[2].mean() - t[2].mean()) < 0.5]
        if len(alike) > 4:
            n = round(float(np.median(alike)))
            first = max(0, round((t[0] + t[1] + 1 - n) / 2))
            t = [first, first + n - 1, np.full(n, t[2].mean()) + np.linspace(-0.5, 0.5, n) * np.clip(t[2][-1] - t[2][0], -0.1, 0.1)]
        if t[1] < len(bad):
            even.append(t)
    return solid + even


def completed(dashes, warm, offsets):
    """Dashes of one line are equally long and equally far apart. Where the pattern says that there must be one more, a
    faint trace of yellow in the photo is enough."""
    known = [t for t in dashes if (t[1] - t[0]) * STEP < 7]
    todo = list(known)
    while todo:
        t = todo.pop(0)
        place, n = t[2].mean(), t[1] - t[0] + 1
        steps = np.diff(sorted(o[0] for o in known if abs(o[0] - t[0]) * STEP < 45 and abs(o[2].mean() - place) < 0.6))
        steps = steps[(steps * STEP > 3) & (steps * STEP < 14)]
        if len(steps) < 3 or np.mean(np.abs(steps / np.median(steps) - 1) < 0.12) < 0.5:
            continue
        period = float(np.median(steps))
        middle = int(np.clip(round((place - offsets[0]) / ACROSS), 4, len(offsets) - 5))
        for way in (-period, period):
            want = round(t[0] + way)
            if any(abs(o[0] - want) < 0.4 * period and abs(o[2].mean() - place) < 0.8 for o in known):
                continue
            best = 2.2, 0, 0
            for first in range(want - 2, want + 3):
                between = [r for r in (*range(first - round(period) + n + 1, first - 1), *range(first + n + 1, first + round(period) - 1)) if 0 <= r < len(warm)]
                if first < 0 or first + n > len(warm) or len(between) < 4:
                    continue
                there = warm[first : first + n, middle - 4 : middle + 5].mean(0)
                more = np.minimum(there, there - warm[between, middle - 4 : middle + 5].mean(0))
                if more.max() > best[0]:
                    best = more.max(), first, middle - 4 + int(more.argmax())
            if best[1]:
                new = [best[1], best[1] + n - 1, np.full(n, offsets[best[2]])]
                known.append(new)
                todo.append(new)
                dashes = [*dashes, new]
    # A single dash beside a line of them is something else, a crack or a tar seam in the sun.
    company = [sum(abs(o[0] - t[0]) * STEP < 40 and abs(o[2].mean() - t[2].mean()) < 0.5 for o in known) for t in known]
    for t, many in zip(list(known), company):
        if any(o is not t and more > 2.5 * many and min(t[1], o[1]) > max(t[0], o[0]) - 1 / STEP and abs(o[2].mean() - t[2].mean()) < 1.3 for o, more in zip(known, company)):
            dashes = [o for o in dashes if o is not t]
    return sorted(dashes, key=lambda t: t[0])


def crossings(yellow, white, offsets, half, places):
    """Zebra crossings: bars half a metre wide along the road. places: rows where the map has a crossing."""
    out = []
    # Four yellow bars or more side by side are a crossing, whether the map has it or not.
    on = (yellow > 0.35) & (np.abs(offsets)[None] < half[:, None] + 0.3)
    bars = (np.diff(on.astype(np.int8), axis=1) > 0).sum(1)
    runs = uniform_filter1d((bars >= 4) * 1.0, round(2.5 / STEP)) > 0.7
    steps = np.flatnonzero(np.diff(np.r_[0, runs.astype(np.int8), 0]))
    places = [*places, *((a + b) // 2 for a, b in zip(steps[::2], steps[1::2]))]
    places = [p for i, p in enumerate(places) if all(abs(p - q) * STEP > 8 for q in places[:i])]
    for row in places:
        a, b = max(0, row - round(9 / STEP)), min(len(yellow), row + round(9 / STEP))
        best = None
        for colour, paint in ((1, yellow), (0, white)):
            on = np.abs(offsets)[None] < half[a:b, None] - 0.2
            share = (np.where(on, paint[a:b], 0) > 0.4).sum(1) / np.maximum(1, on.sum(1))
            good = np.flatnonzero(uniform_filter1d((share > 0.2) * 1.0, 5) > 0.5)
            if len(good) * STEP > 2 and (best is None or len(good) > len(best[1])):
                best = colour, good
        if best:
            colour, good = best
            middle = np.median(good) + a
            tall = np.clip(np.ptp(good) * STEP, 3, 4.5)
            out.append((int(middle - tall / 2 / STEP), int(middle + tall / 2 / STEP), colour))
    return out


def markings(photo, offsets, half, cover, shade, plain, places=(), most=None):
    """Everything about one stretch of road. plain: False per row where the road is not asphalt or concrete. most: how far
    the road can reach at most to the left and to the right, see banks().

    Returns the tone, the half widths left and right, and lines as [first row, last row, offsets, colour].
    """
    first = wide = tuple(np.minimum(half, v) for v in most) if most else (half, half)
    for again in (False, True):
        tone, white, yellow, either, warm, bad, dim, stands = clean(photo, offsets, wide, cover, shade)
        white[~plain] = either[~plain] = 0
        found = strokes(either, offsets, dim, stands, warm)
        tracks, dashes = ([t[:3] for t in found if t[3] == colour] for colour in (0, 1))
        dashes = completed(joined(dashes, bad, offsets), warm, offsets)
        if again or not dashes:
            break
        wide = lanes(photo, offsets, first, dashes)  # what lies in them belongs to the road as well
    edges, side = edge_lines(photo, offsets, wide, bad | ~plain[:, None], ~plain, yellow, tracks)
    middle = []
    for track in joined(tracks, bad, offsets):
        # The edge lines have been followed already. What lies on them or outside is the same paint again.
        rows = np.clip(np.arange(track[0], track[1] + 1), 0, len(photo) - 1)
        reach = np.where(track[2] < 0, side[0][rows], side[1][rows])
        near = [e for e in edges if e[0] <= track[1] and e[1] >= track[0] and e[2].mean() * track[2].mean() > 0]
        if any(abs(np.interp(np.mean(rows), np.arange(e[0], e[1] + 1), e[2]) - track[2].mean()) < 0.8 for e in near):
            continue
        if np.mean(np.abs(track[2]) > reach - 0.05) > 0.5:
            continue
        middle.append(track)
    lines = [[*t, LINE] for t in edges] + [[*t, 0, LINE] for t in middle]
    lines += [[*t, 1, LINE] for t in dashes if np.mean(np.abs(t[2])) < side[int(t[2].mean() > 0)][t[0] : t[1] + 1].mean() - 0.1]
    for first, last, colour in crossings(yellow, white, offsets, half, places):
        lines = [t for t in lines if t[3] == 2 or t[1] < first - 2 or t[0] > last + 2 or (t[1] - t[0]) * STEP > 12]
        a, b = -side[0][first : last + 1].mean() + 0.35, side[1][first : last + 1].mean() - 0.35
        bars = max(2, round((b - a) / 1.0))
        for at in np.linspace(a + 0.25, b - 0.25, bars):
            lines.append([first, last, np.full(last - first + 1, at), colour, 0.5])
    return tone, side, lines


def survey_road(course, osm, stretch=800, margin=120, jobs=5):
    """The whole road of a course, in stretches that overlap. Returns tone cells, edges, lines and surface kinds."""
    from concurrent.futures import ProcessPoolExecutor

    length = course.d[-1]
    kind = kinds(osm, course.xy, course.d)
    crossing = []
    for _, tags, points in osm:
        if tags.get("highway") == "crossing" and tags.get("crossing") != "unmarked" and tags.get("crossing:markings") != "no" and len(points) == 1:
            gap, k = course.bed.tree.query(points[0])
            if gap < 4:
                crossing.append(float(course.d[k]))
    starts = np.arange(0, max(1, length - stretch / 4), stretch)
    rows = int(length / STEP) + 1
    half = np.zeros((2, rows), np.float32)
    cells = np.zeros((int(np.ceil(length / ALONG)), COLUMNS, 3), np.float32)
    lines = []
    work = [(course.key, course.cache, a, (a + stretch if a != starts[-1] else length), margin, kind, crossing) for a in starts]
    with ProcessPoolExecutor(jobs) as pool:
        for a, b, tone, side, found in pool.map(_stretch, work):
            i, j = round(a / STEP), min(rows, round(b / STEP) + (b == length))
            half[:, i:j] = side[:, : j - i]
            k = round(a / ALONG)
            n = min(len(tone), len(cells) - k)
            cells[k : k + n] = tone[:n]
            lines += found
    lines = [part for t in stitched(lines) for part in unbent(t)]
    if course.survey.fields is not None:
        fine = np.arange(rows) * STEP
        line = np.column_stack([np.interp(fine, course.d, course.xy[:, k]) for k in (0, 1)])
        left, right = roads.steady(line, -half[0], half[1], STEP)
        half = np.stack([-left, right]).astype(np.float32)
        lines = [part for t in lines for part in within(t, half)]
    return cells, half, lines, kind


COLUMNS = 32
ALONG = 0.5


def _stretch(job):
    """One stretch, with rows counted from the start of the course."""
    import build

    key, cache, a, b, margin, kind, crossing = job
    c = build.course(key, cache)
    pick = (c.d >= a - margin) & (c.d <= b + margin)
    d0 = c.d[pick][0]
    d = c.d[pick] - d0
    fine, line, offsets, photo = straight(c.survey, c.xy[pick], d)
    half = np.interp(fine, d, c.half[pick])
    cover, shade, ground = above(c.survey, line, offsets, np.interp(fine, d, c.z[pick]), c.sun)
    most = [np.where(np.interp(fine, d, c.deck[pick]) > 0, REACH + 1, v) for v in banks(ground, offsets, c.survey.fields is not None)]
    plain = np.interp(fine, d, np.isin(kind[pick], (0, 3)) * 1.0) > 0.5
    places = [round((m - d0) / STEP) for m in crossing if a - margin < m < b + margin]
    tone, side, lines = markings(photo, offsets, half, cover, shade, plain, places, most)
    i, j = round((a - d0) / STEP), round((b - d0) / STEP) + 1
    base = round(d0 / STEP)
    cut = []
    for first, last, at, colour, wide in lines:
        f, l = max(first, i), min(last, j - 1)
        if l - f >= 2:
            cut.append([f + base, l + base, at[f - first : l - first + 1], colour, wide])
    # Tone in cells of 0.5 by 0.4 m.
    tall = round(ALONG / STEP)
    part = tone[i:j]
    n = len(part) // tall
    small = cv2.resize(part[: n * tall].reshape(n, tall, -1).mean(1).reshape(n, tone.shape[1], 3), (COLUMNS, n), interpolation=cv2.INTER_AREA)
    return a, b, small, np.stack(side)[:, i:j].astype(np.float32), cut


def unbent(line):
    """A long line without the places where it was followed across a junction or to another line. No road is painted like
    that: there it would run sideways by more than 30 cm on a metre."""
    first, last, at, *rest = line
    if (last - first) * STEP < 12:
        return [line]
    aside = np.abs(np.gradient(gaussian_filter1d(at, 0.6 / STEP, mode="nearest"))) / STEP
    fair = np.concatenate([[False], uniform_filter1d((aside > 0.3) * 1.0, round(1.6 / STEP) | 1, mode="nearest") < 1e-6, [False]])
    steps = np.flatnonzero(np.diff(fair.astype(np.int8)))
    return [[first + a, first + b - 1, at[a:b], *rest] for a, b in zip(steps[::2], steps[1::2]) if (b - a) * STEP > 6]


def within(line, half):
    """A line without what lies beyond the edges of the road."""
    first, last, at, *rest = line
    fair = np.concatenate([[False], (at > -half[0, first : last + 1] - 0.05) & (at < half[1, first : last + 1] + 0.05), [False]])
    if fair[1:-1].all():
        return [line]
    steps = np.flatnonzero(np.diff(fair.astype(np.int8)))
    return [[first + a, first + b - 1, at[a:b], *rest] for a, b in zip(steps[::2], steps[1::2]) if (b - a) * STEP > min(4, 0.8 * (last - first) * STEP)]


def stitched(lines):
    """Join lines that were cut where two stretches meet."""
    lines = sorted(lines, key=lambda t: t[0])
    out = []
    for t in lines:
        for other in reversed(out[-60:]):
            if other[3:] == t[3:] and -2 <= t[0] - other[1] <= 3 and abs(other[2][-1] - t[2][0]) < 0.3:
                skip = max(0, other[1] + 1 - t[0])
                other[2] = np.concatenate([other[2], np.full(max(0, t[0] - other[1] - 1), t[2][0]), t[2][skip:]])
                other[1] = other[0] + len(other[2]) - 1
                break
        else:
            out.append(list(t))
    return out


def kinds(osm, line, d):
    """What the road is paved with, for every metre: the tag of the OpenStreetMap way that runs along it."""
    import shapely

    ways = [(t, shapely.LineString(p)) for _, t, p in osm if t.get("highway") and len(p) > 1 and t["highway"] not in ("footway", "steps", "path")]
    tree = shapely.STRtree([w for _, w in ways])
    out = np.zeros(len(line), np.int8)
    forward = np.gradient(line, axis=0)
    forward /= np.maximum(1e-9, np.linalg.norm(forward, axis=1, keepdims=True))
    for i in range(0, len(line), 4):
        here = shapely.Point(line[i])
        best, kind = 1e9, 0
        for k in tree.query(here.buffer(6)):
            tags, way = ways[k]
            s = way.project(here)
            a, b = (np.array(way.interpolate(max(0, min(way.length, s + h))).coords[0]) for h in (-2, 2))
            t = (b - a) / max(1e-6, np.linalg.norm(b - a))
            gap = way.distance(here) + 10 * (1 - abs(t @ forward[i]))
            if gap < best and gap < 5:
                best, kind = gap, KIND.get(tags.get("surface"), 0)
        out[i : i + 4] = kind
    return out
