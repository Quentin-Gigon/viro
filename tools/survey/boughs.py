"""Boughs of real trees, cut out of the scanned models of Poly Haven (CC0). plants.py grows whole trees from them.

A bough grows from (0, 0, 0) along +x, with +y up. It keeps every needle and leaf of the model.
"""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

import daylight

WIDTH = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
PARTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def model(folder):
    """The meshes of a glTF file: [{mesh, material, points, normals, uv, faces}]"""
    folder = Path(folder)
    g = json.loads(next(folder.glob("*.gltf")).read_text())
    data = np.memmap(folder / g["buffers"][0]["uri"], np.uint8, "r")

    def read(i):
        a = g["accessors"][i]
        v = g["bufferViews"][a["bufferView"]]
        kind, n = np.dtype(WIDTH[a["componentType"]]), PARTS[a["type"]]
        at = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        if v.get("byteStride", kind.itemsize * n) != kind.itemsize * n:
            raise ValueError("interleaved buffers are not supported")
        return np.frombuffer(data[at : at + a["count"] * n * kind.itemsize].tobytes(), kind).reshape(-1, n)

    out = []
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = p["attributes"]
            out.append(
                {
                    "mesh": m["name"], "material": g["materials"][p["material"]]["name"], "points": read(a["POSITION"]).astype(float),
                    "normals": read(a["NORMAL"]).astype(float), "uv": read(a["TEXCOORD_0"]).astype(float), "faces": read(p["indices"]).reshape(-1, 3).astype(np.int64),
                }
            )
    return out


def picture(folder, colour, alpha=None):
    from PIL import Image

    textures = Path(folder) / "textures"
    c = daylight.linear(np.asarray(Image.open(next(textures.glob(f"{colour}_diff_*"))).convert("RGB")))
    if alpha is None:
        return c, np.ones(c.shape[:2], np.float32)
    a = np.asarray(Image.open(next(textures.glob(f"{alpha}_alpha.*"))).convert("L").resize(c.shape[1::-1])) / 255
    return c, a.astype(np.float32)


def islands(part):
    """Number of the connected piece that each point belongs to."""
    _, same = np.unique(np.round(part["points"], 4), axis=0, return_inverse=True)
    f = same.ravel()[part["faces"]]
    n = same.max() + 1
    links = coo_matrix((np.ones(2 * len(f)), (np.r_[f[:, 0], f[:, 1]], np.r_[f[:, 1], f[:, 2]])), (n, n))
    return connected_components(links, False)[1][same.ravel()]


def middles(points, island):
    n = np.bincount(island)
    return np.column_stack([np.bincount(island, points[:, k]) for k in range(3)]) / n[:, None]


def take(part, keep, skin):
    """The faces whose points are all kept."""
    faces = part["faces"][keep[part["faces"]].all(1)]
    used, new = np.unique(faces, return_inverse=True)
    return part["points"][used], part["uv"][used], part["normals"][used], new.reshape(-1, 3), np.full(len(faces), skin)


def join(parts):
    at, out = 0, []
    for points, uv, normals, faces, skin in parts:
        out.append((points, uv, normals, faces + at, skin))
        at += len(points)
    return tuple(np.concatenate(v) for v in zip(*out))


def turned(thing, root, forward, up=(0, 1, 0)):
    """Moves a bough to the origin, pointing along +x."""
    points, uv, normals, faces, skin = thing
    x = np.asarray(forward, float) / np.linalg.norm(forward)
    z = np.cross(x, up)
    z /= np.linalg.norm(z)
    turn = np.array([x, np.cross(z, x), z])
    return (points - root) @ turn.T, uv, normals @ turn.T, faces, skin


FIR = "fir_sapling_medium"
LEAF = "tree_small_02"
FEATHER = "jacaranda_tree"


