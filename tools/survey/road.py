"""The road itself: its true middle, width, markings and surface, metre by metre.

The course file says where a rider is after so many metres. Its line comes from OpenStreetMap and can lie a metre or
two beside the asphalt. Here it is moved sideways onto the road as swissTLM3D and the aerial photo show it. The
distances and heights of the course stay as they are.
"""

import json
from pathlib import Path

import cv2
import numpy as np
from pyproj import Geod
from scipy.interpolate import CubicHermiteSpline, CubicSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter1d, grey_dilation, maximum_filter1d, median_filter

ROOT = Path(__file__).resolve().parents[2]


def profile(course):
    return json.loads((ROOT / "studio/routes" / f"{course}.json").read_text())


def centreline(course, line, project, step=1.0):
    """The course's own line, with even bends. Returns distance, east/north and height every `step` metres."""
    raw = np.array(line)
    xy = np.column_stack(project.transform(*raw.T))
    ds = Geod(ellps="WGS84").inv(*raw[:-1].T, *raw[1:].T)[2]
    keep = np.r_[True, ds > 0.02]
    xy, ds = xy[keep], ds[keep[1:]]
    points = np.array([p[:4] for p in profile(course)["points"]])
    chain = np.r_[0, np.cumsum(ds)]
    length = points[-1, 0]
    chain *= length / chain[-1]
    d = np.linspace(0, length, round(length / step) + 1)
    delta = np.diff(xy, axis=0) / ds[:, None]
    tangent = np.vstack([delta[:1], (delta[1:] + delta[:-1]) / 2, delta[-1:]])
    # Extra knots on long pieces keep a bend from bowing out of the straight next to it.
    add = np.minimum(np.minimum(5, 0.3 * ds), np.diff(chain) * 0.35)
    knots = np.stack([chain[:-1], chain[:-1] + add, chain[1:] - add], 1).ravel()
    mid = np.stack([xy[:-1], xy[:-1] + delta * add[:, None], xy[1:] - delta * add[:, None]], 1)
    ends = np.stack([tangent[:-1], delta, delta], 1)
    road = CubicHermiteSpline(
        np.r_[knots, length], np.vstack([mid.reshape(-1, 2), xy[-1]]), np.vstack([ends.reshape(-1, 2), tangent[-1]])
    )(d)
    z = PchipInterpolator(points[:, 0], points[:, 1])(d)
    return d, smooth(road, d, 1.7), z


def detour(d, line, first, last, way, ease=500):
    """The line with another way from `first` to `last`, both metres along: the points it runs through. The course keeps its
    distances, so what the way is longer is spread over the road before and after it."""
    before, after = np.flatnonzero(d <= first), np.flatnonzero(d >= last)
    points = np.vstack([line[before[-1]], way, line[after[0]]])
    chain = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    ends = [(line[i + 4] - line[i - 4]) / np.linalg.norm(line[i + 4] - line[i - 4]) for i in (before[-1] - 4, after[0] + 4)]
    curve = CubicSpline(chain, points, bc_type=((1, ends[0]), (1, ends[1])))(np.arange(0.5, chain[-1] - 0.25, 0.5))
    whole = np.vstack([line[before], curve, line[after]])
    run = np.r_[0, np.cumsum(np.linalg.norm(np.diff(whole, axis=0), axis=1))]
    p, q = np.searchsorted(d, first - ease), len(whole) - (len(d) - np.searchsorted(d, last + ease))
    begin, end = d[p], d[q - len(whole) + len(d)]
    at = np.concatenate([d[:p], begin + (run[p:q] - run[p]) * (end - begin) / (run[q] - run[p]), d[q - len(whole) + len(d) :]])
    return np.column_stack([np.interp(d, at, whole[:, k]) for k in (0, 1)])


