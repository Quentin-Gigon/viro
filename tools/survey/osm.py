"""Cut a dated OpenStreetMap extract (Geofabrik, .osm.pbf) down to what lies near the courses."""

import gzip
import json

import numpy as np

NEAR = 260  # metres from the course's line
KEYS = (
    "highway", "barrier", "railway", "man_made", "natural", "waterway", "power", "aerialway", "bridge", "tunnel",
    "public_transport", "traffic_sign", "amenity", "tourism", "historic", "landuse", "leisure", "place", "information",
    "building", "mountain_pass", "water", "area:highway", "shop", "office", "craft", "healthcare",
)
TAGS = set(KEYS) | {
    "lanes", "width", "surface", "sidewalk", "sidewalk:both", "sidewalk:left", "sidewalk:right", "cycleway",
    "cycleway:both", "cycleway:left", "cycleway:right", "cycleway:both:lane", "cycleway:left:lane",
    "cycleway:right:lane", "footway", "crossing", "crossing:markings", "crossing:island", "layer", "level", "name",
    "ref", "height", "ele", "material", "fence_type", "wall", "kerb", "oneway", "junction", "lit", "lane_markings",
    "maxspeed", "covered", "area", "service", "tracktype", "smoothness", "direction", "support", "tower:type",
    "leaf_type", "leaf_cycle", "species", "denotation", "genus", "diameter_crown", "electrified", "gauge", "tracks",
    "embankment", "cutting", "guard_rail", "bridge:structure", "bridge:support", "parking", "parking:both",
    "parking:left", "parking:right", "hazard", "inscription", "destination", "min_height", "crop", "bench", "shelter",
    "building:levels", "building:colour", "building:material", "roof:colour", "roof:material", "roof:shape", "orientation", "capacity",
}


def cut(source, folder, lines, project):
    """lines: {course: LineString on the national grid}. project: lon, lat -> grid."""
    import osmium
    from shapely import prepare
    from shapely.geometry import LineString, Point

    todo = [k for k in lines if not (folder / f"osm-{k}.json.gz").exists()]
    if not todo:
        return
    areas = {k: lines[k].buffer(NEAR) for k in todo}
    for area in areas.values():
        prepare(area)
    found = {k: [] for k in todo}
    # A quick test in degrees first: most of the country is nowhere near a course.
    edges = {}
    for k in todo:
        a, b, c, d = areas[k].bounds
        lon, lat = project.transform([a, a, c, c], [b, d, b, d], direction="INVERSE")
        edges[k] = (min(lon) - 0.002, min(lat) - 0.002, max(lon) + 0.002, max(lat) + 0.002)
    kinds = osmium.osm.NODE | osmium.osm.WAY
    stream = osmium.FileProcessor(str(source), kinds).with_locations("sparse_file_array")
    for item in stream.with_filter(osmium.filter.KeyFilter(*KEYS)):
        if item.is_node():
            if not item.location.valid():
                continue
            here = [(item.location.lon, item.location.lat)]
        else:
            here = [(n.lon, n.lat) for n in item.nodes if n.location.valid()]
            if len(here) < 2 or len(here) != len(item.nodes):
                continue
        x, y = zip(*here)
        for k, (a, b, c, d) in edges.items():
            if max(x) < a or min(x) > c or max(y) < b or min(y) > d:
                continue
            grid = np.column_stack(project.transform(x, y))
            if not areas[k].intersects(Point(grid[0]) if len(grid) == 1 else LineString(grid)):
                continue
            tags = {t.k: t.v for t in item.tags if t.k in TAGS}
            found[k].append([item.id, tags, np.round(grid, 2).tolist()])
    for k, rows in found.items():
        with gzip.open(folder / f"osm-{k}.json.gz", "wt", compresslevel=5) as f:
            json.dump(rows, f, ensure_ascii=False, separators=(",", ":"))
        print("OpenStreetMap", k, len(rows), flush=True)


def load(folder, course):
    """[(id, tags, points)]"""
    with gzip.open(folder / f"osm-{course}.json.gz", "rt") as f:
        return [(i, t, np.array(p)) for i, t, p in json.load(f)]
