"""Rebuild the Swiss course JSONs from frozen BRouter lines and swissALTI3D.

Python 3.9+ for --check, plus pyproj for rebuilding. See studio/routes/SOURCES.md.
"""
import argparse
import bisect
import hashlib
import io
import json
import math
import statistics
import urllib.request
from array import array
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

DEST = Path(__file__).resolve().parents[1] / "studio" / "routes"
SOURCE = "Roads © OpenStreetMap contributors (ODbL 1.0) via BRouter · Elevation ©swisstopo (swissALTI3D)"
COURSES = {
    "zurich": {
        "name": "Zürich Lakefront",
        "subtitle": "Bürkliplatz to Küsnacht and back",
        "description": "Cross the Quaibrücke and follow the eastern shore of Lake Zürich to Küsnacht. "
                       "This easy out-and-back has a short rise on the return through Zollikon.",
    },
    "buchenegg": {
        "name": "Buchenegg",
        "subtitle": "Adliswil to Buchenegg",
        "description": "Climb Waldistrasse from Adliswil and take the bends of Bucheneggstrasse to the pass. "
                       "The steepest pitch of this one-way climb comes in the first 200 m.",
    },
    "alpine": {
        "name": "Furka Pass",
        "subtitle": "Realp to Furka Pass",
        "description": "Wind through the hairpins above Realp on the eastern side of the Furka Pass. "
                       "The gradient eases near the summit of this one-way climb.",
    },
}

# BRouter's rounded length (m), expected smoothed ascent (m), max absolute grade (%).
CHECKS = {"zurich": (12913, 36, 6.5), "buchenegg": (3841, 290, 12.5), "alpine": (12311, 890, 11)}
# Spot checks (distance, LN02 height) from geo.admin.ch's height service, 2026-12-13.
HEIGHT_CHECKS = {
    "zurich": [(0, 407.9), (6427.7, 409.7), (12917.8, 407.9)],
    "buchenegg": [(0, 497.0), (2148.2, 653.8), (3846.1, 785.8)],
    "alpine": [(0, 1538.9), (5368.0, 1984.8), (12308.1, 2428.7)],
}
# Chainages refer only to the frozen geometry below. Interpolate between intact
# road surfaces at each end of the Quaibrücke and five short dips on the Furka.
GAPS = {
    "zurich": [(120, 256), (-256, -120)],
    "alpine": [(1144, 1156), (7506, 7522), (7594, 7604), (9716, 9736), (11232, 11246)],
}


def decode_line(encoded):
    """Decode polyline6 into WGS84 (lon, lat) tuples. BRouter heights are excluded."""
    deltas = []
    value = shift = 0
    for char in encoded:
        bits = ord(char) - 63
        value |= (bits & 31) << shift
        shift += 5
        if bits < 32:
            deltas.append((value >> 1) ^ -(value & 1))
            value = shift = 0
    if shift or len(deltas) % 2:
        raise ValueError("Truncated road geometry")
    lat = lon = 0
    line = []
    for north, east in zip(deltas[::2], deltas[1::2]):
        lat += north
        lon += east
        line.append((lon / 1e6, lat / 1e6))
    return line


def read_tile(key, cache):
    year, digest = TILES[key]
    item = f"swissalti3d_{year}_{key}"
    filename = f"{item}_2_2056_5728.xyz.zip"
    path = cache / filename
    if path.exists():
        data = path.read_bytes()
    else:
        url = f"https://data.geo.admin.ch/ch.swisstopo.swissalti3d/{item}/{filename}"
        req = urllib.request.Request(url, headers={"User-Agent": "viro-course-builder/1.0"})
        with urllib.request.urlopen(req, timeout=60) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected swissALTI3D checksum for {filename}")
    if not path.exists():
        path.write_bytes(data)
    with ZipFile(io.BytesIO(data)) as archive:
        rows = archive.read(archive.namelist()[0]).splitlines()
    # The pinned XYZ grids are north-first, west to east, with odd metre centres.
    heights = array("d", (float(row.split()[-1]) for row in rows[1:]))
    if len(heights) != 500 * 500:
        raise ValueError(f"Unexpected grid size for {filename}")
    return heights


