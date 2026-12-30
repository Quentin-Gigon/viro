"""What a rider can see: from how near is each patch of land in view, anywhere along the course?"""

import math

import numba
import numpy as np

EARTH = 6371000 / 0.87  # light bends down a little over the ground


@numba.njit(cache=True, parallel=True)
def sweep(z, cell, eyes, reach, rays, slack):
    """z: heights, rows south to north. eyes: (column, row, height). Nearest distance of view per cell, else inf."""
    rows, cols = z.shape
    seen = np.full((rows, cols), np.inf, np.float32)
    steps = int(reach / cell)
    for r in numba.prange(rays):
        angle = 2 * math.pi * r / rays
        dx, dy = math.cos(angle), math.sin(angle)
        for k in range(len(eyes)):
            x0, y0, h = eyes[k]
            high = -1e9
            s = 1.0
            while s < steps:
                x, y = x0 + dx * s, y0 + dy * s
                i, j = int(y), int(x)
                if i < 0 or j < 0 or i >= rows - 1 or j >= cols - 1:
                    break
                u, v = x - j, y - i
                g = (z[i, j] * (1 - u) + z[i, j + 1] * u) * (1 - v) + (z[i + 1, j] * (1 - u) + z[i + 1, j + 1] * u) * v
                d = s * cell
                slope = (g - h) / d - d / (2 * EARTH)
                if slope > high - slack:
                    if d < seen[i, j]:
                        seen[i, j] = d
                    high = max(high, slope)
                # Rays spread, so far cells may be stepped over quickly without missing a ridge.
                s += max(0.7, s * 0.004)
    return seen


def nearest_view(z, left, bottom, cell, xy, height, every=150, up=9, reach=None, rays=2880, slack=0.0015):
    """Metres from the road to each cell of a height grid (rows south to north), where the road can see it."""
    step = np.linalg.norm(np.diff(xy, axis=0), axis=1)
    walk = np.r_[0, np.cumsum(step)]
    pick = np.searchsorted(walk, np.arange(0, walk[-1] + every, every)).clip(0, len(xy) - 1)
    eyes = np.column_stack([(xy[pick, 0] - left) / cell - 0.5, (xy[pick, 1] - bottom) / cell - 0.5, height[pick] + up])
    reach = reach or cell * max(z.shape)
    seen = sweep(z.astype(np.float32), float(cell), eyes.astype(np.float64), float(reach), rays, slack)
    # A ray can pass between two cells. Take the nearest view of the neighbours too.
    from scipy.ndimage import minimum_filter

    return minimum_filter(seen, 3)


def drop(distance):
    """How far the ground falls away below eye level over a distance."""
    return distance**2 / (2 * EARTH)
