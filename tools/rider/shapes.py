"""Surfaces for the rider and the bike: solids from distance functions, and finer, cut and thinned meshes.

A Sheet is a list of triangles whose points carry any number of columns. `place` is always one of them.
"""

import numpy as np

# Distance functions -----------------------------------------------------------------------------------------------


def smooth(a, b, k):
    """Union of two shapes with a fillet of about k metres between them."""
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def join(parts, k=0.0):
    out = parts[0]
    for p in parts[1:]:
        out = smooth(out, p, k) if k else np.minimum(out, p)
    return out


def carve(a, b, k):
    """a without b, with soft rims."""
    return -smooth(-a, b, k) if k else np.maximum(a, -b)


def cone(p, a, b, ra, rb, wide=(1, 1, 1)):
    """A rounded cone from a to b. wide: stretch along the axes about the line."""
    a, b = np.asarray(a, np.float32), np.asarray(b, np.float32)
    d = b - a
    q = p - a
    t = np.clip((q @ d) / max(1e-9, d @ d), 0, 1)
    off = (q - t[..., None] * d) / np.asarray(wide, np.float32)
    return np.sqrt((off * off).sum(-1)) - (ra + (rb - ra) * t)


def bow(points, radii, step=0.012):
    """A soft curve through some points, as many short steps."""
    points = np.asarray(points, float)
    radii = np.broadcast_to(np.asarray(radii, float), len(points))
    before, after = 2 * points[0] - points[1], 2 * points[-1] - points[-2]
    p = np.vstack([before, points, after])
    out, thick = [], []
    for i in range(len(points) - 1):
        a, b, c, d = p[i : i + 4]
        n = max(1, int(np.ceil(np.linalg.norm(c - b) / step)))
        t = np.arange(n)[:, None] / n
        out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (3 * b - a - 3 * c + d) * t**3))
        thick.append(radii[i] + (radii[i + 1] - radii[i]) * t[:, 0])
    return np.vstack([*out, points[-1:]]), np.append(np.concatenate(thick), radii[-1])


def chain(p, points, radii, k=0.0, wide=(1, 1, 1), step=0.012):
    """A round rod along a soft curve through the points."""
    line, radii = bow(points, radii, step)
    return join([cone(p, a, b, ra, rb, wide) for a, b, ra, rb in zip(line[:-1], line[1:], radii[:-1], radii[1:])], k)


def ellipsoid(p, centre, size):
    q = (p - np.asarray(centre, np.float32)) / np.asarray(size, np.float32)
    r = np.sqrt((q * q).sum(-1))
    g = np.sqrt(((q / np.asarray(size, np.float32)) ** 2).sum(-1))
    return r * (r - 1) / np.maximum(g, 1e-6)


def box(p, centre, size, round_=0.0, turn=None):
    q = p - np.asarray(centre, np.float32)
    if turn is not None:
        q = q @ np.asarray(turn, np.float32)
    d = np.abs(q) - (np.asarray(size, np.float32) - round_)
    return np.sqrt((np.maximum(d, 0) ** 2).sum(-1)) + np.minimum(d.max(-1), 0) - round_


def disc(p, centre, radius, half, round_=0.002):
    """A flat cylinder whose axis runs from left to right."""
    q = p - np.asarray(centre, np.float32)
    r = np.sqrt(q[..., 1] ** 2 + q[..., 2] ** 2) - (radius - round_)
    h = np.abs(q[..., 0]) - (half - round_)
    return np.sqrt(np.maximum(r, 0) ** 2 + np.maximum(h, 0) ** 2) + np.minimum(np.maximum(r, h), 0) - round_


# Meshes -----------------------------------------------------------------------------------------------------------

EASE = 2.5  # all the errors below times this: the camera never comes closer than about three metres


