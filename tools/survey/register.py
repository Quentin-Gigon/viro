"""What the federal register of buildings (GWR) knows about a house: its use, its age and how many storeys it has.

The register is open data of the Federal Statistical Office, one archive per canton.
"""

import csv
import io
import zipfile

import numpy as np

import sources

URL = "https://public.madd.bfs.admin.ch/{}.zip"
CANTONS = {
    "tremola": ("ti", "ur"), "scheidegg": ("be",), "chasseral": ("be", "ne"), "leman": ("vd",), "bielersee": ("be", "ne"),
    "alpine": ("ur", "vs"), "zurich": ("zh",), "buchenegg": ("zh",),
}
NEAR = 1200  # metres from the road
PERIOD = {  # the middle of each building period
    8011: 1890, 8012: 1932, 8013: 1953, 8014: 1965, 8015: 1975, 8016: 1983, 8017: 1988, 8018: 1993, 8019: 1998,
    8020: 2003, 8021: 2008, 8022: 2013, 8023: 2019,
}
ONE, TWO, FLATS, HOME, HOTEL, LODGE, OFFICE, SHOP, INN = 1110, 1121, 1122, 1130, 1211, 1212, 1220, 1230, 1231
STATION, GARAGE, WORKS, STORE, CULTURE, MUSEUM, SCHOOL, CLINIC, SPORT = 1241, 1242, 1251, 1252, 1261, 1262, 1263, 1264, 1265
FARM, CHURCH, MONUMENT, OTHER, STABLE, GLASS, BARN = 1271, 1272, 1273, 1274, 1276, 1277, 1278


def load(survey, course, line):
    """Rows of (east, north, use, year, storeys) near a course. 0 where the register does not know."""
    from scipy.spatial import cKDTree

    def read():
        road = cKDTree(np.asarray(line)[::20])
        rows = []
        for canton in CANTONS.get(course, ()):
            path = survey.cache / "register" / f"{canton}.zip"
            if not path.exists():
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(sources.fetch(URL.format(canton)).content)
            with zipfile.ZipFile(path) as z, z.open("gebaeude_batiment_edificio.csv") as f:
                for r in csv.DictReader(io.TextIOWrapper(f, "utf-8"), delimiter="\t"):
                    if r["GSTAT"] != "1004" or not r["GKODE"]:
                        continue  # planned, given up or gone
                    whole = lambda k: int(r[k]) if (r[k] or "").isdigit() else 0  # noqa: E731,B023
                    rows.append((float(r["GKODE"]), float(r["GKODN"]), whole("GKLAS"), whole("GBAUJ") or PERIOD.get(whole("GBAUP"), 0), whole("GASTW")))
        rows = np.array(rows).reshape(-1, 5)
        return rows[road.query(rows[:, :2])[0] < NEAR]

    return survey.kept(f"register-{course}.npy", read)


def join(houses, rows):
    """Give every house its row: house["known"] = (use, year, storeys)."""
    import shapely
    from scipy.spatial import cKDTree

    from houses import footprint, outline

    if not len(rows):
        return
    tree = cKDTree(rows[:, :2])
    for house in houses:
        flat = footprint(house)
        if not len(flat):
            continue
        p = flat.reshape(-1, 2)
        middle, reach = (p.min(0) + p.max(0)) / 2, np.linalg.norm(np.ptp(p, axis=0)) / 2 + 3
        near = tree.query_ball_point(middle, reach)
        if not near:
            continue
        shape, spots = outline(np.dstack([flat, np.zeros(flat.shape[:2])])), shapely.points(rows[near, :2])
        gap = shapely.distance(shape, spots)
        best = gap.min()
        if best > 2.5:
            continue
        inside = [near[k] for k in np.flatnonzero(gap <= max(best, 0.3))]
        i = max(inside, key=lambda k: (rows[k, 4], rows[k, 3]))
        house["known"] = tuple(int(v) for v in rows[i, 2:5])
