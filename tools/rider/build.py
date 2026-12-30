"""Builds the rider and the bike that studio/figure.mjs shows. See tools/rider/README.md.

    python tools/rider/build.py --makehuman DIR

DIR holds the CC0 data of MakeHuman: base.obj, default.mhskel, default_weights.mhw and the ten .target files that
figure.py names. The clothes, the helmet and the bike are made here.
"""

import argparse
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "survey")]

import bike  # noqa: E402
import figure  # noqa: E402
import gear  # noqa: E402
import kit  # noqa: E402
import pack  # noqa: E402
import raster  # noqa: E402
import shapes as s  # noqa: E402

DEST = HERE.parents[1] / "studio/rider.bin"
SADDLE = 0.968  # height of its top

# Colour (linear light), roughness, metal, and how much of it is the colour of the rider's kit.
PAINT = {
    "frame": ((0.010, 0.011, 0.014), 0.26, 0, 0), "accent": ((1, 1, 1), 0.26, 0, 1), "decal": ((0.74, 0.73, 0.69), 0.4, 0, 0),
    "tape": ((0.018, 0.018, 0.019), 0.85, 0, 0), "rubber": ((0.017, 0.017, 0.018), 0.72, 0, 0), "dark": ((0.020, 0.020, 0.022), 0.46, 0, 0),
    "tyre": ((0.018, 0.018, 0.018), 0.92, 0, 0), "rim": ((0.012, 0.012, 0.013), 0.36, 0, 0), "metal": ((0.50, 0.51, 0.52), 0.34, 1, 0),
    "chain": ((0.22, 0.22, 0.23), 0.42, 1, 0), "screen": ((0.012, 0.022, 0.022), 0.10, 0, 0), "bottle": ((0.70, 0.72, 0.74), 0.42, 0, 0),
    "saddle": ((0.013, 0.013, 0.014), 0.5, 0, 0), "lamp": ((0.42, 0.012, 0.010), 0.25, 0, 0),
    "skin": ((0.50, 0.275, 0.180), 0.52, 0, 0), "lips": ((0.36, 0.135, 0.105), 0.42, 0, 0), "hair": ((0.026, 0.016, 0.011), 0.55, 0, 0),
    "jersey": ((1, 1, 1), 0.78, 0, 1), "band": ((0.80, 0.80, 0.78), 0.74, 0, 0), "accentcloth": ((1, 1, 1), 0.78, 0, 1),
    "shorts": ((0.013, 0.013, 0.015), 0.62, 0, 0), "grip": ((0.022, 0.022, 0.024), 0.76, 0, 0), "sock": ((0.76, 0.75, 0.71), 0.88, 0, 0),
    "shoe": ((0.78, 0.78, 0.76), 0.34, 0, 0), "sole": ((0.018, 0.018, 0.019), 0.34, 0, 0), "glove": ((0.016, 0.016, 0.018), 0.66, 0, 0),
    "helmet": ((1, 1, 1), 0.20, 0, 1), "liner": ((0.008, 0.008, 0.009), 0.8, 0, 0), "strap": ((0.012, 0.012, 0.013), 0.8, 0, 0),
    "lens": ((0.10, 0.15, 0.27), 0.07, 0.75, 0),
}
NAMES = list(PAINT)


def one(sheet, paint, hold=None):
    """A part with the columns that every part has."""
    n = len(sheet.place)
    if hold is not None:
        weights = np.zeros((n, len(kit.BONES)))
        weights[:, kit.BONES.index(hold)] = 1
    else:
        weights = sheet.columns.get("hold", np.eye(len(kit.BONES))[np.zeros(n, int)])
    return s.Sheet(sheet.faces, place=sheet.place, normal=sheet.normal, hold=weights, paint=np.full(n, NAMES.index(paint)))


def hemmed(parts):
    """Cloth gets a fold where it ends, but not where one colour only meets the next."""
    from scipy.spatial import cKDTree

    rims = [np.unique(q.rims()) for _, q in parts]
    places = np.concatenate([q.place[r] for (_, q), r in zip(parts, rims)])
    owner = np.concatenate([np.full(len(r), i) for i, r in enumerate(rims)])
    tree = cKDTree(places)
    for i, (paint, q) in enumerate(parts):
        end = np.zeros(len(q.place), bool)
        for point, others in zip(rims[i], tree.query_ball_point(q.place[rims[i]], 1e-6)):
            end[point] = all(owner[o] == i for o in others)
        yield paint, q.hemmed(0.0045, only=end)


