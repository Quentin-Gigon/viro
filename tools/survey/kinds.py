"""What the ground is made of, in cells of half a metre.

The shapes come from swissTLM3D and OpenStreetMap. Where those only say "open land", the colours of the photo tell
stones, bare soil and grass apart. studio/survey/ground.mjs has a material for every kind.
"""

import cv2
import numpy as np

import daylight
import road as roads

MEADOW, PASTURE, WOOD, ROCK, SCREE, PAVED, GRAVEL, SOIL, VINES, WATER, MARSH, SNOW, SAND, LAVA, SETTS, CONCRETE, LAWN, ASH, WALL = range(19)
RUNNING = 19  # to 26: water that runs down a slope, one kind for each of eight directions. Only the finished files have them.
HARD = (PAVED, GRAVEL, CONCRETE, SETTS)  # where cars stand
PALE = 1.55  # times as bright as the asphalt of the course
CELLS = 2000

COVER = {  # swissTLM3D, land cover
    "Fels": ROCK, "Fels locker": ROCK, "Lockergestein": SCREE, "Lockergestein locker": SCREE, "Felsbloecke": SCREE,
    "Felsbloecke locker": SCREE, "Wald": WOOD, "Gletscher": SNOW, "Schneefeld Toteis": SNOW, "Feuchtgebiet": MARSH,
    "Stehende Gewaesser": WATER, "Fliessgewaesser": WATER,
}
LOOSE = ("Fels locker", "Lockergestein locker", "Felsbloecke locker")  # stones with grass in between
USE = {"Reben": VINES}
OSM = {
    ("landuse", "vineyard"): VINES, ("landuse", "farmland"): SOIL, ("natural", "beach"): SAND, ("natural", "sand"): SAND,
    ("natural", "bare_rock"): ROCK, ("natural", "scree"): SCREE, ("natural", "water"): WATER, ("amenity", "parking"): PAVED,
    ("place", "square"): PAVED, ("man_made", "pier"): CONCRETE, ("leisure", "slipway"): CONCRETE,
}
# The cadastral survey's areas. What it calls hard ground or a garden, the photo tells apart.
STREET, PATH, ISLAND, TRACKS, YARD, GARDEN, FIELD, ROWS, ROUGH, STREAM, REED, TREES, POOL, HOME = range(1, 15)
PLOTS = {
    "Strasse_Weg": STREET, "Trottoir": PATH, "Verkehrsinsel": ISLAND, "Bahn": TRACKS, "uebrige_befestigte": YARD, "Flugplatz": YARD,
    "Gartenanlage": GARDEN, "Acker_Wiese_Weide": FIELD, "Reben": ROWS, "uebrige_Intensivkultur": FIELD, "uebrige_humusierte": ROUGH,
    "Gewaesser_fliessendes": STREAM, "Gewaesser_stehendes": STREAM, "Schilfguertel": REED, "geschlossener_Wald": TREES,
    "uebrige_bestockte": TREES, "Wytweide_dicht": TREES, "Wasserbecken": POOL, "Gebaeude": HOME,
}
# Land where people mow the grass.
KEPT = {
    "landuse": ("residential", "commercial", "retail", "industrial", "garages", "cemetery", "recreation_ground", "village_green", "religious", "education", "allotments", "railway"),
    "leisure": ("garden", "park", "pitch", "golf_course", "playground", "swimming_area", "sports_centre", "miniature_golf"),
    "tourism": ("camp_site", "caravan_site"), "amenity": ("school", "kindergarten", "hospital", "place_of_worship", "grave_yard"),
}
# What each kind looks like in the sun, for places that the photo only shows in the deepest shade.
USUAL = {
    MEADOW: (0.105, 0.150, 0.060), PASTURE: (0.105, 0.125, 0.056), WOOD: (0.062, 0.080, 0.038), ROCK: (0.20, 0.20, 0.175),
    SCREE: (0.24, 0.24, 0.21), PAVED: (0.20, 0.20, 0.19), GRAVEL: (0.25, 0.24, 0.21), SOIL: (0.17, 0.135, 0.095), VINES: (0.13, 0.14, 0.075),
    MARSH: (0.10, 0.12, 0.055), SETTS: (0.24, 0.24, 0.22), CONCRETE: (0.30, 0.30, 0.28), LAWN: (0.090, 0.140, 0.050),
    SAND: (0.42, 0.36, 0.25), LAVA: (0.090, 0.084, 0.078), ASH: (0.070, 0.066, 0.064),
}
SURFACE = {
    "asphalt": PAVED, "paved": PAVED, "concrete": CONCRETE, "concrete:plates": CONCRETE, "paving_stones": CONCRETE,
    "sett": SETTS, "cobblestone": SETTS, "unhewn_cobblestone": SETTS, "gravel": GRAVEL, "fine_gravel": GRAVEL,
    "compacted": GRAVEL, "ground": GRAVEL, "dirt": GRAVEL, "unpaved": GRAVEL, "pebblestone": GRAVEL, "sand": SAND,
}