def terrain(cache):
    @lru_cache(maxsize=8)
    def tile(key):
        return read_tile(key, cache)

    def cell(x, y):
        grid = tile(f"{x // 1000}-{y // 1000}")
        return grid[(499 - y % 1000 // 2) * 500 + x % 1000 // 2]

    def height(east, north):
        # Bilinear interpolation in LV95, including across 1 km tile boundaries.
        x = math.floor((east - 1) / 2) * 2 + 1
        y = math.floor((north - 1) / 2) * 2 + 1
        u, v = (east - x) / 2, (north - y) / 2
        lower = (1 - u) * cell(x, y) + u * cell(x + 2, y)
        upper = (1 - u) * cell(x, y + 2) + u * cell(x + 2, y + 2)
        return (1 - v) * lower + v * upper

    return height


def filtered(values, radius, function):
    # Odd reflection continues the local slope and preserves both end heights.
    left = [2 * values[0] - x for x in values[radius:0:-1]]
    right = [2 * values[-1] - x for x in values[-2:-radius-2:-1]]
    data = left + values + right
    return [function(data[i:i + 2 * radius + 1]) for i in range(len(values))]


def profile(key, length, at, height):
    count = round(length / 2)
    step = length / count
    heights = [height(*at(i * step)) for i in range(count + 1)]
    if not all(350 < h < 2500 for h in heights):
        raise ValueError(f"{key}: missing or implausible terrain")
    for start, end in GAPS.get(key, []):
        a = round((length + start if start < 0 else start) / step)
        b = round((length + end if end < 0 else end) / step)
        for i in range(a + 1, b):
            heights[i] = heights[a] + (heights[b] - heights[a]) * (i - a) / (b - a)
    heights = filtered(heights, 2, statistics.median)
    for _ in range(2):
        heights = filtered(heights, 10, statistics.fmean)

    def altitude(distance):
        i = min(count - 1, int(distance / step))
        return heights[i] + (heights[i + 1] - heights[i]) * (distance / step - i)

    return altitude


def stations(chain, at):
    """Keep the apexes of tight bends and the exact Küsnacht turnaround."""
    bends = []
    for d in chain[1:-1]:
        x, y = at(d)
        x0, y0 = at(max(0, d - 12))
        x1, y1 = at(min(chain[-1], d + 12))
        angle = math.atan2(y - y0, x - x0) - math.atan2(y1 - y, x1 - x)
        turn = abs((math.degrees(angle) + 180) % 360 - 180)
        if turn >= 35:
            bends.append((turn, d))
    anchors = [0, chain[-1]]
    for _, d in sorted(bends, reverse=True):
        if min(abs(d - a) for a in anchors) > 32:
            anchors.append(d)
    anchors.sort()
    for a, b in zip(anchors, anchors[1:]):
        count = min(round((b - a) / 18), math.floor((b - a) / 15))
        for k in range(count):
            yield a + (b - a) * k / count
    yield chain[-1]


def build(key, height):
    from pyproj import Geod, Transformer

    coords = decode_line(ROADS[key])
    geod = Geod(ellps="WGS84")
    projection = Transformer.from_crs(4326, 2056, always_xy=True)
    grid = [projection.transform(*p) for p in coords]
    chain = [0]
    for a, b in zip(coords, coords[1:]):
        segment = geod.inv(*a, *b)[2]
        if not 0 < segment < 300:
            raise ValueError(f"{key}: bad source segment {a} to {b}")
        chain.append(chain[-1] + segment)

    def at(d, vertices=grid):
        i = min(len(chain) - 1, max(1, bisect.bisect_left(chain, d)))
        t = (d - chain[i - 1]) / (chain[i] - chain[i - 1])
        a, b = vertices[i - 1], vertices[i]
        return a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])

    altitude = profile(key, chain[-1], at, height)
    points = []
    for d in stations(chain, at):
        lon, lat = at(d, coords)
        points.append([round(d, 1), round(altitude(d), 2), round(lat, 6), round(lon, 6)])
    return {"id": key, **COURSES[key], "source": SOURCE, "points": points}