def person(body):
    """Everything that moves with the rider."""
    w = kit.Wardrobe(body)
    out = []
    for garment in (w.jersey(), w.shorts(), w.socks()):
        out += [one(q.thinned(error=0.0004), paint) for paint, q in hemmed(list(garment))]
    arms, legs = w.bare()
    gloves = list(w.hands(arms))
    for paint, q in [("skin", legs), *w.head(), *gloves]:
        out.append(one(q.thinned(error=0.0003), paint))
    for paint, q, bone in [*gear.helmet(body), *gear.glasses(body), *gear.shoe(body, -1), *gear.shoe(body, 1)]:
        out.append(one(q, paint, bone))
    for h, side in ((-1, "L"), (1, "R")):
        for paint, q in bike.pedal(h):
            out.append(one(q.moved(None, gear.spindle(body, h)), paint, f"foot.{side}"))
    return s.together(out)


def frame():
    parts = [*bike.frame(), *bike.fork(), *bike.cockpit(), *bike.seat(SADDLE), *bike.bottles(), *bike.gears()]
    parts += [(paint, q.moved(None, bike.REAR)) for paint, q in bike.sprockets()]
    return s.together([one(q, paint) for paint, q in parts])


def ways(count):
    """Directions spread evenly over a ball."""
    k = np.arange(count) + 0.5
    y, a = 1 - 2 * k / count, k * np.pi * (1 + 5**0.5)
    r = np.sqrt(1 - y * y)
    return np.column_stack([r * np.cos(a), y, r * np.sin(a)])


def harmonics(d):
    x, y, z = d.T
    return np.column_stack([
        np.full(len(d), 0.282095), 0.488603 * y, 0.488603 * z, 0.488603 * x, 1.092548 * x * y, 1.092548 * y * z,
        0.315392 * (3 * z * z - 1), 1.092548 * x * z, 0.546274 * (x * x - y * y),
    ])


VEIL = 28  # steps per unit in which the harmonics are stored


def shade(sheet, around, count=160):
    """How much open sky every point has, and which directions of light reach it. around: what may stand in the way."""
    plain = raster.Skins([(np.ones((2, 2, 3), np.float32), np.ones((2, 2), np.float32))])
    things = [(q.place, np.zeros((len(q.place), 2)), q.normal, q.faces, np.zeros(len(q.faces), int)) for q in around]
    every = np.concatenate([q.place for q in around])
    low, high = every.min(0), every.max(0)
    centre, wide = (low + high) / 2, np.linalg.norm(high - low) + 0.02
    scale = 420.0
    size = (int(wide * scale), int(wide * scale))
    places = sheet.place + sheet.normal * 0.004
    d = ways(count)
    seen = np.zeros((len(places), count), np.float32)
    for k, way in enumerate(d):
        up = (0, 1, 0) if abs(way[1]) < 0.9 else (0, 0, 1)
        v = raster.View(-way, up, centre, scale, size)
        depth, *_ = raster.draw(v, things, plain, plain=True)
        seen[:, k] = raster.lit(places, depth, v.turn, v.centre, v.scale, *size, 0.004)
    toward = sheet.normal @ d.T
    front = np.maximum(0, toward)
    open_ = (seen * front).sum(1) / np.maximum(front.sum(1), 1e-6)
    # Below a point's own surface nothing is known. What is above it is mirrored there, so that the edge does not blur.
    mirrored = d[None] - 2 * toward[..., None] * sheet.normal[:, None]
    full = seen.copy()
    for a in range(0, len(places), 2000):
        b = slice(a, a + 2000)
        near = np.argmax(mirrored[b] @ d.T, 2)
        behind = toward[b] < 0
        full[b] = np.where(behind, np.take_along_axis(seen[b], near, 1), seen[b])
    veil = full @ harmonics(d) * (4 * np.pi / count)
    hidden = (seen * (toward > -0.1)).max(1) < 0.05
    return open_, veil, hidden


def ordered(sheet):
    """Triangles and points in the order the graphics card likes best."""
    import meshoptimizer as mo

    index = np.ascontiguousarray(sheet.faces.ravel(), np.uint32)
    out = np.zeros_like(index)
    mo.optimize_vertex_cache(out, index, len(index), len(sheet.place))
    first = np.full(len(sheet.place), -1)
    used, at = np.unique(out, return_index=True)
    order = used[np.argsort(at)]
    first[order] = np.arange(len(order))
    return s.Sheet(first[out].reshape(-1, 3), **{k: c[order] for k, c in sheet.columns.items()})


