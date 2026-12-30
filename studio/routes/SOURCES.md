# Course data

These are virtual rides built from public road geometry and modelled ground heights. They do not provide turn-by-turn directions, live road access or seasonal pass information.

| File | Course | Distance | Ascent | First / last elevation | Sample grades |
| --- | --- | ---: | ---: | ---: | ---: |
| [zurich.json](zurich.json) | Bürkliplatz to Küsnacht and back via Zollikon | 12,917.8 m | 36 m | 407.9 / 407.9 m | −3.44% to 5.83% |
| [buchenegg.json](buchenegg.json) | Adliswil to Buchenegg via Waldistrasse and Bucheneggstrasse, one way | 3,846.1 m | 290 m | 497.0 / 785.8 m | −1.99% to 11.89% |
| [alpine.json](alpine.json) | Realp to the Furka Pass from the east, one way | 12,308.1 m | 890 m | 1,538.9 / 2,428.7 m | −0.44% to 10.39% |
| [leman.json](leman.json) | Château de Chillon to Ouchy in Lausanne by the lake road, one way | 28,859.4 m | 185 m | 382.3 / 377.5 m | −8.28% to 5.91% |
| [bielersee.json](bielersee.json) | Around Lake Biel by La Neuveville, Erlach and Täuffelen | 40,892.1 m | 223 m | 433.7 / 433.7 m | −6.82% to 7.67% |
| [chasseral.json](chasseral.json) | La Neuveville to Hôtel Chasseral by Lignières and Nods, one way | 18,505.2 m | 1,119 m | 445.4 / 1,548.2 m | −4.64% to 13.22% |
| [scheidegg.json](scheidegg.json) | Meiringen to Grosse Scheidegg by Rosenlaui, one way | 17,827.5 m | 1,374 m | 594.2 / 1,962.4 m | −2.43% to 17.43% |
| [tremola.json](tremola.json) | Airolo to the Gotthard Pass on the old Tremola road, one way | 12,422.4 m | 936 m | 1,157.7 / 2,093.5 m | −0.11% to 13.26% |
| [lanzarote.json](lanzarote.json) | Around Lanzarote by Timanfaya, Famara, Haría and La Geria | 175,244.8 m | 2,480 m | 5.8 / 5.8 m | −16.17% to 12.69% |

Zürich turns on Seestrasse in Küsnacht at 6,427.7 m. The return uses some different streets and includes a short rise in Zollikon. Lake Biel and Lanzarote are loops. The files of the one-way courses end at the top or in Ouchy, without the way back.

Each point holds `[distanceMetres, altitudeMetres, latitude, longitude]`. Use the first value for progress and grade. It measures cumulative horizontal distance along the full road line. Joining only the exported coordinates cuts corners on hairpins. Coordinates are WGS84 decimal degrees. Heights are metres above sea level, in Switzerland in the LN02 datum. Ascent sums positive height differences, and sample grade is 100 times height change divided by distance change.

Each course rides through a landscape built from survey data: see [the newer ones](../survey/README.md) and [the first three](../field/BUILDINGS.md). Where a landscape cannot be loaded, the course gets drawn scenery instead. `scenery` names the one that suits it, and `land` lists what lies beside the road, as `[from, to]` in metres: vineyards (`vines`), villages (`town`), woods, lava, sand, and the sea on the left or right (`seaLeft`, `seaRight`). `cobbles` is the road itself. The drawing follows that. Its bends, houses and mountains are made up.

## Credits and reuse

**Roads © OpenStreetMap contributors (ODbL 1.0) via BRouter · Elevation ©swisstopo (swissALTI3D)**

On Lanzarote: **Roads and land © OpenStreetMap contributors (ODbL 1.0) via BRouter and OpenFreeMap · Elevation: Obra derivada de MDT05-cob1 2008-2015 CC-BY 4.0 scne.es**

The landscapes add more sources, listed in [credits.txt](../credits.txt). What their files take from OpenStreetMap, such as shops, benches and vineyards, is under the ODbL too.

