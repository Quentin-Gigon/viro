"""Draws textured triangles into pictures without a graphics card, and works out sun and shade on them.

Used by plants.py to photograph trees from many sides.
"""

import numba
import numpy as np


@numba.njit(cache=True)
def _draw(xyz, uv, normal, faces, skin, texture, alpha, ranges, depth, rgb, facing, where):
    """texture: all pictures below each other. ranges: [first row, rows, columns] per picture. skin: picture per face."""
    height, width = depth.shape
    for f in range(len(faces)):
        a, b, c = faces[f]
        x0, y0, x1, y1, x2, y2 = xyz[a, 0], xyz[a, 1], xyz[b, 0], xyz[b, 1], xyz[c, 0], xyz[c, 1]
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-9:
            continue
        left, right = max(0, int(np.floor(min(x0, x1, x2) - 0.5))), min(width - 1, int(np.ceil(max(x0, x1, x2))))
        top, bottom = max(0, int(np.floor(min(y0, y1, y2) - 0.5))), min(height - 1, int(np.ceil(max(y0, y1, y2))))
        first, rows, cols = ranges[skin[f]]
        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                px, py = x + 0.5 - x0, y + 0.5 - y0
                w1 = (px * (y2 - y0) - (x2 - x0) * py) / area
                w2 = ((x1 - x0) * py - px * (y1 - y0)) / area
                w0 = 1 - w1 - w2
                if w0 < 0 or w1 < 0 or w2 < 0:
                    continue
                z = w0 * xyz[a, 2] + w1 * xyz[b, 2] + w2 * xyz[c, 2]
                if z <= depth[y, x]:
                    continue
                u = w0 * uv[a, 0] + w1 * uv[b, 0] + w2 * uv[c, 0]
                v = w0 * uv[a, 1] + w1 * uv[b, 1] + w2 * uv[c, 1]
                i = first + min(rows - 1, int((v - np.floor(v)) * rows))
                j = min(cols - 1, int((u - np.floor(u)) * cols))
                if not alpha[i, j]:
                    continue
                depth[y, x] = z
                if rgb.shape[0] == 1:
                    continue
                where[y, x] = skin[f]
                for k in range(3):
                    rgb[y, x, k] = texture[i, j, k] / 65535
                    facing[y, x, k] = w0 * normal[a, k] + w1 * normal[b, k] + w2 * normal[c, k]


class Skins:
    """Pictures for the triangles, all as wide as the widest."""

    def __init__(self, pictures):
        wide = max(c.shape[1] for c, _ in pictures)
        self.ranges, rows, colours, alphas = [], 0, [], []
        for colour, alpha in pictures:
            self.ranges.append([rows, *alpha.shape])
            rows += len(alpha)
            pad = ((0, 0), (0, wide - alpha.shape[1]))
            colours.append(np.pad(colour, (*pad, (0, 0))))
            alphas.append(np.pad(alpha, pad))
        self.ranges = np.array(self.ranges)
        self.colour = np.rint(np.clip(np.concatenate(colours), 0, 1) * 65535).astype(np.uint16)
        self.alpha = np.concatenate(alphas) >= 0.5


class View:
    """Looks along `way` (from the eye into the picture) with `up` upwards, parallel, at so many pixels per metre."""

    def __init__(self, way, up, centre, scale, size):
        way = np.asarray(way, float) / np.linalg.norm(way)
        right = np.cross(way, up)
        right /= np.linalg.norm(right)
        self.turn = np.array([right, -np.cross(right, way), -way])  # right, down, towards the eye
        self.centre, self.size = np.asarray(centre, float), size
        self.scale = np.broadcast_to(np.asarray(scale, float), 2)

    def place(self, points):
        q = (points - self.centre) @ self.turn.T
        q[:, :2] = q[:, :2] * self.scale + np.array(self.size) / 2
        return q

    def back(self, q):
        """Where a place in the picture (x, y, depth) lies in the world."""
        q = np.array(q, float)
        q[..., :2] = (q[..., :2] - np.array(self.size) / 2) / self.scale
        return q @ self.turn + self.centre


def draw(view, things, skins, plain=False):
    """things: iterable of (points, uv, normals, faces, skin per face) in the world. Returns depth, colour, normal, skin."""
    width, height = view.size
    depth = np.full((height, width), -1e9, np.float32)
    shape = (1, 1) if plain else (height, width)
    rgb, facing = np.zeros((*shape, 3), np.float32), np.zeros((*shape, 3), np.float32)
    where = np.full(shape, -1, np.int16)
    for points, uv, normal, faces, skin in things:
        q = view.place(points)
        _draw(q, uv, normal, faces, skin, skins.colour, skins.alpha, skins.ranges, depth, rgb, facing, where)
    return depth, rgb, facing, where


@numba.njit(parallel=True, cache=True)
def lit(places, depth, turn, centre, scale, width, height, bias):
    """Share of light that reaches the places from the side of a depth picture. 1 is clear."""
    out = np.empty(len(places), np.float32)
    for n in numba.prange(len(places)):
        q0, q1, q2 = 0.0, 0.0, 0.0
        for k in range(3):
            d = places[n, k] - centre[k]
            q0 += turn[0, k] * d
            q1 += turn[1, k] * d
            q2 += turn[2, k] * d
        x, y = q0 * scale[0] + width / 2, q1 * scale[1] + height / 2
        total, count = 0.0, 0
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                i, j = int(np.floor(y)) + dy, int(np.floor(x)) + dx
                count += 1
                if i < 0 or j < 0 or i >= height or j >= width or depth[i, j] < q2 + bias:
                    total += 1
        out[n] = total / count
    return out
