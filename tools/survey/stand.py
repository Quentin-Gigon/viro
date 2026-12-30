"""Every tree and bush of a square: where it stands, how tall and wide it is, what kind, and its colour in the photo.

Trees are the peaks of the laser-scanned surface above the bare ground. Houses, masts and boulders stand out too, so
the photo and the maps have a say.
"""

import math

import cv2
import numba
import numpy as np
from scipy.ndimage import binary_dilation, gaussian_filter, maximum_filter, median_filter

import daylight
import pack

SPRUCE, LARCH, BROAD, BUSH = range(4)


@numba.njit(cache=True)
def _pick(rows, cols, height, spread, base, shape):
    """Peaks from the tallest down, none too close to a taller one. spread: metres apart per metre of height."""
    taken = np.zeros(shape, np.int32) - 1
    keep = np.zeros(len(rows), np.bool_)
    for n in range(len(rows)):
        reach = (base + spread[n] * height[n]) * 2  # in cells of half a metre
        r = int(np.ceil(reach / 2))
        i, j = rows[n] // 2, cols[n] // 2
        free = True
        for a in range(max(0, i - r), min(shape[0], i + r + 1)):
            for b in range(max(0, j - r), min(shape[1], j + r + 1)):
                k = taken[a, b]
                if k >= 0 and (rows[k] - rows[n]) ** 2 + (cols[k] - cols[n]) ** 2 < reach * reach:
                    free = False
                    break
            if not free:
                break
        if free:
            keep[n] = True
            taken[i, j] = n
    return keep