class Map:
    """A square of ground, drawn shape by shape."""

    def __init__(self, square, first):
        self.left, self.bottom, self.side = square
        self.cells = np.full((CELLS, CELLS), first, np.uint8)
        self.scale = CELLS / self.side

    def spots(self, points):
        """Pixels with 4 binary places, as OpenCV wants them."""
        x = (points[:, 0] - self.left) * self.scale
        y = (self.bottom + self.side - points[:, 1]) * self.scale
        return np.rint(np.column_stack([x, y]) * 16 - 8).astype(np.int32)

    def near(self, points, margin=20):
        low, high = points[:, :2].min(0), points[:, :2].max(0)
        return (
            high[0] > self.left - margin and low[0] < self.left + self.side + margin
            and high[1] > self.bottom - margin and low[1] < self.bottom + self.side + margin
        )

    def area(self, rings, kind, mask=None):
        rings = [self.spots(r) for r in rings if len(r) > 2]
        if rings:
            cv2.fillPoly(self.cells if mask is None else mask, rings, int(kind), cv2.LINE_8, 4)

    def line(self, points, wide, kind):
        """A strip along a line, `wide` metres across."""
        import shapely

        if len(points) < 2:
            return
        shape = shapely.LineString(points[:, :2]).buffer(wide / 2, cap_style="flat", join_style="round")
        for part in getattr(shape, "geoms", [shape]):
            if not part.is_empty:
                self.area([np.array(r.coords) for r in (part.exterior, *part.interiors)], kind)


