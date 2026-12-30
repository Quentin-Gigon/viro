"""Sprigs of half a metre, for trees that stand right beside the road.

One picture of a whole bough goes soft from near by. So every bough is taken apart into sprigs: `pieces` are cut from
the scanned boughs, and `places` say where such pieces sit on each bough. plants.py takes their pictures.
"""

import numpy as np

import boughs

SIZE = 0.55  # metres, the length of a sprig of fir
WOOD = (0, 2, 4)  # numbers of the skins that are bark


def stem(thing):
    """The line of the main twig of a fir branch: x -> (x, y, z)."""
    points, _, _, faces, skin = thing
    wood = points[np.unique(faces[np.isin(skin, WOOD)])]
    far = points[:, 0].max()
    steps = np.linspace(0, far, 13)
    middle = []
    for a, b in zip(steps[:-1], steps[1:]):
        near = wood[(wood[:, 0] >= a) & (wood[:, 0] < b)]
        # The main twig is the thickest: most of the wood lies on it.
        middle.append([(a + b) / 2, *(np.median(near[:, 1:], 0) if len(near) > 3 else (np.nan, np.nan))])
    m = np.array(middle)
    ok = np.isfinite(m[:, 1])
    return far, lambda x: np.array([x, np.interp(x, m[ok, 0], m[ok, 1]), np.interp(x, m[ok, 0], m[ok, 2])])


def part(thing, keep):
    points, uv, normals, faces, skin = thing
    on = keep[faces].all(1)
    used, new = np.unique(faces[on], return_inverse=True)
    return points[used], uv[used], normals[used], new.reshape(-1, 3), skin[on]


def fir(found, parts, spin, rng):
    """parts: {bough: [(branch, turn, scale, foot)]}, the way plants.py joins fir branches to fuller boughs."""
    lines = {k: stem(found[k]) for k in found if k.startswith("fir")}
    tips = []
    for k in (3, 4, 5):
        thing = found[f"fir{k}"]
        far, line = lines[f"fir{k}"]
        root = line(far - SIZE)
        points, *rest = part(thing, (thing[0][:, 0] > far - SIZE) & (np.abs(thing[0][:, 2] - root[2]) < 0.3))
        tips.append((points - root, *rest))
    pieces = {f"needles{k}": tip for k, tip in enumerate(tips)}
    # A sprig of spruce is denser than those of the scanned fir: two of them grow out of one place.
    for k in range(3):
        turn = spin(12 - 9 * k, -4, 64 + 20 * k)
        points, uv, normals, faces, skin = tips[(k + 1) % 3]
        pieces[f"needles{3 + k}"] = boughs.join([tips[k], (points @ turn.T * 0.92, uv, normals @ turn.T, faces, skin)])
    places = {}
    for bough, branches in parts.items():
        rows = []
        for branch, turn, scale, foot in branches:
            far, line = lines[branch]
            long_ = far * scale
            count = max(1, round(long_ / 0.30))
            for k, t in enumerate(np.linspace(0.10, 0.94, count + 1)[:-1]):
                size = SIZE * np.clip(1.2 - 0.62 * t, 0.5, 1.12) * rng.uniform(0.85, 1.15)
                size = min(size, 0.75 * long_)
                own = turn @ spin((1 if k % 2 else -1) * rng.uniform(26, 52), rng.uniform(-16, 8), rng.uniform(-34, 34))
                rows.append([f"needles{int(rng.integers(2, 6))}", foot + turn @ line(t * far) * scale, own, size / SIZE])
            size = min(SIZE, 0.6 * long_)
            rows.append([f"needles{int(rng.integers(0, 3))}", foot + turn @ line(far - size / scale) * scale, turn @ spin(0, 0, rng.uniform(-30, 30)), size / SIZE])
        places[bough] = rows
    return pieces, places


def groups(points, count, rng):
    """k-means: the number of the group of every point."""
    from scipy.spatial import cKDTree

    middle = points[rng.choice(len(points), count, replace=False)]
    for _ in range(12):
        own = cKDTree(middle).query(points)[1]
        middle = np.array([points[own == k].mean(0) if (own == k).any() else middle[k] for k in range(count)])
    return cKDTree(middle).query(points)[1]


def leafy(found, kind, count, rng):
    """Leaves of a bough in groups. The two fullest groups of each bough are the pieces for all of them."""
    pieces, places, made = {}, {}, []
    for name in [k for k in found if k.startswith(kind) and k[len(kind) :].isdigit()]:
        points, uv, normals, faces, skin = found[name]
        leaf = ~np.isin(skin, WOOD)
        middle = points[faces].mean(1)
        own = np.full(len(faces), -1)
        own[leaf] = groups(middle[leaf], count, rng)
        # Twigs go with the leaves around them.
        from scipy.spatial import cKDTree

        gap, near = cKDTree(middle[leaf]).query(middle[~leaf], distance_upper_bound=0.12)
        ok = np.isfinite(gap)
        wood = np.flatnonzero(~leaf)
        own[wood[ok]] = own[np.flatnonzero(leaf)[near[ok]]]
        rows = []
        for k in range(count):
            mine = (own == k) & leaf
            if mine.sum() < 40:
                continue
            c = middle[mine].mean(0)
            n = normals[faces[mine]].mean(1)
            n = (n * np.where(n[:, 1:2] < 0, -1, 1)).mean(0) + [0, 0.15, 0]
            n /= np.linalg.norm(n)
            out = c * (1, 0.8, 1) + [0.05, 0, 0]
            out = out - n * (out @ n)
            out /= max(1e-6, np.linalg.norm(out))
            turn = np.column_stack([out, n, np.cross(out, n)])
            wide = float(np.sqrt(((middle[mine] - c) ** 2).sum(1).mean()))
            rows.append((c, turn, wide, int(mine.sum()), own == k))
        for c, turn, wide, much, on in sorted(rows, key=lambda r: -r[3] / r[2] ** 2)[:2]:
            used, new = np.unique(faces[on], return_inverse=True)
            piece = f"{kind}sprig{len(made)}"
            pieces[piece] = ((points[used] - c) @ turn, uv[used], normals[used] @ turn, new.reshape(-1, 3), skin[on])
            made.append((piece, wide))
        places[name] = rows
    for name, rows in places.items():
        out = []
        for c, turn, wide, _, _ in rows:
            piece, own = made[int(rng.integers(0, len(made)))]
            roll = np.radians(rng.uniform(-25, 25))
            tilt = np.array([[1, 0, 0], [0, np.cos(roll), -np.sin(roll)], [0, np.sin(roll), np.cos(roll)]])
            out.append([piece, c, turn @ tilt, 1.18 * wide / own])
        places[name] = out
    return pieces, places


def cut(found, parts, spin):
    """All sprigs: {name: thing} and {bough: [[piece, place, turn, scale]]}."""
    rng = np.random.default_rng(11)
    pieces, places = fir(found, parts, spin, rng)
    places["tip"] = [["needles3", np.array([0.0, 0, 0]), np.eye(3), 1.0], ["needles4", np.array([0.35, 0, 0]), spin(0, 0, 90), 1.0], ["needles0", np.array([0.7, 0, 0]), spin(0, 0, 40), 0.9]]
    for kind, count in (("leaf", 15), ("feather", 20)):
        some, where = leafy(found, kind, count, rng)
        pieces.update(some)
        places.update(where)
    return pieces, places


if __name__ == "__main__":
    import sys

    found = boughs.library(sys.argv[1])[1]
    print({k: len(v[0]) for k, v in found.items()})