Keep the credits visible with the routes and retain these notices when distributing the data. Link the OpenStreetMap credit to [openstreetmap.org/copyright](https://www.openstreetmap.org/copyright). The OpenStreetMap-derived route database and archived road geometry are available under the [Open Data Commons Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The repository's MIT software licence does not replace the data licences.

The Federal Office of Topography swisstopo permits use, processing, redistribution and commercial use under its [terms for free geodata and geoservices](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices). Source attribution is mandatory. The elevation credit above uses the accepted form `©swisstopo`. Spain’s national mapping agency offers MDT05 under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), and its [terms of use](https://www.ign.es/resources/licencia/Condiciones_licenciaUso_IGN.pdf) ask derived works for exactly the sentence above.

## Inputs

[BRouter](https://brouter.de/brouter/) returned these OpenStreetMap lines with the `fastbike` profile, alternative 0 and creator `BRouter-1.7.11-beta`, the first three on 13 December 2026 and the others on 29 December 2026. The links repeat the original requests. Live routing can change. The retrieval date does not establish the exact OpenStreetMap snapshot date.

| Request | Original vertices | Router length |
| --- | ---: | ---: |
| [Zürich](https://brouter.de/brouter?lonlats=8.540844,47.366231%7C8.557703,47.354397%7C8.567674,47.339993%7C8.579116,47.31934%7C8.567674,47.339993%7C8.540844,47.366231&profile=fastbike&alternativeidx=0&format=geojson) | 535 | 12,913 m |
| [Buchenegg](https://brouter.de/brouter?lonlats=8.521906,47.30116%7C8.524406,47.294364%7C8.507806,47.296143&profile=fastbike&alternativeidx=0&format=geojson) | 278 | 3,841 m |
| [Furka](https://brouter.de/brouter?lonlats=8.502693,46.59922%7C8.415037,46.572578&profile=fastbike&alternativeidx=0&format=geojson) | 574 | 12,311 m |
| [Lake Geneva](https://brouter.de/brouter?lonlats=6.92876,46.41405%7C6.91484,46.43018%7C6.9099,46.43484%7C6.842356,46.460293%7C6.7989365,46.4726356%7C6.728384,46.488152%7C6.686732,46.503516%7C6.6279,46.5074&profile=fastbike&alternativeidx=0&format=geojson) | 1,129 | 28,850 m |
| [Lake Biel](https://brouter.de/brouter?lonlats=7.23908,47.13802%7C7.156275,47.094665%7C7.095443,47.0639115%7C7.096957,47.044552%7C7.2005,47.0675%7C7.23908,47.13802&nogos=7.06445,47.0506,60&profile=fastbike&alternativeidx=0&format=geojson) | 1,223 | 40,881 m |
| [Chasseral](https://brouter.de/brouter?lonlats=7.096147,47.065081%7C7.080754,47.113749%7C7.032299,47.119423%7C7.045394,47.127051&profile=fastbike&alternativeidx=0&format=geojson) | 630 | 18,505 m |
| [Grosse Scheidegg](https://brouter.de/brouter?lonlats=8.18308,46.72866%7C8.1552,46.6797%7C8.10186,46.65597&profile=fastbike&alternativeidx=0&format=geojson) | 1,089 | 17,828 m |
| [Gotthard Tremola](https://brouter.de/brouter?lonlats=8.6095,46.5285%7C8.5700,46.5480%7C8.56794,46.55539&profile=fastbike&alternativeidx=0&format=geojson) | 784 | 12,422 m |

`nogos` keeps the Lake Biel line on the through road near Le Landeron. Lake Geneva and Lake Biel run with the water on the left, as in the drawn scenery.

### Lanzarote

The course is the bike leg of the island’s Ironman triathlon, as a printed map shows it on page 24 of a [brochure of 2020](https://www.clublasanta.com/app/webroot/uploads/app/pdf/global/bc-bikemaps-brochure-2020.pdf). Viro has nothing to do with the race, and the organisers change the course from time to time. That map gives 180.2 km and 2,551 m of climbing, 5 km and 71 m more than measured here. It only served to name the roads and their order. The line is OpenStreetMap’s, put together from these requests of 29 December 2026:

| Stretch | Request |
| --- | --- |
| The seafront of Puerto del Carmen, ridden the other way | [car-fast](https://brouter.de/brouter?lonlats=-13.6172,28.9385%7C-13.6400,28.9240%7C-13.6610,28.9205&profile=car-fast&alternativeidx=0&format=geojson) |
| Back past the start, then by Puerto Calero to Uga and Yaiza | [car-fast](https://brouter.de/brouter?lonlats=-13.6610,28.9205%7C-13.6400,28.9240%7C-13.6172,28.9385%7C-13.677549,28.928809%7C-13.7030,28.9215%7C-13.7058,28.9435%7C-13.759217,28.957558&profile=car-fast&alternativeidx=0&format=geojson) |
| Yaiza to Teguise by Timanfaya, Tinajo, La Santa and Famara | [car-fast](https://brouter.de/brouter?lonlats=-13.7583,28.9630%7C-13.6878,29.0430%7C-13.6765,29.0667%7C-13.6657,29.1077%7C-13.6224,29.0993%7C-13.564036,29.116773%7C-13.584113,29.045015%7C-13.559275,29.057498&profile=car-fast&alternativeidx=0&format=geojson) |
| Teguise to Arrieta by Haría | [car-fast](https://brouter.de/brouter?lonlats=-13.559275,29.057498%7C-13.5231,29.0840%7C-13.506201,29.135285%7C-13.488314,29.192582%7C-13.481182,29.213588%7C-13.47807,29.196109%7C-13.46255,29.136119&profile=car-fast&alternativeidx=0&format=geojson) |
| Arrieta to Puerto del Carmen by Tahíche, Mozaga and La Geria | [car-fast](https://brouter.de/brouter?lonlats=-13.46255,29.136119%7C-13.545962,29.013982%7C-13.559945,29.037545%7C-13.591534,29.039337%7C-13.614773,29.015213%7C-13.691676,28.980408%7C-13.69004,28.973104%7C-13.664095,28.954734%7C-13.677549,28.928809%7C-13.6610,28.9205&profile=car-fast&alternativeidx=0&format=geojson) |
| Down to the seafront, for the finish | [car-fast](https://brouter.de/brouter?lonlats=-13.677549,28.928809%7C-13.66695,28.92243&profile=car-fast&alternativeidx=0&format=geojson) |

The pieces are joined where they meet, without the router’s short spurs and extra turns of a roundabout. Where it left the course, for example because of a short one-way piece, the line follows OpenStreetMap’s numbered roads by the shortest way: the LZ-2, LZ-704 and LZ-703 by El Golfo and Los Hervideros, the LZ-67 towards Timanfaya, the LZ-201, LZ-202 and LZ-203 round the Mirador del Río, and the roundabout at Tahíche. From the LZ-2 at Tías down to the LZ-40 it uses the `fastbike` profile.

### Road lines and heights

The [builder](../../tools/build_routes.py) stores the exact longitude and latitude vertices from each GeoJSON LineString as a compact polyline6 snapshot, encoded latitude first. It discards BRouter's elevation field. The Swiss federal [location search](https://api3.geo.admin.ch/rest/services/api/SearchServer?type=locations&searchText=Furkapass&sr=4326) and [OpenStreetMap](https://www.openstreetmap.org/) supplied place and road name checks.

Elevations come from the full [swissALTI3D](https://www.swisstopo.admin.ch/en/height-model-swissalti3d) digital terrain model from the [swisstopo STAC catalogue](https://data.geo.admin.ch/api/stac/v1/collections/ch.swisstopo.swissalti3d). The builder pins the edition and SHA-256 of each 1 km² tile using the catalogue's `file:checksum`. These are 2 m XYZ grids in LV95 / LN02 (EPSG:2056 / EPSG:5728). Zürich and Buchenegg use 2026 editions, Furka 2022 and 2024, and the other courses 2021, 2022 and 2025. Each edition year refers to a catalogue item. The underlying surveys may have different dates.

Lanzarote uses [MDT05](https://centrodedescargas.cnig.es/CentroDescargas/mdt05), Spain’s terrain model with 5 m cells, from surveys between 2008 and 2015. The builder reads 102 squares of 2 km from the [coverage service](https://servicios.idee.es/wcs-inspire/mdt?service=WCS&request=GetCapabilities) in REGCAN95 / UTM zone 28N (EPSG:4083), and pins the SHA-256 of each.

Vineyards, villages and woods come from swisstopo's [base map tiles](https://docs.geo.admin.ch/visualize-data/vector-tiles.html) (`ch.swisstopo.base.vt`), read on 29 December 2026 and under the same terms as the heights. Every 10 m, [land_use.py](../../tools/land_use.py) looks up to 45 m to the land side of a lake road, and to both sides of any other. Vineyards and woods count when they cover enough of that strip, villages when several houses stand in it. Stretches under 150 m go to their longer neighbour. The tiles have no fixed edition, so the result is kept as `LAND` in the builder. The cobbles on the Tremola are the stretch with `surface=sett` in OpenStreetMap.

On Lanzarote all of it comes from OpenStreetMap, in [OpenFreeMap](https://openfreemap.org/)’s tiles of 27 December 2026. Lava is the protected land of Timanfaya, Los Volcanes and La Corona, because the map hardly shows the lava itself. The sea counts when it lies within 250 m of the road.

The course maps in the app (`studio/art/map-*.webp`) lie on aerial photos: [SWISSIMAGE](https://www.swisstopo.admin.ch/en/orthoimage-swissimage-10) in Switzerland, the IGN’s BD ORTHO in France beside Lake Geneva, and the 2024 photo of the Gobierno de Canarias on Lanzarote. Slopes are shaded with the same height models. [maps.py](../../tools/survey/maps.py) makes them.

## Rebuild and check

Run these from the repository root. The first command validates the packaged JSON with just Python 3.9 or later. Rebuilding was tested with Python 3.13 and pyproj 3.8.0.

```sh
python3 tools/build_routes.py --check

python3.13 -m venv /tmp/swiss-route-venv
/tmp/swiss-route-venv/bin/python -m pip install pyproj==3.8.0
/tmp/swiss-route-venv/bin/python tools/build_routes.py
```

Rebuilding fetches about 164 MB of Swiss archives and 124 MB of Spanish squares once, and verifies each. The default cache is `~/.cache/golden-hour-ride/swissalti3d`. Pass `--cache DIR` to use another location. A populated cache supports an offline rebuild. No build dependencies, routing service, elevation service or API keys are needed during a ride.

The steps below are the same for every course.

1. Sum WGS84 geodesic distances between successive original vertices before resampling. The resulting lengths differ slightly from the router's rounded lengths.
2. Project the line to the national grid and bilinearly sample the terrain about every 2 m. The terrain can follow water or a ravine beneath a road, or the slope beside one. `GAPS` in the builder lists these stretches, such as the Quaibrücke at 120–256 m from each end of the Zürich course. Interpolate between the intact road at both ends of each. On the Chasseral this also covers 10,470–10,764 m, where OpenStreetMap draws the road up to 14 m beside the surveyed one, and above Haría 103,440–103,574 m, where the Spanish model has pits beside the road. These offsets belong to the archived lines. Review them before replacing the geometry.
3. Apply a five-sample median and two centred 21-sample means, with reflected slopes at the ends to preserve start and finish heights. This reduces noise without clipping grades. The terrain model cannot resolve every road feature. Stored centimetres reduce grade rounding and do not imply survey-grade road elevations.
4. Preserve sharp bends and the turnaround, then space samples about 18 m apart, or 30 m on Lanzarote. Round distance to 0.1 m, height to 0.01 m and coordinates to six decimal places.

Validation covers metadata and finite values, endpoints, the exact turnaround, strictly increasing spacing, geographic continuity, distance against BRouter, ascent, grade and changes between adjacent grades. The builder also checks against the [federal height service](https://api3.geo.admin.ch/rest/services/height?easting=2674852.333&northing=1158386.530&sr=2056) values recorded at three places on each course on 13 and 29 December 2026. All agreed with the smoothed profiles to within 0.25 m. This checks the sampling method using the same underlying terrain data. On Lanzarote it uses Spain’s newer 2 m model instead, from the [elevation map service](https://servicios.idee.es/wms-inspire/mdt?service=WMS&request=GetCapabilities). Seven places agreed to within 0.6 m.

The exported steps span 15.0–22.4 m, and 25.3–40.1 m on Lanzarote. The full road distances differ from BRouter by less than 0.14%. The sums of straight-line distances between exported points are within 1% of the full distances, and within 1.6% on the hairpins of the Tremola. Rebuilding the first three courses for the newer ones gave byte-identical JSON.
