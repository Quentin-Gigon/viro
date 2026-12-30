"""Boulders where they lie: pale grey spots in the green of the aerial photo, each with its own size and direction."""

import cv2
import numpy as np
from scipy.ndimage import find_objects, gaussian_filter, label, uniform_filter

import daylight
import kinds

CELL = 0.5
LARGEST = 64  # cells. A larger grey patch is scree or bare rock, not a boulder.
REACH = 240  # metres from the road


def grey(light):
    """Where the photo shows bare stone. light: evened photo, one value per cell."""
    lab = cv2.cvtColor(daylight.display(light).astype(np.float32), cv2.COLOR_RGB2LAB)
    bright, red, yellow = lab[..., 0], lab[..., 1], lab[..., 2]
    around = cv2.blur(bright, (13, 13))
    return (yellow < 11) & (np.abs(red) < 5.5) & (bright > 40) & (bright > around + 3), bright


def find(light, low, top, cells, taken, away, rng):
    """[row, column, length, width, height, turn, r, g, b] of every boulder, and the cells they lie on.

    low, top: ground and surface. taken: roofs, roads, walls. away: metres from the road.
    """
    open_ = np.isin(cells, (kinds.MEADOW, kinds.PASTURE, kinds.SCREE, kinds.ROCK, kinds.WOOD, kinds.MARSH)) & ~taken & (away < REACH)
    pale, bright = grey(light)
    mask = pale & open_
    names, count = label(mask)
    smooth = gaussian_filter(low, 5)
    out, under = [], np.zeros(mask.shape, bool)
    for k, box in enumerate(find_objects(names), 1):
        on = names[box] == k
        n = int(on.sum())
        if n < 2 or n > LARGEST:
            continue
        i, j = np.nonzero(on)
        i, j = i + box[0].start, j + box[1].start
        w = np.maximum(bright[i, j] - 36, 1)
        y, x = (i * w).sum() / w.sum(), (j * w).sum() / w.sum()
        # Its size and direction from how its cells spread. A cell itself is spread out by its own size.
        a, b, c = (w * (i - y) ** 2).sum() / w.sum() + 0.08, (w * (j - x) ** 2).sum() / w.sum() + 0.08, (w * (i - y) * (j - x)).sum() / w.sum()
        mean, gap = (a + b) / 2, np.hypot((a - b) / 2, c)
        long_, wide = (float(np.clip(3.6 * np.sqrt(max(v, 0.03)) * CELL, 0.45, 6)) for v in (mean + gap, mean - gap))
        if long_ > 3.2 * wide or long_ < away[int(y), int(x)] / 130:
            continue
        turn = 0.5 * np.arctan2(2 * c, b - a)
        stands = float((top[i, j] - smooth[i, j]).max())
        if stands > 3.5 and stands > long_:  # the top of a tree
            continue
        if stands < 0.22 + 0.12 * wide:  # a bare slab or gravel, which lies as flat as the grass
            continue
        wide = max(wide, 0.5 * long_)
        tall = float(np.clip(stands * 0.9 + 0.1, 0.36 * wide, 0.85 * wide))
        colour = np.quantile(light[i, j], 0.7, axis=0)
        out.append([y, x, long_, wide, tall, turn, *colour])
        under[i, j] = True
    # Loose stones on scree beside the road, too small for the photo.
    bare = np.isin(cells, (kinds.SCREE, kinds.ROCK)) & ~taken & (away < 70) & ~under
    share = uniform_filter(bare.astype(np.float32), 5)
    i, j = np.nonzero(bare & (rng.random(bare.shape) < 0.045 * np.clip(1.25 - away / 70, 0, 1)) & (share > 0.5))
    for y, x in zip(i, j):
        size = float(np.clip(rng.lognormal(-1.05, 0.5), 0.16, 1.5))
        out.append([y, x, size, size * rng.uniform(0.6, 0.95), size * rng.uniform(0.4, 0.75), rng.uniform(0, np.pi), *light[y, x]])
    return np.array(out, float).reshape(-1, 9), under


def lie(low):
    """The ground below boulders, without the boulders: its height and how it leans (east, south), per cell."""
    calm = gaussian_filter(low, 4)
    east, _, south = daylight.normals(calm, CELL)
    return calm, east, south


def block(found, side, foot, lean, base):
    """15 bytes for each: place as a share of the side, height above the base in 2 cm, sizes in 5 cm, turn, colour, how
    the ground leans there."""
    x, z = (found[:, 1] + 0.5) * CELL / side, (found[:, 0] + 0.5) * CELL / side
    two = lambda v: np.clip(np.rint(v), 0, 65535).astype("<u2")  # noqa: E731
    one = lambda v: np.clip(np.rint(v), 0, 255).astype(np.uint8)  # noqa: E731
    columns = [two(x * 65535), two(z * 65535), two((foot - base) / 0.02)]
    parts = [c.view(np.uint8).reshape(-1, 2).T.tobytes() for c in columns]
    parts += [one(found[:, k] / 0.05).tobytes() for k in (2, 3, 4)]
    parts.append(one((found[:, 5] % np.pi) / np.pi * 255).tobytes())
    parts += [one(np.sqrt(np.clip(found[:, k], 0, 1)) * 255).tobytes() for k in (6, 7, 8)]
    parts += [one(v * 127 + 128).tobytes() for v in lean]
    return b"".join(parts)