def onto(d, line, first, last, roads, reach=15):
    """The line on the axis of the official map between two places, where the mapped line lies beside the road."""
    import shapely
    from shapely.geometry import LineString

    axes = [
        LineString(part[:, :2]) for info, parts in roads for part in parts
        if CLASSES.get(info.get("OBJEKTART"), 0) >= 1.8 and len(part) > 1
    ]
    tree = shapely.STRtree(axes)
    right = rightward(line)
    here = np.flatnonzero((d >= first) & (d <= last))
    aside = np.zeros(len(d))
    at, found, now = [], [], 0.0
    for i in here:
        across = LineString([line[i] - right[i] * reach, line[i] + right[i] * reach])
        crossings = [g for k in tree.query(across) for g in shapely.get_parts(axes[k].intersection(across)) if g.geom_type == "Point"]
        if crossings:
            now = min(((np.array([g.x, g.y]) - line[i]) @ right[i] for g in crossings), key=lambda v: abs(v - now))
            at.append(d[i])
            found.append(now)
    aside[here] = np.interp(d[here], at, found)
    return line + right * smooth(aside, d, 4)[:, None]


def smooth(road, d, metres):
    """Even out a line, but leave its two ends where they are."""
    step = d[1] - d[0]
    even = gaussian_filter1d(road, metres / step, axis=0, mode="nearest")
    fade = np.minimum(1, np.minimum(d, d[-1] - d) / (4 * metres))
    return road + (even - road) * fade.reshape(-1, *[1] * (road.ndim - 1))


def rounded(xy, radius=3.6):
    """The line with its sharpest corners rounded, as one rides them. The points are a metre apart."""
    for _ in range(4):
        t = np.unwrap(np.arctan2(*np.gradient(xy, axis=0).T[::-1]))
        sharp = np.abs(np.gradient(t)) * radius - 1  # above 0 where the bend is tighter than the radius
        share = gaussian_filter1d(maximum_filter1d(np.clip(sharp * 4, 0, 1), 11, mode="nearest"), 2.0, mode="nearest")
        share *= np.clip(np.minimum(np.arange(len(xy)), np.arange(len(xy))[::-1]) / 12, 0, 1)
        if share.max() < 0.05:
            break
        xy = xy + (gaussian_filter1d(xy, 3.0, axis=0, mode="nearest") - xy) * share[:, None]
    return xy


def rightward(xy):
    """Unit vectors to the right of the direction of travel."""
    t = np.gradient(xy, axis=0)
    t /= np.maximum(1e-9, np.linalg.norm(t, axis=1, keepdims=True))
    return np.column_stack([t[:, 1], -t[:, 0]])


def strip(survey, xy, reach=11, across=0.1):
    """The photo beside the road, pulled straight: one row per point, one column per `across` metres, left to right."""
    offsets = np.arange(-reach, reach + across / 2, across)
    return offsets, sample(survey, xy[:, None, :] + rightward(xy)[:, None, :] * offsets[None, :, None])