class Sheet:
    def __init__(self, faces, **columns):
        self.faces = np.asarray(faces, np.int64).reshape(-1, 3)
        self.columns = {k: np.asarray(c, float) for k, c in columns.items()}

    def __getattr__(self, name):
        try:
            return self.__dict__["columns"][name]
        except KeyError:
            raise AttributeError(name) from None

    def put(self, **columns):
        return Sheet(self.faces, **{**self.columns, **columns})

    def of(self, faces):
        """Some of the triangles, with only the points they need."""
        keep, new = np.unique(np.asarray(faces, np.int64), return_inverse=True)
        return Sheet(new.reshape(-1, 3), **{k: c[keep] for k, c in self.columns.items()})

    def where(self, on):
        """The triangles whose three corners are all on."""
        return self.of(self.faces[np.asarray(on)[self.faces].all(1)])

    def moved(self, turn=None, at=(0, 0, 0)):
        turn = np.eye(3) if turn is None else np.asarray(turn)
        c = {**self.columns, "place": self.place @ turn.T + np.asarray(at, float)}
        if "normal" in c:
            c["normal"] = c["normal"] @ turn.T
        return Sheet(self.faces, **c)

    def with_normals(self):
        return self.put(normal=normals(self.place, self.faces))

    def cut(self, value, level=0.0):
        """Cuts the triangles along value = level. Returns the sheet below and the sheet above."""
        v = np.asarray(value, float) - level
        v = np.where(np.abs(v) < 1e-9, 1e-9, v)
        side, faces, points = v > 0, self.faces, len(v)
        n = side[faces].sum(1)
        below, above = [faces[n == 0]], [faces[n == 3]]
        rows = [np.column_stack([np.arange(points), np.arange(points), np.zeros(points)])]
        mixed = faces[(n == 1) | (n == 2)]
        if len(mixed):
            # Turn each triangle so that its first corner is the one that is alone.
            alone = np.where(side[mixed].sum(1) == 1, np.argmax(side[mixed], 1), np.argmin(side[mixed], 1))
            t = np.stack([mixed[np.arange(len(mixed)), (alone + k) % 3] for k in range(3)], 1)
            edges = np.sort(np.concatenate([t[:, [0, 1]], t[:, [0, 2]]]), 1)
            some, which = np.unique(edges, axis=0, return_inverse=True)
            which = which.ravel()
            rows.append(np.column_stack([some, v[some[:, 0]] / (v[some[:, 0]] - v[some[:, 1]])]))
            ab, ac = points + which[: len(t)], points + which[len(t) :]
            tip = np.stack([t[:, 0], ab, ac], 1)
            rest = np.concatenate([np.stack([ab, t[:, 1], t[:, 2]], 1), np.stack([ab, t[:, 2], ac], 1)])
            up = side[t[:, 0]]
            above += [tip[up], rest[np.tile(~up, 2)]]
            below += [tip[~up], rest[np.tile(up, 2)]]
        rows = np.vstack(rows)
        i, j, s = rows[:, 0].astype(int), rows[:, 1].astype(int), rows[:, 2]
        mixed = {k: c[i] + (c[j] - c[i]) * (s[:, None] if c.ndim > 1 else s) for k, c in self.columns.items()}
        whole = Sheet(self.faces, **mixed)
        return whole.of(np.concatenate(below)), whole.of(np.concatenate(above))

    def finer(self, rounds=1):
        """Every triangle in four, rounded off (Loop's rule). Rims stay where they are."""
        from scipy.sparse import coo_matrix

        out = self
        for _ in range(rounds):
            f, n = out.faces, len(out.place)
            e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
            across = np.concatenate([f[:, 2], f[:, 0], f[:, 1]])
            some, which, count = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
            which = which.ravel()
            rim = count == 1
            m = len(some)
            row, col, val = [np.repeat(np.arange(m), 2)], [some.ravel()], [np.repeat(np.where(rim, 0.5, 0.375), 2)]
            inner = ~rim[which]
            row.append(which[inner])
            col.append(across[inner])
            val.append(np.full(inner.sum(), 0.125) * 2 / count[which][inner])
            new = coo_matrix((np.concatenate(val), (np.concatenate(row), np.concatenate(col))), (m, n)).tocsr()
            a = coo_matrix((np.ones(2 * m), (np.concatenate([some[:, 0], some[:, 1]]), np.concatenate([some[:, 1], some[:, 0]]))), (n, n)).tocsr()
            k = np.asarray(a.sum(1)).ravel()
            beta = np.where(k == 3, 3 / 16, 3 / (8 * np.maximum(k, 1)))
            still = np.zeros(n, bool)
            still[some[rim].ravel()] = True
            beta[still] = 0
            columns = {}
            for name, c in out.columns.items():
                q = c.reshape(n, -1)
                old = q * (1 - k * beta)[:, None] + (a @ q) * beta[:, None]
                columns[name] = np.vstack([old, new @ q]).reshape(-1, *c.shape[1:])
            x, y, z = (n + which[len(f) * i : len(f) * (i + 1)] for i in range(3))
            faces = np.concatenate([np.stack([f[:, 0], x, z], 1), np.stack([x, f[:, 1], y], 1), np.stack([z, y, f[:, 2]], 1), np.stack([x, y, z], 1)])
            out = Sheet(faces, **columns)
        return out

    def relaxed(self, rounds, share=1.0, hold=None):
        """Smoothed without shrinking much. share: how strongly, one number for every point if you like."""
        from scipy.sparse import coo_matrix

        n, f = len(self.place), self.faces
        e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        a = coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (n, n)).tocsr()
        a = ((a + a.T) > 0).astype(float)
        count = np.maximum(np.asarray(a.sum(1)).ravel(), 1)[:, None]
        share = np.broadcast_to(share, n)[:, None].copy()
        if hold is not None:
            share[hold] = 0
        p = self.place
        for _ in range(rounds):
            for step in (0.5, -0.53):
                p = p + step * share * ((a @ p) / count - p)
        return self.put(place=p)

    def rims(self):
        """Edges that belong to one triangle only, in its direction."""
        f = self.faces
        e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        _, first, count = np.unique(np.sort(e, 1), axis=0, return_index=True, return_counts=True)
        return e[first[count == 1]]

    def hemmed(self, deep, back=0.0, only=None):
        """A fold at the open rims: cloth turned `deep` metres inwards. only: for which points."""
        rim = self.rims()
        if only is not None:
            rim = rim[np.asarray(only)[rim].all(1)]
        if not len(rim):
            return self
        n = self.normal if "normal" in self.columns else normals(self.place, self.faces)
        points = np.unique(rim)
        new = {p: len(self.place) + i for i, p in enumerate(points)}
        columns = {k: np.concatenate([c, c[points]]) for k, c in self.columns.items()}
        # Which way the cloth goes on from here.
        inward = np.zeros((len(self.place), 3))
        for a, b in rim:
            along = self.place[b] - self.place[a]
            into = np.cross(n[a] + n[b], along)
            into /= max(1e-9, np.linalg.norm(into))
            inward[a] += into
            inward[b] += into
        inward /= np.maximum(1e-9, np.linalg.norm(inward, axis=1, keepdims=True))
        columns["place"][len(self.place) :] = self.place[points] - n[points] * deep + inward[points] * back
        faces = [self.faces]
        a, b = rim[:, 0], rim[:, 1]
        c, d = np.array([new[i] for i in a]), np.array([new[i] for i in b])
        faces += [np.stack([a, c, b], 1), np.stack([b, c, d], 1)]
        return Sheet(np.concatenate(faces), **columns)

    def thinned(self, triangles=None, error=0.0004, normals_=0.004, lock=None, rims=False):
        """Fewer triangles between the same points. error: how far the surface may move, in metres.
        rims: whether open rims may lose points too."""
        import ctypes as c

        import meshoptimizer as mo
        from meshoptimizer._loader import lib

        if "normal" not in self.columns:
            return self.with_normals().thinned(triangles, error, normals_, lock, rims)
        p = np.ascontiguousarray(self.place, np.float32)
        n = np.ascontiguousarray(self.normal, np.float32)
        index = np.ascontiguousarray(self.faces.ravel(), np.uint32)
        out = np.zeros_like(index)
        numbers = c.POINTER(c.c_float)
        lib.meshopt_simplifyWithAttributes.restype = c.c_size_t  # the package leaves this one out
        lib.meshopt_simplifyWithAttributes.argtypes = [
            c.POINTER(c.c_uint), c.POINTER(c.c_uint), c.c_size_t, numbers, c.c_size_t, c.c_size_t, numbers, c.c_size_t,
            numbers, c.c_size_t, c.POINTER(c.c_ubyte), c.c_size_t, c.c_float, c.c_uint, numbers,
        ]
        locks = None if lock is None else np.ascontiguousarray(lock, np.uint8)
        count = mo.simplify_with_attributes(
            out, index, p, n, np.full(3, normals_ / max(1e-6, np.ptp(p, axis=0).max()) * 1.0, np.float32), vertex_lock=locks,
            target_index_count=3 * (triangles or 1), target_error=error * EASE, options=mo.SIMPLIFY_ERROR_ABSOLUTE | (0 if rims else mo.SIMPLIFY_LOCK_BORDER),
        )
        return self.of(out[:count].reshape(-1, 3))