def draw(square, land, use, traffic, ways, streams, osm, height, slope, light, own, tall, homes, road, plots=(), raised=(), dense=None, grey_road=0.25):
    """The kinds of one square. height, slope (cosine of the tilt) and light (evened photo) are CELLS × CELLS.

    own(points): True for lines that are the course's own road, which has a surface of its own.
    tall: how high something stands above the ground in each cell. homes, road: metres to the nearest house and to the
    course. plots: areas of the cadastral survey. raised: outlines of pavements. dense: share of the ground under houses.
    grey_road: how bright the photo shows the asphalt of the course.
    """
    plot = np.zeros((CELLS, CELLS), np.uint8)
    m = Map(square, MEADOW)
    m.cells[height > 1650] = PASTURE
    loose = np.zeros_like(m.cells)
    mixed = np.zeros_like(m.cells)
    kept = (homes < 14).astype(np.uint8)
    for info, parts in land:
        kind = COVER.get(info.get("OBJEKTART"))
        if kind is None or not any(m.near(p) for p in parts):
            continue
        m.area(parts, kind)
        if info["OBJEKTART"] in LOOSE:
            m.area(parts, 1, loose)
        else:
            m.area(parts, 0, loose)
        if kind in (ROCK, SCREE):
            m.area(parts, 1, mixed)
    for info, parts in use:
        kind = USE.get(info.get("OBJEKTART"))
        if kind is not None and any(m.near(p) for p in parts):
            m.area(parts, kind)
    for _, tags, points in osm:
        if len(points) < 4 or np.abs(points[0] - points[-1]).max() > 0.01 or not m.near(points):
            continue
        if any(tags.get(key) in values for key, values in KEPT.items()):
            m.area([points], 1, kept)
        for (key, value), kind in OSM.items():
            if tags.get(key) == value and not (key == "amenity" and tags.get("parking") in ("underground", "multi-storey")):
                m.area([points], SURFACE.get(tags.get("surface"), kind))
    # The map draws a wood round all its trees. Where none stands there is grass in between.
    turf = np.where(height > 1650, PASTURE, MEADOW).astype(np.uint8)
    clearing = (m.cells == WOOD) & (cv2.blur((tall < 1.2).astype(np.float32), (9, 9)) > 0.8)
    m.cells[clearing] = turf[clearing]
    # Stones, soil and grass by their colour.
    lab = cv2.cvtColor(daylight.display(light).astype(np.float32), cv2.COLOR_RGB2LAB)
    lab = cv2.GaussianBlur(lab, (0, 0), 0.9)
    bright, red, yellow = lab[..., 0], lab[..., 1], lab[..., 2]
    grey = (yellow < 9.5) & (np.abs(red) < 5) & (bright > 34)
    green = (yellow > 13) & (red < 4)
    grey = cv2.medianBlur(grey.astype(np.uint8), 5) > 0
    green = cv2.medianBlur(green.astype(np.uint8), 7) > 0
    open_ = (m.cells == MEADOW) | (m.cells == PASTURE)
    high = height > 1300
    level = np.where(homes < 30, PAVED, np.where((homes < 45) | (road < 40), GRAVEL, SCREE))
    # What the map does not call scree is mostly bare rock between the grass.
    m.cells[open_ & grey & high] = np.where(slope < 0.955, ROCK, level)[open_ & grey & high]
    m.cells[open_ & grey & ~high] = np.where((homes < 30) | (kept > 0) & (homes < 60), PAVED, GRAVEL)[open_ & grey & ~high]
    grown = (mixed > 0) & green & np.isin(m.cells, (ROCK, SCREE))
    m.cells[grown] = turf[grown]
    earth = cv2.medianBlur(((red > 3.2) & (yellow > 9) & (bright > 30)).astype(np.uint8), 9) > 0
    m.cells[(m.cells == MEADOW) & earth & (height < 900)] = SOIL
    m.cells[(m.cells == SOIL) & green] = MEADOW
    m.cells[np.isin(m.cells, (MEADOW, SOIL)) & (kept > 0)] = LAWN
    m.cells = cv2.medianBlur(m.cells, 7)  # single cells are mostly noise
    surveyed = Map(square, 0)
    for kind, rings in plots:
        if kind in PLOTS and any(surveyed.near(r) for r in rings[:1]):
            surveyed.area(rings, PLOTS[kind], plot)
    lush = cv2.medianBlur(((yellow > 10) & (red < -1.5)).astype(np.uint8), 7) > 0
    garden = np.where(grey & (homes < 12), PAVED, LAWN)
    if dense is not None:
        # In a town the ground between the houses is paved, unless something green grows there. Shade in the photo is a
        # little green as well, but only in small spots and strips.
        town = dense > 0.17
        beds = cv2.morphologyEx(lush.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        _, label, stats, _ = cv2.connectedComponentsWithStats(beds, connectivity=4)
        large = stats[:, cv2.CC_STAT_AREA] >= 28  # 7 square metres
        large[0] = False
        lush = np.where(town, large[label], lush)
        garden = np.where(town & ~lush & (homes < 12), PAVED, garden)
        paved = (dense > 0.17) & (homes < 22) & ~lush & np.isin(m.cells, (MEADOW, LAWN, SOIL, GRAVEL, PASTURE, SCREE)) & (plot == 0)
        m.cells[cv2.medianBlur(paved.astype(np.uint8), 9) > 0] = PAVED
    pale_ = (bright > 62) & (yellow > 4)
    for at, kind in ((YARD, np.where(lush, LAWN, np.where(pale_ & (homes < 25), CONCRETE, PAVED))), (GARDEN, garden), (TRACKS, GRAVEL), (ROWS, VINES), (REED, MARSH), (POOL, WATER), (HOME, PAVED)):
        m.cells = np.where(plot == at, kind, m.cells).astype(np.uint8)
    m.cells[(plot == FIELD) & np.isin(m.cells, (PAVED, LAWN))] = GRAVEL if height.mean() > 1300 else MEADOW
    m.cells[(plot == ROUGH) & (m.cells == PAVED)] = MEADOW
    m.cells[(plot == TREES) & (tall > 1.2)] = WOOD
    # Small streams, where they are calm enough to mirror the sky. Down a slope the photo shows them well enough.
    before = m.cells.copy()
    for info, parts in streams:
        for p in parts:
            if m.near(p) and info.get("VERLAUF") not in ("Unterirdisch", "100"):
                m.line(p, 1.3, WATER)
    steep = cv2.blur(slope.astype(np.float32), (9, 9)) < 0.992
    m.cells = np.where(steep & (before != WATER) | (plot > 0) & (plot != STREAM), before, m.cells)
    m.cells[plot == STREAM] = WATER
    for info, parts in traffic:
        if any(m.near(p) for p in parts):
            m.area(parts, PAVED)
    streets(m, ways, osm, own)
    if (plot > 0).any():
        # The survey knows the streets to the centimetre. Of the map's strips only their kind is needed: that of the nearest.
        natural, solid = Map(square, 0), Map(square, 0)
        for info, parts in ways:
            half = roads.CLASSES.get(info.get("OBJEKTART"), 0)
            for p in parts if half else ():
                strips = natural if info.get("BELAGSART") == "Natur" else solid
                if strips.near(p):
                    strips.line(p, 2 * half, 1)
        gap = [cv2.distanceTransform((v.cells == 0).astype(np.uint8), cv2.DIST_L2, 5) if v.cells.any() else np.full(plot.shape, 1e6, np.float32) for v in (natural, solid)]
        natural = (gap[0] < 4) & (gap[0] < gap[1])  # within two metres of its strip
        inside = np.isin(plot, (STREET, PATH, ISLAND, YARD, GARDEN, ROUGH, HOME, ROWS, STREAM)) & (before != m.cells) & np.isin(m.cells, (PAVED, GRAVEL))
        m.cells = np.where(inside & ~np.isin(plot, (STREET, PATH, ISLAND)), before, m.cells)
        m.cells[plot == STREET] = np.where(natural, np.where(lush, MEADOW, GRAVEL), np.where(np.isin(m.cells, (SETTS, CONCRETE)), m.cells, PAVED))[plot == STREET]
        m.cells[plot == PATH] = PAVED
        m.cells[plot == ISLAND] = np.where(lush, LAWN, PAVED)[plot == ISLAND]
    for rings in raised:
        if m.near(rings[0]):
            hard = np.zeros_like(m.cells)
            m.area(rings, 1, hard)
            m.cells[(hard > 0) & (plot != ISLAND) & ~np.isin(m.cells, (SETTS, CONCRETE))] = PAVED
    yard = (m.cells == PAVED) & ~np.isin(plot, (STREET, PATH, ISLAND)) & (homes > 0)
    pale = laid(yard, (light @ daylight.WEIGHT).astype(np.float32) / grey_road, tall, homes)
    m.cells = np.where(pale > 0, pale, m.cells).astype(np.uint8)
    return sheltered(m.cells, homes)


def laid(yard, value, tall, homes):
    """No asphalt is much brighter than that of the road. Pale yards are laid with gravel, or with concrete right at a house.
    Returns that kind, or 0. value: how bright the photo is, 1 like the road."""
    out = np.zeros(yard.shape, np.uint8)
    # Cars and their shadows stand on the same ground as what is beside them.
    car = cv2.dilate(((tall > 0.6) | (value < 0.72) | (value > 2.6)).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    clear = yard & ~car
    if clear.sum() < 200:
        return out
    seen = np.where(clear, value, 0)
    share = cv2.blur(clear.astype(np.float32), (9, 9))
    mean = cv2.blur(seen.astype(np.float32), (9, 9)) / np.maximum(share, 0.05)
    known = clear & (share > 0.2)
    _, spot = cv2.distanceTransformWithLabels((~known).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    flags = np.zeros(spot.max() + 1, bool)
    flags[spot[known]] = mean[known] > PALE
    count, label, stats, _ = cv2.connectedComponentsWithStats((flags[spot] & yard).astype(np.uint8), connectivity=4)
    inner = np.bincount(label.ravel(), (homes > 10).ravel(), count) / np.maximum(stats[:, cv2.CC_STAT_AREA], 1)
    kind = np.where(stats[:, cv2.CC_STAT_AREA] < 160, 0, np.where(inner > 0.45, GRAVEL, CONCRETE))  # 40 square metres
    kind[0] = 0
    return kind[label].astype(np.uint8)


def running(cells, z, cell=0.5, reach=5.0, least=0.012):
    """Where water runs down a slope, and which way: 1 to 8 clockwise from north, else 0. z: heights of the cells.
    A plane is laid through the water around each cell, so that the banks do not count."""
    out = np.zeros(cells.shape, np.uint8)
    i, j = np.nonzero(cells == WATER)
    if len(i) < 40:
        return out
    cut = slice(i.min(), i.max() + 1), slice(j.min(), j.max() + 1)
    wet = (cells[cut] == WATER).astype(np.float64)
    low = np.where(wet > 0, z[cut] - z[i, j].mean(), 0).astype(np.float64)
    south, east = np.meshgrid(*((np.arange(n) - n / 2) * cell for n in wet.shape), indexing="ij")
    soft = lambda v: cv2.GaussianBlur(v, (0, 0), reach / cell)  # noqa: E731
    total = soft(wet) + 1e-9
    mean = lambda v: soft(wet * v) / total  # noqa: E731
    e, s, h = mean(east), mean(south), mean(low)
    ee, es, ss = mean(east * east) - e * e + 0.5, mean(east * south) - e * s, mean(south * south) - s * s + 0.5
    eh, sh = mean(east * low) - e * h, mean(south * low) - s * h
    a, b = (ss * eh - es * sh) / (ee * ss - es * es), (ee * sh - es * eh) / (ee * ss - es * es)
    runs = mean(np.clip((np.hypot(a, b) - least) / 0.01 + 0.5, 0, 1)) > 0.5
    way = np.rint(np.degrees(np.arctan2(-a, b)) / 45).astype(int) % 8
    out[cut] = np.where((wet > 0) & runs, way + 1, 0)
    return out


def shored(cells, flow=None):
    """The kinds with the share of water around each cell in the upper three bits, so that the app can draw smooth shores.
    flow: see `running`."""
    wet = (cells == WATER).astype(np.float32)
    if not wet.any():
        return cells
    around = np.rint(cv2.GaussianBlur(wet, (0, 0), 1.1) * 7).astype(np.uint8)
    if flow is not None:
        cells = np.where(flow > 0, RUNNING - 1 + flow, cells).astype(np.uint8)
    return cells | around << 5


def sheltered(cells, homes):
    """Below eaves no grass grows. The ground there is like the yard around, or a dry strip of gravel."""
    roofed = (homes <= 0).astype(np.uint8)
    if not roofed.any():
        return cells
    _, spot = cv2.distanceTransformWithLabels(roofed, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    around = np.zeros(spot.max() + 1, np.uint8)
    around[spot[roofed == 0]] = cells[roofed == 0]
    below = around[spot]
    below = np.where(np.isin(below, HARD), below, GRAVEL)
    return np.where((roofed > 0) & ~np.isin(cells, (PAVED, *HARD, WATER)), below, cells).astype(np.uint8)


def streets(m, ways, osm, own):
    """Draw all roads and paths but the course's own. Paths first, roads on top of them."""
    for info, parts in sorted(ways, key=lambda w: roads.CLASSES.get(w[0].get("OBJEKTART"), 0)):
        half = roads.CLASSES.get(info.get("OBJEKTART"), 0)
        if not half or info.get("OBJEKTART") in ("Faehre", "Autozug", "Markierte Spur") or info.get("STUFE", "0").startswith("-") or "Bruecke" in (info.get("KUNSTBAUTE") or ""):
            continue  # a bridge is built above the ground
        kind = GRAVEL if info.get("BELAGSART") == "Natur" else PAVED
        for p in parts:
            if m.near(p) and not own(p):
                m.line(p, 2 * half, kind)
    for _, tags, points in osm:
        kind = SURFACE.get(tags.get("surface"))
        if "highway" not in tags or kind is None or kind == PAVED or len(points) < 2 or not m.near(points):
            continue
        closed = np.abs(points[0] - points[-1]).max() < 0.01 and len(points) > 3 and tags.get("area") == "yes"
        if closed:
            m.area([points], kind)
        elif kind in (SETTS, CONCRETE):
            if own(points):
                continue
            wide = {"footway": 1.8, "path": 1.4, "steps": 1.8, "track": 2.8, "service": 3.2}.get(tags["highway"], 5.2)
            m.line(points, wide, kind)