def shrubs(tall, colour, away):
    """Low growth, where single plants cannot be told apart: as many bushes as it takes to cover what the scan shows.

    tall: height of the growth, 0 where trees or something else stands. away: metres from the road. Rows as in `find`.
    """
    out = []
    low = np.where((tall > 0.4) & (tall < 4.4), tall, 0)
    for size, (near, far) in ((4, (0, 90)), (6, (90, 260)), (9, (260, 550)), (13, (550, 1e9))):
        rows, cols = (n // size for n in low.shape)
        cut = low[: rows * size, : cols * size]
        blocks = lambda v: v.reshape(rows, size, cols, size)  # noqa: E731
        some = blocks(cut > 0).mean((1, 3))
        middle = away[size // 2 :: size, size // 2 :: size][:rows, :cols]
        i, j = np.nonzero((some > 0.3) & (middle >= near) & (middle < far))
        if not len(i):
            continue
        w = blocks(cut).transpose(0, 2, 1, 3)[i, j]
        total = w.sum((1, 2))
        step = np.arange(size)
        y, x = (w.sum(2) * step).sum(1) / total, (w.sum(1) * step).sum(1) / total
        height = np.quantile(w.reshape(len(w), -1), 0.92, axis=1) * 1.06 + 0.1
        radius = size / 2 * (0.42 + 0.42 * some[i, j])
        row, col = i * size + y, j * size + x
        seen = colour[row.astype(int), col.astype(int)]
        # What is taller than a bush is a thicket of young trees.
        young = height > 3.1 + 0.5 * np.sin(row * 1.3 + col * 0.7)
        radius = np.maximum(radius, np.where(young, 0.27, 0.42) * height)
        out.append(np.column_stack([row, col, height, radius, np.where(young, BROAD, BUSH), seen]))
    return np.concatenate(out) if out else np.zeros((0, 8))


def find(top, low, colour, houses, mix, larches, keep_out, away):
    """All trees of a grid of half-metre cells with north at the top.

    top, low: surface and ground. colour: linear RGB of the photo without its light, same grid. houses: True on
    buildings. mix: share of broadleaved trees in per cent, below 0 where unknown. larches: share of larches among
    conifers in the high mountains. keep_out: True where nothing can grow (the road). away: metres from the road.
    Returns rows of [row, column, height, radius, kind, r, g, b]; kind 0 spruce, 1 larch, 2 broadleaved, 3 bush.
    """
    tall = np.nan_to_num(top - low)
    tall[binary_dilation(houses, iterations=2)] = 0
    lab = to_lab(colour)
    # Stones and roofs are grey, plants are not. Shade can hide the colour, so only clear cases count.
    grey = median_filter(((lab[..., 2] < 6) & (lab[..., 0] > 42)).astype(np.uint8), 5) > 0
    tall[grey] = 0
    tall[keep_out] = 0
    tall = np.where(median_filter(tall, 3) < 0.35 * tall, 0, tall)  # wires and poles are one cell wide
    smooth = gaussian_filter(np.minimum(tall, 48), 1.1)
    peak = (smooth == maximum_filter(smooth, 3)) & (smooth > 0.55)
    i, j = np.nonzero(peak)
    if not len(i):
        return np.zeros((0, 8), np.float32)
    h = maximum_filter(tall, 5)[i, j]
    order = np.argsort(-smooth[i, j], kind="stable")
    i, j, h = i[order], j[order], h[order]
    # Conifers are pointed, broadleaved trees round: how much lower the crown is a little way out.
    wide = np.clip(0.055 * h, 0.7, 2.2)
    ring = np.mean([smooth[np.clip(i + np.rint(2 * wide * np.sin(a)).astype(int), 0, len(tall) - 1), np.clip(j + np.rint(2 * wide * np.cos(a)).astype(int), 0, tall.shape[1] - 1)] for a in np.arange(8) * np.pi / 4], 0)
    point = np.clip((smooth[i, j] - ring) / np.maximum(1, h), 0, 0.6)
    soft = np.dstack([gaussian_filter(colour[..., k], 2.0) for k in range(3)])
    seen = soft[i, j]
    tone = to_lab(seen[None])[0]
    share = mix[np.minimum(i * mix.shape[0] // len(tall), mix.shape[0] - 1), np.minimum(j * mix.shape[1] // tall.shape[1], mix.shape[1] - 1)]
    ground = low[i, j]
    leafy = np.where(share < 0, 0.4 if larches < 0.5 else 0.0, (share - 45) / 28) + (0.13 - point) * 9 + (tone[:, 0] - 40) / 16 + (tone[:, 2] - 24) / 22 - np.clip((ground - 1450) / 160, 0, 3)
    rng = np.random.default_rng(int(ground.sum()) % 2**31)
    leafy += rng.normal(0, 0.35, len(leafy))
    kind = np.where(leafy > 0, 2, 0)
    light = (tone[:, 0] > 38 + rng.normal(0, 4, len(i))) & (ground > 900)
    kind[(kind == 0) & (rng.random(len(i)) < larches * np.where(light, 1.5, 0.55))] = 1
    kind[h < 3.4] = 3
    kind[(h < 3.4) & (h > 2.2) & (point > 0.24) & (leafy < 0)] = 0  # a young spruce
    keep = _pick(i, j, h.astype(float), np.where(kind == 2, 0.17, np.where(kind == 3, 0.25, 0.085)), 0.75, (len(tall) // 2 + 1, tall.shape[1] // 2 + 1))
    i, j, h, kind, seen = i[keep], j[keep], h[keep], kind[keep], seen[keep]
    # The crown is as wide as the ground that is nearer to this tree than to any other.
    from scipy.spatial import cKDTree

    a, b = np.nonzero(tall > np.maximum(0.8, 0.12 * maximum_filter(tall, 9)))
    if len(a):
        gap, owner = cKDTree(np.column_stack([i, j])).query(np.column_stack([a, b]), distance_upper_bound=22)
        ok = np.isfinite(gap)
        area = np.bincount(owner[ok], minlength=len(i)) / 4
    else:
        area = np.zeros(len(i))
    radius = np.sqrt(area / np.pi) * 1.16
    low_, high_ = np.array([[0.1, 0.1, 0.2, 0.4], [0.24, 0.26, 0.55, 1.15]])[:, kind]
    radius = np.clip(radius, np.maximum(0.45, low_ * h), high_ * h + 0.4)
    # What is lower than a tree is filled in as bushes.
    trees = kind != BUSH
    crown = np.zeros(tall.shape, np.uint8)
    for y, x, r in zip(i[trees], j[trees], radius[trees] * 2):
        cv2.circle(crown, (int(x), int(y)), max(1, int(r * 0.8)), 1, -1)
    rest = shrubs(np.where(crown > 0, 0, tall), soft, away)
    found = np.column_stack([i, j, h, radius, kind, seen])[trees]
    return np.concatenate([found, rest]).astype(np.float32)


@numba.njit(parallel=True, cache=True)
def _horizon(top, row, col, eye, start, dx, dy, cell, reach):
    """Tangent of the angle to the edge of what stands in one direction, for single spots."""
    out = np.empty(len(row), np.float32)
    rows, cols = top.shape
    for n in numba.prange(len(row)):
        high, s = -1.0, start[n]
        while s < reach:
            i, j = int(row[n] + dy * s / cell), int(col[n] + dx * s / cell)
            if i < 0 or j < 0 or i >= rows or j >= cols:
                break
            high = max(high, (top[i, j] - eye[n]) / s)
            s += max(cell, s * 0.05)
        out[n] = high
    return out


def light(trees, top, low, cell, sun, reach=60):
    """Share of the sun and of the sky at the lower and the upper part of every tree, 0 to 1. Grids as in `find`."""
    i, j, h, r = (trees[:, k].astype(np.float64) for k in range(4))
    ground = low[i.astype(int), j.astype(int)]
    flat = math.hypot(sun[0], sun[2])
    out = []
    for part in (0.3, 0.82):
        eye, start = ground + part * h, r * (1.15 - 0.6 * part) + 0.6
        edge = _horizon(top, i, j, eye, start, sun[0] / flat, sun[2] / flat, cell, reach)
        sky = 0
        for k in range(8):
            a = 2 * math.pi * (k + 0.5) / 8
            t = np.maximum(0, _horizon(top, i, j, eye, start, math.cos(a), math.sin(a), cell, 24))
            sky = sky + 1 / (1 + t * t) / 8
        out += [np.clip((sun[1] / flat - edge) / 0.35 + 0.5, 0, 1), sky]
    return np.column_stack(out)


def species(trees, plants, rng):
    """Which of the grown plants stands for each tree: one of its kind with about the same shape and size."""
    names = [p["name"] for p in plants]
    slim, grown = np.array([p["tall"] / p["wide"] for p in plants]), np.array([p["tall"] for p in plants])
    out = np.zeros(len(trees), int)
    for kind, name in enumerate(("spruce", "larch", "broad", "bush")):
        mine = [k for k, n in enumerate(names) if n.startswith(name)]
        on = np.flatnonzero(trees[:, 4] == kind)
        if not len(on):
            continue
        shape = trees[on, 2] / trees[on, 3]
        away = np.abs(np.log(shape[:, None] / slim[mine])) + 0.8 * np.abs(np.log(trees[on, 2][:, None] / grown[mine])) + rng.normal(0, 0.3, (len(on), len(mine)))
        out[on] = np.array(mine)[np.argmin(away, 1)]
        if kind == BROAD:
            out[on[(shape > 5.2) & (trees[on, 2] > 12)]] = names.index("poplar0")
    return out


def block(trees, shares, plant, plants, side, height, base):
    """The trees of a square as bytes: place, size, plant, colour compared with the plant's own, sun and sky."""
    order = np.lexsort((trees[:, 1] // 64, trees[:, 0] // 64))
    trees, shares, plant, height = trees[order], shares[order], plant[order], height[order]
    mean = np.array([p["mean"] for p in plants])[plant]
    tint = (trees[:, 5:8] + 0.004) / (mean + 0.004)
    # The photo of a single tree is noisy, and part of the difference is the light in it.
    grey = np.exp(np.log(tint).mean(1, keepdims=True))
    tint = np.clip(grey, 0.5, 1.9) ** 0.75 * np.clip(tint / grey, 0.72, 1.4) ** 0.8
    wide = [(trees[:, 1] + 0.5) * 0.5 / side * 65535, (trees[:, 0] + 0.5) * 0.5 / side * 65535, (height - base) * 10]
    fours = [np.rint(shares[:, k] * 15) + 16 * np.rint(shares[:, k + 2] * 15) for k in (0, 1)]  # low part, high part
    small = [trees[:, 2] / 0.2, trees[:, 3] / 0.05, plant, *(128 + 64 * np.log2(tint)).T, *fours]
    return b"".join(pack.planes(np.clip(np.rint(c), 0, 65535).astype(np.int64), 2) for c in wide) + b"".join(
        np.clip(np.rint(c), 0, 255).astype(np.uint8).tobytes() for c in small
    )


def to_lab(light):
    return cv2.cvtColor(daylight.display(light).astype(np.float32), cv2.COLOR_RGB2LAB)