@lru_cache(maxsize=1)
def library(folder):
    """(skins, boughs): skins = [(colour, alpha)], boughs = {name: thing}. Longest fir branch first."""
    folder = Path(folder)
    skins = [
        picture(folder / FIR, f"{FIR}_branches"), picture(folder / FIR, f"{FIR}_twigs", f"{FIR}_twigs"),
        picture(folder / LEAF, f"{LEAF}_branch"), picture(folder / LEAF, f"{LEAF}_leaves", f"{LEAF}_leaves"),
        picture(folder / FEATHER, f"{FEATHER}_branches"), picture(folder / FEATHER, f"{FEATHER}_leaves", f"{FEATHER}_leaves"),
        picture(folder / LEAF, LEAF), picture(folder / FEATHER, f"{FEATHER}_trunk"),
    ]
    boughs = {}

    # Fir: every branch is a piece of its own, the needles belong to the nearest one.
    bark, twigs = [p for p in model(folder / FIR) if p["mesh"].endswith("007")][:2]
    bark["uv"] = bark["uv"] * (1.2, 0.1) + (0, 0.9)
    wood, green = islands(bark), islands(twigs)
    trunk = np.bincount(wood).argmax()
    near = wood[cKDTree(bark["points"]).query(middles(twigs["points"], green))[1]]
    found = []
    for k in range(wood.max() + 1):
        p = bark["points"][wood == k]
        if k == trunk or len(p) < 50:
            continue
        off = np.hypot(*(p[:, [0, 2]] - bark["points"][wood == trunk][:, [0, 2]].mean(0)).T)
        root, tip = p[off < off.min() + 0.03].mean(0), p[off > off.max() - 0.05].mean(0)
        thing = join([take(bark, wood == k, 0), take(twigs, near[green] == k, 1)])
        thing = turned(thing, root, (tip - root) * (1, 0, 1))
        found.append((thing[0][:, 0].max(), len(thing[3]), thing))
    found.sort(key=lambda f: -f[0])
    found = [f for f in found if f[1] > 3000]
    for i, at in enumerate(np.linspace(0, len(found) - 1, 6).round().astype(int)):
        boughs[f"fir{i}"] = found[at][2]

    # Leaves: a bough is a handful of branches that lie together.
    for name, source, count, reach, first in (("leaf", LEAF, 5, 0.42, 2), ("feather", FEATHER, 4, 1.25, 4)):
        parts = model(folder / source)
        bark = next(p for p in parts if "branches" in p["material"])
        leaves = next(p for p in parts if "leaves" in p["material"])
        wood, green = islands(bark), islands(leaves)
        at, leaf_at = middles(bark["points"], wood), middles(leaves["points"], green)
        size = np.bincount(wood)
        small = size < 4000  # leave the limbs out
        crown = leaf_at.mean(0)
        tree = cKDTree(leaf_at)
        # Places with many leaves, near the rim of the crown and well apart from each other.
        score = np.array([len(v) for v in tree.query_ball_point(at, reach)]) * np.linalg.norm((at - crown) / leaf_at.std(0), axis=1) ** 0.7 * small
        picked = []
        for k in np.argsort(-score):
            if all(np.linalg.norm(at[k] - at[j]) > 2.4 * reach for j in picked):
                picked.append(k)
            if len(picked) == count:
                break
        for i, k in enumerate(picked):
            mine = small & (np.linalg.norm(at - at[k], axis=1) < reach)
            branches = mine[wood]
            closest = cKDTree(bark["points"][branches]).query(leaf_at)[0]
            thing = join([take(bark, branches, first), take(leaves, (closest < 0.16 * reach / 0.42)[green], first + 1)])
            out = at[k] - crown
            points = thing[0]
            along = points @ (out / np.linalg.norm(out))
            root = points[along < np.quantile(along, 0.02)].mean(0)
            boughs[f"{name}{i}"] = turned(thing, root, points.mean(0) - root)
    return skins, boughs


if __name__ == "__main__":
    import sys

    from PIL import Image

    import raster

    skins, boughs = library(sys.argv[1])
    skins = raster.Skins(skins)
    tiles = []
    for name, thing in boughs.items():
        p = thing[0]
        low, high = p.min(0), p.max(0)
        print(name, "size", (high - low).round(2), "from", low.round(2), "faces", len(thing[3]))
        for way, up in (((0, -1, 0), (0, 0, -1)), ((0, 0, -1), (0, 1, 0))):
            size = (300, 300)
            s = 290 * 3 / max(high - low)
            depth, rgb, facing, _ = raster.draw(raster.View(way, up, (low + high) / 2, s, (900, 900)), [thing], skins)
            on = (depth > -1e8)[..., None]
            im = np.where(on, rgb * 2.5, 0.75).reshape(300, 3, 300, 3, 3).mean((1, 3))
            tiles.append((daylight.display(im) * 255).astype(np.uint8))
    rows = [np.concatenate(tiles[i : i + 6] + [np.zeros_like(tiles[0])] * (6 - len(tiles[i : i + 6])), 1) for i in range(0, len(tiles), 6)]
    Image.fromarray(np.concatenate(rows)).save(sys.argv[2], quality=88)