def validate(key, route):
    def check(condition, message):
        if not condition:
            raise ValueError(f"{key}: {message}")

    points = route["points"]
    check(route == {"id": key, **COURSES[key], "source": SOURCE, "points": points}, "metadata")
    check(isinstance(points, list) and len(points) > 2 and all(
        isinstance(p, list) and len(p) == 4
        and all(type(v) in (float, int) and math.isfinite(v) for v in p)
        for p in points), "point format")
    coords = decode_line(ROADS[key])
    check(points[0][0] == 0, "start distance")
    for point, (lon, lat) in ((points[0], coords[0]), (points[-1], coords[-1])):
        check(point[2:] == [lat, lon], "endpoint coordinates")
    if key == "zurich":
        check(points[0][1:] == points[-1][1:] and
              sum(p[2:] == [47.31934, 8.579116] for p in points) == 1, "turnaround")
    expected_length, expected_gain, limit = CHECKS[key]
    length = points[-1][0]
    check(abs(length - expected_length) < 0.002 * expected_length, "distance vs BRouter")
    gain = chords = 0
    grades = []
    for a, b in zip(points, points[1:]):
        d = b[0] - a[0]
        check(15 <= d <= 40, f"spacing at {a[0]} m")
        dx = (b[3] - a[3]) * math.cos(math.radians((a[2] + b[2]) / 2))
        chord = 111195 * math.hypot(dx, b[2] - a[2])
        check(0.78 * d <= chord <= 1.015 * d, f"geometry at {a[0]} m")
        chords += chord
        gain += max(b[1] - a[1], 0)
        grades.append(100 * (b[1] - a[1]) / d)
    check(chords > 0.99 * length, "chord length")
    distances = [p[0] for p in points]
    for d, expected in HEIGHT_CHECKS[key]:
        i = max(1, bisect.bisect_left(distances, d))
        check(i < len(points), f"missing height check at {d} m")
        a, b = points[i - 1], points[i]
        h = a[1] + (b[1] - a[1]) * (d - a[0]) / (b[0] - a[0])
        check(abs(h - expected) < 0.5, f"height at {d} m")
    check(abs(gain - expected_gain) < 1, "ascent")
    check(max(map(abs, grades)) <= limit, "grade")
    check(max(abs(b - a) for a, b in zip(grades, grades[1:])) < 3.5, "grade change")
    print(f"{key}: {len(points)} points, {length:.1f} m, +{gain:.2f} m, "
          f"{min(grades):.2f}% to {max(grades):.2f}%")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate the shipped JSON offline")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache/golden-hour-ride/swissalti3d",
                        help="directory for versioned swissALTI3D archives")
    args = parser.parse_args()
    if args.check:
        for key in COURSES:
            validate(key, json.loads((DEST / f"{key}.json").read_text(encoding="utf-8")))
        return
    args.cache.mkdir(parents=True, exist_ok=True)
    height = terrain(args.cache)
    routes = {key: build(key, height) for key in COURSES}
    for key, route in routes.items():
        validate(key, route)
    DEST.mkdir(parents=True, exist_ok=True)
    for key, route in routes.items():
        data = json.dumps(route, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        (DEST / f"{key}.json").write_text(data + "\n", encoding="utf-8")


# swissALTI3D edition and SHA-256 from the swisstopo STAC file:checksum entries.
TILES = {
    "2675-1159": (2022, "4a4d8acf6a5b44e8fa2d61836698d67d506e5e8233eed93cc46677b9066f6619"),
    "2676-1159": (2022, "a19dac273b0ff89377ea0a9b0d3e4a565d4f9ce4fce33634ea2e462e9c538f82"),
    "2676-1160": (2022, "2f99961a32fa2df841add53403f22823937989bb6a94c0d6c9b1236713ce2318"),
    "2677-1160": (2022, "3893eb642380e03fea2bc2800f41ed46bc4622bf2c83ef95c246e5b8ac2ea8a0"),
    "2678-1160": (2022, "b413edad14638b400b68569030f9abd840be201463bbe1b1095f3f69f66476a5"),
    "2679-1160": (2022, "b4f3134dc7d47d348b99988c33f0f20e61b0b31c4852328b4aac95ae8c6d3122"),
    "2680-1160": (2022, "640dcb3517af1c25bb3b24d116c9bed8d9d88ee1aeed414663cfdc34d7a4dd60"),
    "2681-1160": (2022, "b3f03230548cdcabb88c89091c2154a612ff82c0df3b06cce3b39aff315ec81a"),
    "2681-1161": (2022, "562562170ca2ec86a2cdc2c3cc30a97adf2b2a076257dfd967d9b6a4142257d0"),
    "2674-1158": (2024, "23513cc693578a26e932a96c37f9dafb18c6ae6dc7b09aecab7eed84cd679431"),
    "2675-1158": (2024, "fe378887a187486eae77853be9938c9441c04d433f2ddf320eaa9dedfce02398"),
    "2680-1238": (2026, "02755f7aa916b42791d55e1bf9df29077e07c75a9427aa6e0e38d29016bacf28"),
    "2681-1238": (2026, "994a111137cdcae0bc8f378628752e147893cecc0ca129dc71174b67f5f1b36c"),
    "2681-1239": (2026, "c80b0370c6353eabc2e5c8c0a2c0bcd6f5e77c0b3779cc1366172747cfadcaf6"),
    "2682-1238": (2026, "51a0ec169a508db69a59651a4155883cccabda081cd1b6a51fcb577ca932c53e"),
    "2682-1239": (2026, "a063cc17de7f32b6f53b7dd3e5e1e39d9c6a399ea68daa88c754f5d2c39c8a0d"),
    "2683-1246": (2026, "bb5f390741b52f34ec6d260a6cf6cf64523812aca5aafd1d882d211c636e985a"),
    "2684-1244": (2026, "8c1daf9a4eb2d1a8c383df3d7bed57ec0c8fdd46ad0d3e6aa9b7801c08435ad6"),
    "2684-1245": (2026, "dce32796525404267ed7bfd38ac9535a4c578d2c8be3c68504dc53ec0425981c"),
    "2684-1246": (2026, "7d23cffdd2a19b98c4509064d3f0887d317c51663d148d556ff3dc3f42e989bb"),
    "2685-1242": (2026, "74900de2b57c4ec6695aa53dc5cdc3e7ca33b2e60cc9f27414498919ce6dd719"),
    "2685-1243": (2026, "a0d6673909658c4cbdd2fa93e1446447d4f1ad95ecf4684f9e613adc8fea20ea"),
    "2685-1244": (2026, "be5168cc34bc06a685f093b120acbaebc98c1e8eb5eba84b244ec9aaeb8336d3"),
    "2686-1241": (2026, "3ef64bb2dccd72c77cce3c099371bbd8c971ef6f75d8b2e3765247cfef368442"),
    "2686-1242": (2026, "67b3be6a4a6dcb4aa92413505bbbd638eca75d7df4f7ac5d190ab381ed5e8441"),
}

# OSM geometry only, © OpenStreetMap contributors, ODbL 1.0. See SOURCES.md.
# BRouter 2026-12-13, encoded polyline at 1e-6 degrees, latitude first.
ROADS = {
    "zurich": (
        'md_jyAwihhOgCcP}B{Vi@cFe@mE_@yCgAeBcD{No@uB}B{Fm@sBc@iCwNa{AKwAR}ARaLp@iCnBcDpBqB|PoLbHwEZ'
        'yISwAOaB?o@?m@@mA@gB?s@@a@?y@?u@@k@aC_BoA_CqGkScB{EaAeBb@oArE{Ine@ep@@aCzAwBlGyMnCqEjKeOzK'
        '{N|B{CjBkCv@w@|KiJtGmFpSoPxPyNnO{N^UbBwB`DFfBq@nWoTlAeAh@{@fA}ErBqC|JyInBaBtD_DlNmLfFcE|E{'
        'DbBuAnBcBdQqNf[yWnAeAl@e@pVkSdBwArZsVzCeC|A{AlBaBrBeBrBgBdPsMnYcV|BkBxYiVjQyNtMuKjAaAxHuGp'
        'EKvAo@jTmSrAoAb@sAVuDtEaEjBeBhNuMpCkClF_FdLiKx@{@hAiAjAiAXWfQ_Pd\\e[fD{ChOqNvAuAzGuGbCaCzAy'
        'AlAsApI_ItAsA|FoFdD}CfN_NrTmSbD_DrBmBrK}JvJeJt@s@fV}TlCeCdHsGlAgAfAeAhKoJ`DuCvQoPzEuEbI{Gv'
        'CqBrHyCbFcAdAQzBe@`g@wOj@XhExBrBlBtCtC|@pBl@fBhz@c{@tADd@_@jB}AtC_DfGwGhF{FhDgHpZeZnJuIfSm'
        'P`CuAnO{KtP{D|J}Dl@}BpIqExHcGbCyB~AuAxNwPhPkSnR_YrAeDlBkDJsGl@kD`AsBf@uFp^ic@`QeSrA{ArXs[`'
        'ZuW~FuG~s@w^fNsElMyCbN{Arn@aE`SwAv[aBdqAgIdS}AjEk@lDe@vOkDtFgB`SoIr{@ua@vT{I~VaGrUuEpEaAbk'
        '@iLlHoBvFkCnEyCbMwMrE_FpQeTjMmOt\\kZd[uQ`VaIvO_D~IiBbR_CrPmDrI}CxIwDfImDtbBkaAdF}CnIyD~IkCf'
        'MuBzToAb\\}A~BMrMu@lLmBfASpEqAfSuGxFsCxGqDtDeCv@g@zHaFtPsM~D}CzYmVf\\yXhg@sf@jKcMjHmLnOaZvC_'
        'FtE{H`FmFnLeHvP}J|NaIpS_L~LgH`GuCdLwC`J}BpBe@`GqAli@uLpKgC~ZmH|f@_MxJkCxAa@zN}DbFsAxQwDnH}'
        'AoH|AyQvDcFrA{N|DyA`@yJjC}f@~L_[lHqKfCmi@tLaGpAqBd@aJ|BeLvCaGtC_MfHqS~K}N`IwP|JoLdHaFlFuEz'
        'HwC~EoO`ZkHlLkKbMig@rf@g\\xX{YlV_E|CuPrM{H`Fw@f@uDdCyGpDyFrCgStGqEpAgARmLlBsMt@_CLc\\|A{TnAg'
        'MtB_JjCoIxDeF|CubBjaAgIlDyIvDsI|CsPlDcR~B_JhBwO~CaV`Ie[tQu\\jZkMlOqQdTsE~EcMvMoExCwFjCmHnBc'
        'k@hLqE`AsUtE_W`GwTzIs{@ta@aSnIuFfBwOjDmDd@kEj@eS|AeqAfIGiCA_@kAm]GoG@kBgR?kp@}@gSp@iJ|@{Ep'
        'AcCp@kQ~FgOzH{LvJyUdTmSvSkx@d{@{EM_BvBkJ`M_Zt[iIdKuEzE}CxBeCnAqb@hS}QjNahA|aAqiAjcAsR~P}Nr'
        'MeVbSsAnAgk@li@iEnFuDhF_ChE_A|B_DlHe@fA}@jAc@xAm@pHEn@sHxCwCpBcIzG{EtEwQnPaDtCiKnJgAdAmAfA'
        'eHrGmCdCgV|Tu@r@wJdJsK|JsBlBcD~CsTlSgN~MeD|C}FnFuArAqI~HmArA{AxAcC`C{GtGwAtAiOpNgDzCe\\d[gQ'
        '~OYVkAhAiAhAy@z@eLhKmF~EqCjCiNtMkBdBuE`EwBpBiJxIeJvIm@h@oFtEyHtGkA`AuMtKkQxNyYhV}BjBoYbVeP'
        'rMsBfBsBdBmB`B}AzA{CdCsZrVeBvAqVjSm@d@oAdAg[xWeQpNoBbBcBtA}EzDgFbEmNlLuD~CoB`B}JxIsBpCsDbB'
        'cZvVmAhAsBrCcBvB_@ToOzNyPxNqSnPuGlF}KhJw@v@kBjC}BzC{KzNkKdOoCpEmGxM{AvByCHsJ~K_]~d@qD`FW\\P'
        'nAjBlBd@d@h@D`AdBbBzEpGjSnA~B`C~AAj@?t@?x@A`@?r@AfBAlA?l@?n@N`BRvA[xIcHvE}PnLqBpBoBbDq@hCS'
        '`LS|AJvAvN`{Ab@hCl@rB|BzFn@tBbDzNfAdB^xCd@lEh@bF|BzVfCbP'
    ),
    "buchenegg": (
        'oa`fyAcjcgOdDwBnEwB~M}CzHmClGsAfE]fH{AhEeAxI}BhM_CxIoB|H_CrGqDvFcEzZ}Y~DsC~Fo@jPx@~KcElMsD'
        'fTqBpIXnECpC]~B}@rXaPjPoInOqGlI_BrVcFvFs@lOi@zOiAzNUrJuAxXaHfOnFrDsBlG{AvPk@r@tPbB|Yt@fI|C'
        'xUp@zJD|JKtC}@rGq@bC{CfG}C~Di^~\\sCfDaHnPoBpCuCvA{I~ByClAuD`DmA|AyNpUmAxB}A|DsBnHoJff@c@|Ak'
        '@fAq@p@yBv@aAA_A[oAaA{IaKsBmBcAi@wBS{@TiBjB_BjFu@dGWnI?bENpG|@xMl@vE|BbMTbBBzAAtAa@hEg@lBw'
        'CnH{KrWeDzGoDpDsC`AeHVyCf@kDdBwAfA{DzEuBhD_DzG_AtD]|DEvBC|Oi@pGkAzEsD|Kk@rEClFh@`ZKtDQ~Ac@'
        '|AyApC{B|BmCtAiAVkCBiMaAc@Di@`@c@d@Y|@S|B@|@PbA|@nBz@p@de@hXtXbNfAXxACrAm@d@i@~@oB`BmJp@{B'
        '|BeDtGeFvH}CrBi@pFu@lGKxMl@hCa@nIeFhC}@dGM~Kr@pBQh@]hCcDjBgDxDyE|CyC~G_FrAaBjAwBdBoEjAsB`C'
        'cCv@]rCYrFn@hUnGpBX`E?fMaAvMd@zCAtCo@jDeClDsDxBeAt@@l@Xr@x@j@hCArAQtAoAjEgBhDqAzA_BrAyFfCc'
        'Ch@gJhAgC`Acb@d\\cDpDaCdEcCvH{@vEsAbKeArLg@`IHfVIpCo@xGcBlGcAxBiBpCePbR{@vAq@vBGvAFlAN`Ar@|'
        'At@n@~@\\z_@pDxR@~H}@xKsCnE}@jDFzCpA`CpCbB~E\\`DDlBO`Ey@hEaBfEaBpC{T|WsI|MqAlDcAxDoBnKu@vBi@'
        'v@_Ax@_Bl@cDPyAa@{HoEqDiBqCm@_K\\}BCqCa@oKwDeBc@sCJy@`@cBdBm@xAeA~EuApScBjMq@lC{BpGuBhEwApF'
        'g@hDaAvN_@rDiC~P]zEsCj^}BlRcAjEu@`BeAnAsD|BoDp@qBAoVkB_BDy@HiClA?@'
    ),
    "alpine": (
        'gbe{wAiy}eOrJjQdBhCjBvBpC|BbAt@zCrBdBv@|QvD~OzDlKdD|VnKhDzAbF~CtDhCvCjC|CtDfDdFhCxFzQhf@vC'
        'nHhBvCxBrBlUpQrEzEvB~DnApDrLdj@|Ix^BhDsCrTLnEf@fCf@vAtB~CpUpMr]xPtBrA~B~BhBbCzo@zfAbp@~hAp'
        '@nBnArGrCvOv@tBnAfB~AzAzB`A~YxItLnBpEd@dL^hM?pDSfCo@rBgAbBgB|AgCxAaEzAyFtAcH~@oG~@mLTsAfA_'
        'Bd@U`BHpA|ARlA@pAMtAaEjOy@pE[zEBbHRnGh@rG~@|FzCdLvE|JdCxDlCbD~FpExEzBnCx@fDb@fDLxR[jCb@v@j'
        '@f@bAZvAF|Es@lE}@|ByAlC_C|DyFtGmDpC{C|AcCv@wB\\mRXeBPsDnAqM|HwInF{HdE_Bd@eBNaFYwOiD{@Cu@Lq@'
        'b@c@bAOfABxA\\jAn@|@fAh@rK~A`Ct@vB|@zRxKvDvAhFH~\\mDrIEvFTpGh@hF|@~X`IrDr@zCVnC?zBWzBs@jKkHl'
        'Ag@tASxAJbBn@tA`AtNtOfd@|w@bA~CN`BUhCs@~Aw@h@aAPeAM_Ao@gAiAu@qAwI{QiBkC}BsBsCqAkCi@oCKkCPk'
        'F~AcBRgEEgZiDgJeE{Cu@mDe@cCEkFXgBb@sAp@yEjEwY~a@}H|IeDzCkD`C_XpJkHtCmAt@cObU}DbDkDdAmd@vAk'
        'OTa@XWh@YrBB|@d@dB\\^j@PfJu@pBBjBXx^nLfE^xB?fBUlDcApSwMbDoAvn@qCxCc@bCyAbc@_e@nAy@~@O`AA`Cn'
        '@~@v@lj@xv@lX~YbK~LlJ`PfI`QhDjJtc@nqApA|CtBtDbNnSPr@JhBSdBYh@cBp@kASm@_@aGwIu{@mfAgG{F{iAo'
        'r@aU}KsAg@gBW{Dd@{CzB}A`CoAhEwD~U_AdJqAjXCjCNbBbAfDjBxB|Bv@rA?~@SxAiAzKqPhBmB`Ak@pCe@nAJrC'
        'nAvAzAfdAdhBfHjNfEzKxN~g@fMff@t@vEr@zFvNxaBVrF?lIi@lJwMjaAk@xGg@vFqEnz@}@hLq@nBwArAqB\\y@Gy'
        'Au@m@u@kAaCwR{f@aQ_e@{EkLiCmFmFoIyCwDyDyD{I_Ic\\qYoE_CiD[}Bf@cAp@aB|BeArDWnBIjEn@xEr@pBbA|B'
        'v_@bs@zArDjA|EvAxQfGplAD|Jg@vLgKdfAaApHyApH{Kpc@eAbH}AtVuCtOyErQsBbE}D|F{B`EcBrEiOjh@cBpE_'
        'AfBu@z@gCdAiBTuHF}D`@iA^iDbCqCnD}@lBm@pBaFnYiH|[gA~Gq@dNY`^gAjX{Gvp@aGhu@[|Dc@nQmMxxAr@tVQ'
        'tDgH|x@ChHl@vNE|EMtAe@vBgLnb@m@rCaAtHY~DKfF@pHlAfV@tBoBxY}AlPy@pFgCpJgBtD{IdLeG`J_EnIsArDa'
        'N~c@eFvPqQnm@cCnHkBpFiChG}LbVed@z~@mBjFm@dCy@hFW|CQtFTpJXtDzEjb@r@hF~ApHx@hCjAhC|OzXrFvHdD'
        'pDrF~EjK~GnMhHhVbMjZfPt}@`g@pDrDjC~FhJx]lKpd@xX~bAxBdKlHrj@dCtNfOrj@rChNzp@lgE`Hb^tC|LhJd]'
        'jk@nsBtK`d@xBjLr@bGhA`WjC~bAnAdXv@lJnC`UzSxwAxBpRh@tOfBddAGpIUhCgThnA}[hpB{@~HCbBV`EXzA`@r'
        'A|DtIrKtTrC~GfTzk@`AtB~BlDdAfA`ErCz[nPxArArMpOzEvEzDxCbBz@``@xNtDnBzEvFjPvU`XfWpKzNnFdFhEz'
        'BbErAv`@pKfD~A|AfAnAjAxB|CfBfEbAbDpJl`@`ChHjCfEhDjDjFbCbFf@lBMlDk@lj@aQjB]pDC`DjAbDjDt]bf@'
        '`ClBvCl@lAEpCiAjDuCtOoObBm@|AVvDhDrVd]hAfB`C`FrCjIlAhCvK|Jf@hBArBYz@aAp@m@DyAc@c@m@sFuMmDk'
        'HiGeHwFqE{BmAcBMq@H{A~@m@fAWtAKbELpAl@fBbAlA`Aj@zMrFz@l@~AlB|B~EzNla@`CxDjCxBbEdCjIzDdFjAj'
        'CEzAKhJ}AjCQlBXbA`@zB~AhHpIpHpKbO~XpAbBlAtAlItH`HvHjD~FfHfOvb@zy@l[ln@nKjSvFjK|FrHtRlRvBfC'
        'nBlExAtEnJ`a@x@tCjBfEbBpBj[zXjDxEhExJnEbNpKla@|BpLhLrz@lBdL~BbHvPtc@nBfEzAxBrYzTdFvEbAbAtB'
        'xBrDbEt@fA'
    ),
}


if __name__ == "__main__":
    main()