def block(sheet, moves):
    """One mesh as bytes. moves: whether it hangs on bones."""
    q = ordered(sheet)
    p = np.rint(q.place * 1e4).astype(int)
    n = np.rint(q.normal * 127).astype(int)
    columns = [pack.deltas(p[:, k]) for k in range(3)] + [pack.deltas(n[:, k], 1) for k in range(3)]
    columns += [pack.deltas(np.rint(q.paint).astype(int), 1), pack.deltas(np.rint(q.open * 255).astype(int), 1)]
    if "veil" in q.columns:
        columns += [pack.deltas(np.clip(np.rint(q.veil[:, k] * VEIL), -127, 127).astype(int), 1) for k in range(9)]
    if moves:
        top = np.argsort(-q.hold, 1)[:, :2]
        a, b = (np.take_along_axis(q.hold, top[:, k : k + 1], 1)[:, 0] for k in (0, 1))
        columns += [pack.deltas(top[:, 0], 1), pack.deltas(top[:, 1], 1), pack.deltas(np.rint(255 * a / np.maximum(a + b, 1e-9)).astype(int), 1)]
    highest = np.maximum.accumulate(np.r_[-1, q.faces.ravel()])[:-1]
    columns.append(pack.planes(highest + 1 - q.faces.ravel(), 3))
    return {"points": len(p), "faces": len(q.faces)}, pack.squeeze(b"".join(columns))


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--makehuman", type=Path, required=True)
    options = a.parse_args()
    body = figure.Body(options.makehuman)
    want, _ = figure.ride(body)
    figure.settle(body, want)
    still, rider = frame(), person(body)
    wheel = s.together([one(q, paint) for paint, q in bike.wheel()])
    cranks = s.together([one(q, paint) for paint, q in bike.crank()])
    print("triangles: bike", len(still.faces), "rider", len(rider.faces), "wheel", len(wheel.faces), "crank", len(cranks.faces), flush=True)
    wheels = [wheel.moved(None, at) for at in (bike.REAR, bike.FRONT)]
    parts, blocks = {}, {}
    for name, sheet, around in (("bike", still, [still, rider, *wheels]), ("rider", rider, [still, rider, *wheels]), ("wheel", wheel, [wheel]), ("crank", cranks, [cranks])):
        open_, veil, hidden = shade(sheet, around)
        columns = {"open": open_, **({"veil": veil} if name in ("bike", "rider") else {})}
        sheet = sheet.put(**columns)
        if name in ("bike", "rider"):
            # What nobody can see is left out. The lap opens and closes with every turn of the legs, so it stays.
            hidden &= (sheet.hold[:, 3:].sum(1) < 0.01) & (sheet.paint != NAMES.index("shorts"))
            sheet = sheet.of(sheet.faces[~hidden[sheet.faces].all(1)])
        parts[name], blocks[name] = block(sheet, name == "rider")
        print(name, parts[name], len(blocks[name]) // 1000, "kB", flush=True)
    round_ = lambda p: [round(float(v), 4) for v in p]  # noqa: E731
    legs = {}
    for h, side in ((-1, "L"), (1, "R")):
        legs[side] = {"hip": round_(body.head_of(f"upperleg01.{side}")), "knee": round_(body.head_of(f"lowerleg01.{side}")), "ankle": round_(body.head_of(f"foot.{side}")), "spindle": round_(gear.spindle(body, h))}
    header = {
        "format": 1, "bones": kit.BONES, "veil": VEIL, "parts": parts,
        "paint": [{"name": k, "colour": c, "rough": r, "metal": m, "kit": t} for k, (c, r, m, t) in PAINT.items()],
        "legs": legs, "neck": round_(body.head_of("neck02")), "back": round_(body.head_of("spine04")),
        "rear": round_(bike.REAR), "front": round_(bike.FRONT), "centre": round_(bike.BB), "crank": bike.CRANK, "wheel": bike.WHEEL,
    }
    DEST.write_bytes(pack.container(header, blocks))
    print(DEST, DEST.stat().st_size // 1000, "kB")


if __name__ == "__main__":
    main()