def together(sheets):
    """Several sheets with the same columns as one."""
    faces, at = [], 0
    for s in sheets:
        faces.append(s.faces + at)
        at += len(s.place)
    return Sheet(np.concatenate(faces), **{k: np.concatenate([s.columns[k] for s in sheets]) for k in sheets[0].columns})


def unit(a):
    return a / np.maximum(1e-12, np.linalg.norm(a, axis=-1, keepdims=True))


def normals(points, faces):
    c = np.cross(points[faces[:, 1]] - points[faces[:, 0]], points[faces[:, 2]] - points[faces[:, 0]])
    n = np.zeros_like(points)
    for k in range(3):
        np.add.at(n, faces[:, k], c)
    return n / np.maximum(1e-12, np.linalg.norm(n, axis=1, keepdims=True))


def creased(points, faces, angle=38):
    """A sheet whose points are doubled where the surface has an edge sharper than this."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    faces = np.asarray(faces, np.int64)
    c = np.cross(points[faces[:, 1]] - points[faces[:, 0]], points[faces[:, 2]] - points[faces[:, 0]])
    size = np.linalg.norm(c, axis=1)
    faces, c = faces[size > 1e-14], c[size > 1e-14]
    unit = c / np.linalg.norm(c, axis=1, keepdims=True)
    m = len(faces)
    e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    owner = np.tile(np.arange(m), 3)
    slot = np.repeat(np.arange(3), m)
    order = np.lexsort((e.max(1), e.min(1)))
    a, b = order[:-1], order[1:]
    same = (np.sort(e[a], 1) == np.sort(e[b], 1)).all(1) & ((unit[owner[a]] * unit[owner[b]]).sum(1) > np.cos(np.radians(angle)))
    a, b = a[same], b[same]
    # Corners of neighbouring triangles that share a point and are not across an edge belong together.
    left, right = [], []
    corner = lambda face, point: face * 3 + np.argmax(faces[face] == point[:, None], 1)  # noqa: E731
    for k in (0, 1):
        left.append(corner(owner[a], e[a][:, k]))
        right.append(corner(owner[b], e[a][:, k]))
    left, right = np.concatenate(left), np.concatenate(right)
    count, label = connected_components(coo_matrix((np.ones(len(left)), (left, right)), (3 * m, 3 * m)), False)
    del slot
    n = np.zeros((count, 3))
    np.add.at(n, label, np.repeat(c, 3, 0))
    place = np.zeros((count, 3))
    place[label] = points[faces.ravel()]
    return Sheet(label.reshape(-1, 3), place=place, normal=n / np.maximum(1e-12, np.linalg.norm(n, axis=1, keepdims=True)))


def solid(f, low, high, cell, error=0.0004, triangles=None):
    """The surface where f(points) is zero, as a sheet with normals. error None: all the small triangles, for cutting."""
    from skimage.measure import marching_cubes

    low, high = np.asarray(low, float), np.asarray(high, float)
    n = np.ceil((high - low) / cell).astype(int) + 1
    axes = [low[k] + np.arange(n[k]) * cell for k in range(3)]
    value = np.empty(n, np.float32)
    for i in range(0, n[0], 24):  # some slices at a time
        x, y, z = np.meshgrid(axes[0][i : i + 24], axes[1], axes[2], indexing="ij")
        value[i : i + 24] = f(np.stack([x, y, z], -1).astype(np.float32))
    points, tri, _, _ = marching_cubes(value, 0.0, spacing=(cell,) * 3)
    points = (points + low).astype(float)
    # Marching cubes only meets the surface roughly: one step along the slope puts every point right on it.
    for _ in range(2):
        g, v = slope(f, points, cell * 0.25)
        points -= g * np.clip(v, -cell, cell)[:, None]
    g, _ = slope(f, points, cell * 0.25)
    g /= np.maximum(1e-9, np.linalg.norm(g, axis=1, keepdims=True))
    dense = Sheet(tri, place=points, normal=g)
    return dense if error is None else dense.thinned(triangles, error)


def slope(f, p, h):
    """Gradient of a distance function over its square, and its value."""
    v = f(p.astype(np.float32))
    g = np.stack([(f((p + d).astype(np.float32)) - f((p - d).astype(np.float32))) / (2 * h) for d in np.eye(3) * h], -1)
    return g / np.maximum(0.25, (g * g).sum(-1, keepdims=True)), v


def onto(f, points, gap):
    """Points moved to `gap` metres outside a solid. Returns them and the way out there."""
    p = np.array(points, float)
    for _ in range(4):
        g, v = slope(f, p, 0.0008)
        p -= g * (v - gap)[:, None]
    g, _ = slope(f, p, 0.0008)
    return p, g / np.maximum(1e-9, np.linalg.norm(g, axis=1, keepdims=True))


def turned(profile, sides, angle=38):
    """A closed profile [(x, radius)] turned about the x axis."""
    profile = np.asarray(profile, float)
    a = np.arange(sides) * 2 * np.pi / sides
    p = np.stack([np.repeat(profile[:, 0][:, None], sides, 1), profile[:, 1][:, None] * np.cos(a), profile[:, 1][:, None] * np.sin(a)], -1).reshape(-1, 3)
    n = len(profile)
    i, j = np.meshgrid(np.arange(n), np.arange(sides), indexing="ij")
    at = lambda r, s: (r % n) * sides + s % sides  # noqa: E731
    a, b, c, d = at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)
    f = np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)])
    return creased(p, outwards(p, f), angle)


def outwards(points, faces):
    """Triangles turned so that a closed shape has its outside outside."""
    a, b, c = (points[faces[:, k]] for k in range(3))
    return faces if (np.cross(a, b) * c).sum() > 0 else faces[:, ::-1]


# Letters ----------------------------------------------------------------------------------------------------------

# Strokes on a field one high. V, I, R and O are all the name needs.
STROKES = {
    "V": (0.92, [[(0.09, 1), (0.46, 0.06)], [(0.46, 0.06), (0.83, 1)]]),
    "I": (0.30, [[(0.15, 0), (0.15, 1)]]),
    "R": (0.80, [[(0.09, 0), (0.09, 1)], [(0.09, 0.91), (0.44, 0.91)], [(0.44, 0.91), (0.60, 0.83)], [(0.60, 0.83), (0.60, 0.61)], [(0.60, 0.61), (0.44, 0.50)], [(0.44, 0.50), (0.09, 0.50)], [(0.40, 0.50), (0.66, 0)]]),
    "O": (0.92, [[(0.28, 0.91), (0.64, 0.91)], [(0.64, 0.91), (0.83, 0.70)], [(0.83, 0.70), (0.83, 0.30)], [(0.83, 0.30), (0.64, 0.09)], [(0.64, 0.09), (0.28, 0.09)], [(0.28, 0.09), (0.09, 0.30)], [(0.09, 0.30), (0.09, 0.70)], [(0.09, 0.70), (0.28, 0.91)]]),
}


GAP = 0.09


def wide(word):
    return sum(STROKES[c][0] + GAP for c in word) - GAP


def letters(word, u, v, bold=0.092, lean=0.18):
    """Distance to a word: below 0 inside the letters. u runs from 0 to wide(word), v from 0 to 1 (the top)."""
    u = u - lean * (v - 0.5)
    out, at = np.full(np.shape(u), 9.0), 0.0
    for c in word:
        across, strokes = STROKES[c]
        for (ax, ay), (bx, by) in strokes:
            ax, bx = ax + at, bx + at
            dx, dy = bx - ax, by - ay
            t = np.clip(((u - ax) * dx + (v - ay) * dy) / (dx * dx + dy * dy), 0, 1)
            out = np.minimum(out, np.hypot(u - ax - t * dx, v - ay - t * dy) - bold)
        at += across + GAP
    return np.maximum(out, np.maximum(-v, v - 1))  # straight ends at the top and at the bottom


def stamp(word, height, step=10, thin=True, **how):
    """A word as a flat sheet: x to the right, y up, from (0, 0), `height` metres tall. step: cells per height.
    thin: for a flat place. What goes round a tube needs all its points."""
    w = wide(word)
    x, y = np.linspace(-0.12, w + 0.12, int((w + 0.24) * step) + 1), np.linspace(-0.02, 1.02, step + 1)
    u, v = (a.ravel() for a in np.meshgrid(x, y))
    n, i, j = len(x), *(a.ravel() for a in np.meshgrid(np.arange(len(x) - 1), np.arange(step)))
    a = j * n + i
    flat = Sheet(np.concatenate([np.stack([a, a + 1, a + n + 1], 1), np.stack([a, a + n + 1, a + n], 1)]), place=np.stack([u, v, 0 * u], 1) * height)
    flat = flat.cut(letters(word, u, v, **how))[0]
    flat = flat.put(normal=np.tile((0.0, 0, 1), (len(flat.place), 1)))
    return flat.thinned(error=height * 0.012 / EASE, rims=True) if thin else flat
