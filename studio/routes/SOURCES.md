# Swiss ride data

These are virtual rides built from public road geometry and modelled ground heights. They do not provide turn-by-turn directions, live road access or seasonal pass information.

| File | Course | Distance | Ascent | First / last elevation | Sample grades |
| --- | --- | ---: | ---: | ---: | ---: |
| [zurich.json](zurich.json) | Bürkliplatz to Küsnacht and back via Zollikon | 12,917.8 m | 36 m | 407.9 / 407.9 m | −3.44% to 5.83% |
| [buchenegg.json](buchenegg.json) | Adliswil to Buchenegg via Waldistrasse and Bucheneggstrasse, one way | 3,846.1 m | 290 m | 497.0 / 785.8 m | −1.99% to 11.89% |
| [alpine.json](alpine.json) | Realp to the Furka Pass from the east, one way | 12,308.1 m | 890 m | 1,538.9 / 2,428.7 m | −0.44% to 10.39% |

Zürich turns on Seestrasse in Küsnacht at 6,427.7 m. The return uses some different streets and includes a short rise in Zollikon. The two climbs end at the passes. Neither includes a descent back to the start.

Each point holds `[distanceMetres, altitudeMetres, latitude, longitude]`. Use the first value for progress and grade. It measures cumulative horizontal distance along the full road line. Joining only the exported coordinates cuts corners on hairpins. Coordinates are WGS84 decimal degrees. Heights are metres above sea level in the Swiss LN02 datum. Ascent sums positive height differences, and sample grade is 100 times height change divided by distance change.

## Credits and reuse

**Roads © OpenStreetMap contributors (ODbL 1.0) via BRouter · Elevation ©swisstopo (swissALTI3D)**

Keep the credits visible with the routes and retain these notices when distributing the data. Link the OpenStreetMap credit to [openstreetmap.org/copyright](https://www.openstreetmap.org/copyright). The OpenStreetMap-derived route database and archived road geometry are available under the [Open Data Commons Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The repository's MIT software licence does not replace the data licences.

The Federal Office of Topography swisstopo permits use, processing, redistribution and commercial use under its [terms for free geodata and geoservices](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices). Source attribution is mandatory. The elevation credit above uses the accepted form `©swisstopo`.

## Inputs retrieved on 13 December 2026

[BRouter](https://brouter.de/brouter/) returned these OpenStreetMap lines with the `fastbike` profile, alternative 0 and creator `BRouter-1.7.11-beta`. The links repeat the original requests. Live routing can change. The retrieval date does not establish the exact OpenStreetMap snapshot date.

| Request | Original vertices | Router length |
| --- | ---: | ---: |
| [Zürich](https://brouter.de/brouter?lonlats=8.540844,47.366231%7C8.557703,47.354397%7C8.567674,47.339993%7C8.579116,47.31934%7C8.567674,47.339993%7C8.540844,47.366231&profile=fastbike&alternativeidx=0&format=geojson) | 535 | 12,913 m |
| [Buchenegg](https://brouter.de/brouter?lonlats=8.521906,47.30116%7C8.524406,47.294364%7C8.507806,47.296143&profile=fastbike&alternativeidx=0&format=geojson) | 278 | 3,841 m |
| [Furka](https://brouter.de/brouter?lonlats=8.502693,46.59922%7C8.415037,46.572578&profile=fastbike&alternativeidx=0&format=geojson) | 574 | 12,311 m |

The [builder](../../tools/build_swiss_routes.py) stores the exact longitude and latitude vertices from each GeoJSON LineString as a compact polyline6 snapshot, encoded latitude first. It discards BRouter's elevation field. The Swiss federal [location search](https://api3.geo.admin.ch/rest/services/api/SearchServer?type=locations&searchText=Furkapass&sr=4326) and [OpenStreetMap](https://www.openstreetmap.org/) supplied place and road name checks.

Elevations come from the full [swissALTI3D](https://www.swisstopo.admin.ch/en/height-model-swissalti3d) digital terrain model from the [swisstopo STAC catalogue](https://data.geo.admin.ch/api/stac/v1/collections/ch.swisstopo.swissalti3d). The builder pins the edition and SHA-256 of each 1 km² tile using the catalogue's `file:checksum`. These are 2 m XYZ grids in LV95 / LN02 (EPSG:2056 / EPSG:5728). Zürich and Buchenegg use 2026 editions. Furka uses 2022 and 2024 editions. Each edition year refers to a catalogue item. The underlying surveys may have different dates.

## Rebuild and check

Run these from the repository root. The first command validates the packaged JSON with just Python 3.9 or later. Rebuilding was tested with Python 3.13 and pyproj 3.8.0.

```sh
python3 tools/build_swiss_routes.py --check

python3.13 -m venv /tmp/swiss-route-venv
/tmp/swiss-route-venv/bin/python -m pip install pyproj==3.8.0
/tmp/swiss-route-venv/bin/python tools/build_swiss_routes.py
```

Rebuilding fetches about 29 MB across 25 verified archives once. The default cache is `~/.cache/golden-hour-ride/swissalti3d`. Pass `--cache DIR` to use another location. A populated cache supports an offline rebuild. No build dependencies, routing service, elevation service or API keys are needed during a ride.

1. Sum WGS84 geodesic distances between successive original vertices before resampling. The resulting lengths differ slightly from the router's rounded lengths.
2. Project the line to LV95 and bilinearly sample the terrain about every 2 m. The terrain can follow water or a ravine beneath a road. Interpolate between the two road approaches to the Quaibrücke at 120–256 m from each end. Apply the same correction to isolated terrain dips on Furka at 1,144–1,156, 7,506–7,522, 7,594–7,604, 9,716–9,736 and 11,232–11,246 m from Realp. These offsets belong to the archived lines. Review them before replacing the geometry.
3. Apply a five-sample median and two centred 21-sample means, with reflected slopes at the ends to preserve start and finish heights. This reduces noise without clipping grades. The terrain model cannot resolve every road feature. Stored centimetres reduce grade rounding and do not imply survey-grade road elevations.
4. Preserve sharp bends and the turnaround, then space samples about 18 m apart. Round distance to 0.1 m, height to 0.01 m and coordinates to six decimal places.

Validation covers metadata and finite values, endpoints, the exact turnaround, strictly increasing spacing, geographic continuity, distance against BRouter, ascent, grade and changes between adjacent grades. The builder also checks against the [federal height service](https://api3.geo.admin.ch/rest/services/height?easting=2674852.333&northing=1158386.530&sr=2056) values recorded at eight distinct locations on 13 December 2026. All eight agreed with the smoothed profiles to within 0.15 m. This checks the sampling method using the same underlying terrain data.

The exported steps span 17.0–21.4 m. The full road distances differ from BRouter by less than 0.14%, and the sums of straight-line distances between exported points are within 0.7% of the full distances. A fresh download and rebuild produced byte-identical JSON for all three courses.