def sample(survey, at, zoom=0.1, land=False):
    """Colours of the photo at a grid of places. It is read in squares of 200 m, only where the places are.
    land: from the photo that gives the land its colours, not from the newest."""
    from scipy.ndimage import map_coordinates

    from concurrent.futures import ThreadPoolExecutor

    out = np.zeros((*at.shape[:2], 3), np.uint8)
    grid, size = 200, round(200 / zoom)
    cells = np.unique(np.floor(at[:, [0, at.shape[1] // 2, -1]].reshape(-1, 2) / grid).astype(int), axis=0)
    get = lambda e, n: survey.photo(e * grid // 1000, n * grid // 1000, size, (e * grid, n * grid, e * grid + grid, n * grid + grid), land)  # noqa: E731
    with ThreadPoolExecutor(6) as pool:  # the first time most of the work is to wait for the server
        for _ in pool.map(lambda c: get(int(c[0]), int(c[1])) is None, cells):
            pass
    for e, n in cells:
        inside = (np.floor(at[..., 0] / grid) == e) & (np.floor(at[..., 1] / grid) == n)
        if not inside.any():
            continue
        x0, y0 = e * grid, n * grid
        part = get(int(e), int(n))
        if part is None:
            continue
        u, v = (at[inside][:, 0] - x0) / zoom - 0.5, (y0 + grid - at[inside][:, 1]) / zoom - 0.5
        out[inside] = np.stack(
            [map_coordinates(part[..., k], [v, u], order=1, mode="nearest") for k in range(3)], -1
        )
    return out


# Half the usual width of each class of road in swissTLM3D, in metres.
CLASSES = {
    "Ausfahrt": 3.0, "Einfahrt": 3.0, "Autobahn": 5.5, "Autostrasse": 4.6, "Raststaette": 4, "Verbindung": 3,
    "Zufahrt": 2.2, "Dienstzufahrt": 2, "10m Strasse": 5.3, "8m Strasse": 4.5, "6m Strasse": 3.45,
    "4m Strasse": 2.75, "3m Strasse": 1.8, "Platz": 3, "Autozug": 2, "Faehre": 2, "2m Weg": 1.15, "1m Weg": 0.6,
    "1m Wegfragment": 0.6, "2m Wegfragment": 1.15, "Markierte Spur": 0.6, "Provisorium": 1.5, "Klettersteig": 0.4,
}


def follow(cost, bend):
    """The cheapest way down a cost picture, moving at most one column per row. bend: price of each such step."""
    rows, cols = cost.shape
    total = cost[0].copy()
    back = np.zeros((rows, cols), np.int8)
    big = 1e9
    for i in range(1, rows):
        left = np.r_[big, total[:-1]] + bend
        right = np.r_[total[1:], big] + bend
        best = np.minimum(np.minimum(left, right), total)
        back[i] = np.where(best == total, 0, np.where(best == left, -1, 1))
        total = best + cost[i]
    way = np.empty(rows, int)
    way[-1] = np.argmin(total)
    for i in range(rows - 1, 0, -1):
        way[i - 1] = way[i] + back[i, way[i]]
    return way


def edges(offsets, photo, expected, step, least=1.1):
    """Left and right edge of the asphalt in a strip, as offsets in metres. expected: half the width of the class.
    least: no edge lies nearer to the middle than this. Both can be pairs, for the left and the right side."""
    from scipy.ndimage import uniform_filter1d

    pair = lambda v: v if isinstance(v, tuple) else (v, v)  # noqa: E731
    expected, least = pair(expected), pair(least)
    across = offsets[1] - offsets[0]
    rgb = photo.astype(np.float32)
    # Evening out along the road drops cars, dashes and leaves. Logarithms make a shadow a constant step.
    n = max(3, round(5 / step) | 1)
    even = np.stack([median_filter(rgb[..., k], size=(n, 3), mode="nearest") for k in range(3)], -1)
    value = np.log(even + 12)
    light = value.mean(-1)
    colour = value - light[..., None]
    wide = round(0.6 / across)
    inside = uniform_filter1d(np.concatenate([light[..., None] * 0.6, colour * 2.4], -1), wide, axis=1, mode="nearest")
    shift = round(0.4 / across)
    ahead = np.roll(inside, -shift, 1) - np.roll(inside, shift, 1)
    contrast = np.linalg.norm(ahead, axis=-1)
    contrast /= np.maximum(0.05, np.quantile(contrast, 0.9, axis=1, keepdims=True))
    contrast = uniform_filter1d(contrast, max(3, round(4 / step)), axis=0, mode="nearest")
    # Grass, soil and rock just outside make a likelier edge than another strip of asphalt.
    green = uniform_filter1d(colour[..., 1] - np.maximum(colour[..., 0], colour[..., 2]) * 0.6, wide, axis=1, mode="nearest")
    out = []
    for side, usual, inner in zip((-1, 1), expected, least):
        beyond = np.roll(green, -side * shift, 1) - np.roll(green, side * shift, 1)
        score = contrast + np.clip(beyond * 5, -0.4, 0.9)
        away = side * offsets[None, :] - usual[:, None]
        cost = -score + 0.55 * (away / np.maximum(0.7, 0.28 * usual[:, None])) ** 2
        cost[side * offsets[None, :] < np.broadcast_to(inner, usual.shape)[:, None]] = 60
        thin = max(1, round(1 / step))
        way = follow(np.add.reduceat(cost, np.arange(0, len(cost), thin), axis=0), 0.75)
        at = np.interp(np.arange(len(cost)), np.arange(len(way)) * thin + thin / 2, offsets[way])
        out.append(gaussian_filter1d(at, 3 / step, mode="nearest"))
    return out


def smooth_band(offsets, photo, step, left, right):
    """Edges corrected by how smooth the photo is. Dust and rock can have the very colour of the asphalt, but never its even
    face. left, right: the edges found by colour, which only ever move inwards here."""
    from scipy.ndimage import uniform_filter

    grey = cv2.cvtColor(photo, cv2.COLOR_RGB2LAB)[..., 0].astype(np.float32)
    across = offsets[1] - offsets[0]
    size = (max(3, round(0.8 / step)), max(3, round(0.5 / across)))
    rough = np.sqrt(np.maximum(uniform_filter(grey * grey, size) - uniform_filter(grey, size) ** 2, 0))
    block = round(12 / step)
    rows = np.arange(0, len(photo), round(4 / step))
    found = np.full((2, len(rows)), np.nan)
    for n, i in enumerate(rows):
        part = rough[max(0, i - block // 2) : i + block // 2 + 1]
        r = np.median(part, 0)
        r = np.minimum(median_filter(r, round(0.9 / across) | 1, mode="nearest"), r)  # painted lines
        gain = 0.5 - np.clip(np.log((r + 0.5) / 1.6) / np.log(6.5 / 1.6), 0, 1)
        total = np.r_[0, np.cumsum(gain)] * across
        # The stretch with the largest sum: asphalt adds to it, rough ground takes away.
        best, low, a = 0.9, 0, 0
        for b in range(1, len(total)):
            if total[b - 1] < total[low]:
                low = b - 1
            if total[b] - total[low] > best and abs((offsets[low] + offsets[b - 1]) / 2) < 4 and (b - low) * across > 2.4:
                best, a, end = total[b] - total[low], low, b - 1
                found[:, n] = offsets[a], offsets[end]
    ok = np.isfinite(found[0])
    if ok.sum() < 3:
        return left, right
    at = np.arange(len(photo))
    out = []
    for side, edge, line in zip((-1, 1), (left, right), found):
        line = np.interp(at, rows[ok], gaussian_filter1d(median_filter(line[ok], 5, mode="nearest"), 1.0, mode="nearest"))
        # Where no band was found for a while, nothing is known.
        next_ = rows[ok][np.minimum(np.searchsorted(rows[ok], at), ok.sum() - 1)], rows[ok][np.maximum(np.searchsorted(rows[ok], at) - 1, 0)]
        near = np.minimum(np.abs(at - next_[0]), np.abs(at - next_[1])) * step
        inwards = side * (edge - line) * np.clip((20 - near) / 8, 0, 1)  # metres that the band ends before the edge
        out.append(edge - side * np.clip(inwards - 0.35, 0, None) * np.clip((inwards - 0.35) / 0.5, 0, 1))
    return tuple(out)


def lined(offsets, photo, step, left, right, most=3.6):
    """Edges set by the white lines along the road. Dust and ash beside it can be as dark or as even as asphalt, but a long
    white line with asphalt in front of it belongs to the road, and little of the road lies beyond the last one.
    most: how far beyond the edge a line is looked for, in metres."""
    from scipy.ndimage import uniform_filter, uniform_filter1d

    across, thin = offsets[1] - offsets[0], max(1, round(1 / step))
    n = len(photo) // thin
    rows, spots = np.arange(n), np.arange(len(offsets))
    metres = lambda v: v[: n * thin].reshape(n, thin, -1).mean(1)  # noqa: E731
    light = (photo.astype(np.float32) / 255) ** 2.2 @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    light = np.log(light + 0.004)
    k = round(0.4 / across)  # a line is thin, a strip of gravel is not
    paint = light - np.maximum(np.roll(light, k, 1), np.roll(light, -k, 1))
    paint = metres(np.clip((paint - 0.03) / 0.12, 0, 1))
    bright = metres(light)
    colour = metres(photo.max(2).astype(np.float32) - photo.min(2))
    even = median_filter(bright, size=(9, 1), mode="nearest")
    grey = cv2.cvtColor(photo, cv2.COLOR_RGB2LAB)[..., 0].astype(np.float32)
    size = (max(3, round(0.8 / step)), max(3, round(0.5 / across)))
    rough = np.sqrt(np.maximum(uniform_filter(grey * grey, size) - uniform_filter(grey, size) ** 2, 0))
    rough = median_filter(metres(rough), size=(11, 1), mode="nearest")
    column = lambda x: np.clip(np.rint((x - offsets[0]) / across).astype(int), 0, len(offsets) - 1)  # noqa: E731
    left, right = (np.interp(rows * thin + (thin - 1) / 2, np.arange(len(v)), v) for v in (left, right))
    for _ in range(3):  # with better edges the middle is a better place to start from
        middle = median_filter((left + right) / 2, 31, mode="nearest")
        here = np.abs(offsets[None] - middle[:, None]) < 1.4
        own = np.nanmedian(np.where(here, even, np.nan), axis=1)
        asphalt = np.abs(even - own[:, None]) < 0.24
        plain = np.nanmedian(np.where(here, colour, np.nan), axis=1)
        out = []
        for side, edge in ((-1, left), (1, right)):
            away = side * (offsets[None] - middle[:, None])  # metres from the middle outwards
            first, last = np.full(n, 1.2), side * (edge - middle) + most
            best, clear = np.full(n, np.nan), np.full(n, np.nan)
            for _ in range(6):
                inside = (away > first[:, None]) & (away < last[:, None])
                way = follow(np.where(inside, 1 - paint, 1.6), 0.25)
                strong = np.max([paint[rows, np.clip(way + k, 0, len(offsets) - 1)] for k in (-1, 0, 1)], 0) * inside[rows, way]
                share = uniform_filter1d((strong > 0.5) * 1.0, 25, mode="nearest")
                found = median_filter((share > 0.6).astype(np.uint8), 15, mode="nearest") > 0
                steps = np.flatnonzero(np.diff(np.r_[0, found.astype(np.int8), 0]))
                pieces = [(a, b) for a, b in zip(steps[::2], steps[1::2]) if b - a > 18]
                if not pieces:
                    break
                at = median_filter(away[rows, way], 5, mode="nearest")
                way_there = (away > np.where(np.isfinite(best), best + 0.3, 0.8)[:, None]) & (away < at[:, None] - 0.3)
                like, calm = ((v & way_there).sum(1) / np.maximum(way_there.sum(1), 1) for v in (asphalt, rough < 3))  # how much of the way to it is asphalt
                before = (away > at[:, None] - 1.4) & (away < at[:, None] - 0.3)
                close = (asphalt & before).sum(1) / np.maximum(before.sum(1), 1)
                shown = np.max([bright[rows, np.clip(way + k, 0, len(offsets) - 1)] for k in (-1, 0, 1)], 0) - own
                tint = colour[rows, way] - plain
                for a, b in pieces:
                    good, second = np.median(like[a:b]) > 0.68, np.isfinite(best[a:b])
                    if second.mean() > 0.3:
                        # Behind the first line comes another lane or a cycle path, and then a line as white as the first.
                        # Ash and gravel up to a wall or a kerb are neither as even nor as clear.
                        good &= np.median((at - best)[a:b][second]) < 4.4 and np.median(shown[a:b]) > 0.62 * np.median(clear[a:b][second])
                        good &= np.median(calm[a:b]) > 0.28
                    good &= np.median(tint[a:b]) < 7  # paint is as grey as asphalt, a rim of concrete with earth on it is not
                    good &= np.median(close[a:b]) > 0.5  # the white wall behind a pavement has the pavement in front of it
                    if np.median((at + side * middle)[a:b]) < 1.3:
                        # Where cars are parked along one side, the line in the middle of the road can look like its edge. The
                        # map has its line there as well.
                        first[a:b] = at[a:b] + 0.5
                    elif good:
                        best[a:b] = at[a:b]
                        clear[a:b] = shown[a:b]
                        first[a:b] = at[a:b] + 0.5
                    else:
                        last[a:b] = at[a:b] - 0.4
            usual = side * (edge - middle)
            known = np.flatnonzero(np.isfinite(best))
            if len(known):
                # How far the asphalt goes on beyond the line: as grey and as even as in the middle.
                beyond = np.arange(0.5, 1.6, across)
                k = column(middle[:, None] + side * (np.where(np.isfinite(best), best, 0)[:, None] + beyond))
                same = (np.abs(even[rows[:, None], k] - own[:, None]) < 0.2) & (rough[rows[:, None], k] < 2.7)
                rest = np.where(same.all(1), beyond[-1], beyond[np.argmin(same, 1)]) - 0.15
                rest = median_filter(np.where(np.isfinite(best), rest, 0.35), 21, mode="nearest")
                line = np.interp(rows, known, (best + rest)[known])
                i = np.searchsorted(known, rows)
                after, before = known[np.minimum(i, len(known) - 1)], known[np.maximum(i - 1, 0)]
                near = np.minimum(np.abs(rows - after), np.abs(rows - before))
                # Where a line stops for a while, at a junction or where it is worn, the edge goes straight on.
                short = (after > before) & (after - before < 90) & (np.abs(line[after] - line[before]) < 1.5)
                usual = usual + (line - usual) * np.where(short, 1, np.clip((24 - near) / 12, 0, 1))
            out.append(middle + side * gaussian_filter1d(usual, 2, mode="nearest"))
        moved = max(np.abs(out[0] - left).max(), np.abs(out[1] - right).max())
        left, right = out
        if moved < 0.3:
            break
    return tuple(np.interp(np.arange(len(photo)), rows * thin + (thin - 1) / 2, v) for v in (left, right))


def steady(line, left, right, step, slope=0.08):
    """Both edges of the road, as offsets from a line, without sudden steps.

    With nothing but a photo to go by, now the last painted line looks like the edge and now the wall behind the parked
    cars, and from one to the other the road would swing aside as no road does. Here an edge comes and goes at a small
    angle, always on the inner side. A bay or the mouth of a side road is left to the ground beside the road. In bends
    the map is often off by a few metres, and there both edges can move together.
    """
    from scipy.ndimage import grey_closing, grey_erosion, grey_opening

    rows = lambda metres: round(metres / step) | 1  # noqa: E731
    t = np.gradient(gaussian_filter1d(line, 4 / step, axis=0, mode="nearest"), axis=0)
    way = np.unwrap(np.arctan2(t[:, 1], t[:, 0]))
    k = rows(25)
    turn = np.degrees(np.abs(np.roll(way, -k) - np.roll(way, k)))
    turn[:k], turn[-k:] = 0, 0
    bend = np.clip((maximum_filter1d(turn, rows(50), mode="nearest") - 10) / 15, 0, 1)
    a, b = np.gradient(left), np.gradient(right)
    both = np.cumsum(np.where(a * b > 0, np.sign(a) * np.minimum(np.abs(a), np.abs(b)), 0) * bend)
    cone = slope * step * np.abs(np.arange(-rows(80), rows(80) + 1))
    out = []
    for side, edge in ((-1, left), (1, right)):
        even = grey_closing(grey_opening(side * (edge - both), rows(40), mode="nearest"), rows(25), mode="nearest")
        out.append(both + side * gaussian_filter1d(grey_erosion(even, structure=-cone, mode="nearest"), 3 / step, mode="nearest"))
    return tuple(out)


def between(xy, half, shapes, reach=7.0):
    """Keep a road out of the houses beside it. In a dark alley the photo does not show where it runs.

    shapes: the ground of each house as triangles. Returns the line, half its width, and the room to the nearest house on
    the left and on the right (reach + 2 where there is none).
    """
    import shapely

    homes = shapely.union_all([shapely.union_all([shapely.Polygon(t) for t in s if len(s)]).buffer(0.12) for s in shapes])
    parts = [p for p in getattr(homes, "geoms", [homes]) if not p.is_empty]
    tree = shapely.STRtree(parts)
    right = rightward(xy)
    far = reach + 2
    gap = np.tile([-far, far], (len(xy), 1))
    near = np.unique(tree.query(shapely.points(xy), predicate="dwithin", distance=far)[0]) if parts else []
    shift, tight = np.zeros(len(xy)), half.copy()
    for i in near:
        cut = shapely.LineString([xy[i] - right[i] * far, xy[i] + right[i] * far])
        free = cut.difference(shapely.union_all([parts[k] for k in tree.query(cut, predicate="intersects")]))
        rooms = [np.sort(((np.array(p.coords) - xy[i]) @ right[i])[[0, -1]]) for p in getattr(free, "geoms", [free]) if not p.is_empty]
        rooms = [(a, b) for a, b in rooms if b - a > 1.7 and a < reach and b > -reach]
        if not rooms:
            continue  # it runs through a building
        a, b = min(rooms, key=lambda r: max(r[0], -r[1], 0) + (0.5 if r[1] - r[0] < 2.4 else 0))
        gap[i] = a, b
        tight[i] = min(half[i], (b - a) / 2 - 0.1)
        shift[i] = np.clip(0, a + tight[i] + 0.1, b - tight[i] - 0.1)
    if np.abs(shift).max() < 0.02:
        return xy, half, np.stack([-gap[:, 0], gap[:, 1]])
    # It keeps clear of a corner some metres before and after it, and comes and goes at a small angle.
    cone = -0.1 * np.abs(np.arange(-40, 41))
    aside = lambda v: grey_dilation(maximum_filter1d(np.maximum(v, 0), 7, mode="nearest"), structure=cone, mode="nearest")  # noqa: E731
    shift = gaussian_filter1d(np.maximum(aside(shift), 0) - np.maximum(aside(-shift), 0), 2.5, mode="nearest")
    tight = np.minimum(tight, gaussian_filter1d(tight, 3, mode="nearest"))
    moved = np.flatnonzero(np.abs(shift) > 0.3)
    if len(moved):
        runs = np.split(moved, np.flatnonzero(np.diff(moved) > 5) + 1)
        print("road moved out of houses at", [(int(r[0]), int(r[-1]), round(float(np.abs(shift[r]).max()), 1)) for r in runs], flush=True)
    return xy + right * shift[:, None], tight, np.stack([shift - gap[:, 0], gap[:, 1] - shift])


def classes(roads, xy, right):
    """What swissTLM3D says about the road under each point: its class and how far its axis lies to the right."""
    import shapely
    from shapely.geometry import LineString

    lines, half = [], []
    for info, parts in roads:
        kind = info.get("OBJEKTART", "")
        if kind not in CLASSES or CLASSES[kind] < 1:
            continue
        for part in parts:
            if len(part) > 1:
                lines.append(LineString(part[:, :2]))
                half.append(CLASSES[kind])
    tree = shapely.STRtree(lines)
    forward = np.column_stack([-right[:, 1], right[:, 0]])
    width = np.full(len(xy), np.nan)
    aside = np.full(len(xy), np.nan)
    for i in range(0, len(xy)):
        here = shapely.Point(xy[i])
        best = 1e9
        for k in tree.query(here.buffer(9)):
            line = lines[k]
            s = line.project(here)
            q = np.array(line.interpolate(s).coords[0])
            a = np.array(line.interpolate(max(0, s - 2)).coords[0])
            b = np.array(line.interpolate(min(line.length, s + 2)).coords[0])
            t = (b - a) / max(1e-6, np.linalg.norm(b - a))
            turn = 1 - abs(t @ forward[i])
            gap = np.linalg.norm(q - xy[i])
            if turn < 0.12 and gap + 12 * turn < best:
                best, width[i], aside[i] = gap + 12 * turn, half[k], (q - xy[i]) @ right[i]
    return width, aside
