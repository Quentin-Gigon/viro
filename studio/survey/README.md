# Surveyed landscapes

The landscapes of Lake Geneva, Lake Biel, the Chasseral, the Grosse Scheidegg, the Tremola and Lanzarote are built from survey data. The ground, the houses, the trees and the walls beside the road stand where they stand in reality. `studio/landscapes.mjs` says which course has one. Without its files a course falls back to the drawn scenery.

Zürich, Buchenegg and the Furka Pass still use the older landscapes in [`studio/field`](../field/BUILDINGS.md).

The landscapes of the courses are too large for git. `python3 tools/landscapes.py` fetches them into the folders here.

## What is measured, and what is not

| | Measured | Made up |
| --- | --- | --- |
| Ground | Height of every half metre near the road (every 2 m on Lanzarote, corrected at roads and walls), colour from the aerial photo | The grain of grass, rock and gravel close up, single flowers and blades |
| Road | Both edges, colour, lines, cycle lanes, slope across, shade on it | Cracks and joints |
| Kerbs, pavements, walls, steps, railings | Cadastral survey (Bern, Ticino, Uri), elsewhere from the shape of the ground and the aerial photo | How a kerb stone or a railing looks |
| Houses | Walls and roofs with their shape and height, colour of the roof, year, storeys and use, shops and restaurants | Windows, doors, shutters, balconies, colour of the walls, what is written above a shop |
| Trees | Place, height, width and colour of each | Which kind it is, beyond conifer, broadleaf or palm, and every single bough |
| Vineyards | Rows, their direction and height | Posts, wires and leaves |
| Lanzarote | Walls round the vines, fields, palms and what they are planted with | Depth of the pits, height of plants, palms and the low walls beside a drop, single stones |
| Water | Shores and level, colour near the shore, the way a stream runs, with its stones and white water | Waves, and how the foam moves |

Cars and people are left out. So are boats.

## Files

| File | What it holds |
| --- | --- |
| `view.mjs` | Puts everything together. It is the only module the app opens. |
| `land.mjs`, `ground.mjs`, `squares.mjs` | Squares of land of 1, 4, 16 and 64 km, loaded as the rider moves, and how the ground looks |
| `road.mjs`, `things.mjs` | The road with its lines, and what stands beside it |
| `lane.mjs` | Where on the road one rides: in the cycle lane, or a metre from the right edge |
| `houses.mjs`, `walls.mjs`, `stones.mjs`, `lava.mjs` | Houses, dry walls, boulders, loose blocks of lava |
| `trees.mjs`, `vines.mjs`, `grass.mjs` | Plants |
| `light.mjs`, `shadow.mjs`, `matter.mjs` | Sun, sky, air and water, shadows near the rider, close-up surfaces |
| `sky.bin`, `matter.bin` | The sky and the close-up surfaces, from Poly Haven |
| `plants.bin`, `island.bin` | Trees and bushes, and the plants of Lanzarote |
| `<course>/course.json` | The list of squares, the sun, and the point the map is measured from |
| `<course>/road.bin`, `things.bin` | The road, and what stands beside it |
| `<course>/<level>-<east>-<north>.bin` | One square of land. East and north count in sides of the square, in the national grid. |
| [`../art/map-<course>.webp`](../art) | The course from above, for the map in the app. Zürich, Buchenegg and the Furka Pass have one too. |

A `.bin` file starts with `VSQ1`, the length of a JSON header and the header. Blocks follow: gzipped numbers, or AVIF pictures. [`tools/survey/pack.py`](../../tools/survey/pack.py) writes them and `squares.mjs` reads them. Pictures sit inside the `.bin` files, so the server needs no new file types.

Every half metre of ground near the road has a number that says what it is: meadow, rock, gravel, vines, water and so on (`kinds.py`). Eight of the numbers mean running water, one for each direction it runs in. The renderer draws grass, stones or waves by it, and takes the colour from the photo.

Colours are linear light. White paper on level ground in the sun is 1. The sun stands 48° high on every course, at an azimuth that suits the direction of the ride. Its shadows are worked out for the whole course when it is built. Near the rider a shadow map adds the shadows of single trees and houses.

## Build one

Building needs Python 3.13, the packages below, several gigabytes of downloads for each course, and one to two hours. The app needs none of this.

```sh
python3.13 -m venv ~/.venvs/survey
~/.venvs/survey/bin/pip install numpy scipy numba shapely pyproj rasterio pyogrio requests pillow opencv-python-headless \
  scikit-image laspy lazrs osmium pmtiles meshoptimizer
~/.venvs/survey/bin/python tools/survey/build.py --cache ~/.cache/viro-survey --course tremola --jobs 4
```

`--only road,things,1` limits a run to some steps, `--squares 2688-1153` to some squares, and `--missing` goes on with a run that was stopped. Each worker needs 1 to 1.5 GB of memory.

How the road is measured: `road.py` finds both edges in the aerial photo, where the colour changes and where the ground stops being smooth. No asphalt climbs a bank, so the heights limit how wide it can be. `surface.py` straightens the photo along the road, takes the cars out, and reads the lines. The heights alone cannot tell a wall from a cut in rock. So a step beside the road becomes a wall only where a map or the cadastral survey has one, beside a house, or in a vineyard. Otherwise it stays rock or a bank (`things.py`).

Tables at the top of `build.py` hold what a person had to decide after looking at the photo:

- `SUMMER`: courses whose newest photo was taken before the leaves were out, the Chasseral and Lake Biel. That photo still measures the road, but the land takes its colours from the summer photo before it.
- `BESIDE`: a stretch of the Chasseral where the mapped line lies up to 11 m beside the road. There the axis of swissTLM3D takes its place.
- `SHIFTED`: moves the mapped line sideways, by metres read from the photo. Two places on Lanzarote need it.
- `ROUND`: a roundabout on Lanzarote that is newer than the mapped line, and the way round it.
- `HELD`: six places in the villages of Lanzarote where palms and planted kerbs hide the edges, with the edges read from the photo.

Edges on Lanzarote also come and go gently (`steady` in `road.py`), so that parked cars and slip lanes do not make them jump. To check a course in Switzerland, compare the measured road with the axis of swissTLM3D: they are 0.2 to 0.4 m apart for half of the way, and more than 2 m only where the lanes of a road split.

`maps.py` makes the course maps from the same photos and heights. Run it again when the line of a course changes:

```sh
~/.venvs/survey/bin/python tools/survey/maps.py --cache ~/.cache/viro-survey tremola
```

The map extracts of OpenStreetMap come from `tools/survey/osm.py`, the surfaces from `tools/survey/matter.py`, the sky from `tools/survey/sky.py`, trees and bushes from `tools/survey/plants.py`, and the plants of Lanzarote from `tools/survey/desert.py`. Each file says at its top what it needs.

A new course in Switzerland needs its road line in `ROADS` (`tools/build_routes.py`), an entry in `SURVEYS` (`studio/landscapes.mjs`) and, if the sun should stand elsewhere, one in `SUN` (`tools/survey/build.py`).

## Sources

Where a source asks for a credit, it is in [`credits.txt`](../credits.txt) and on the ride screen.

- **swisstopo**, under its [terms for free geodata](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices): terrain model (swissALTI3D), surface model (swissSURFACE3D Raster), aerial photos (SWISSIMAGE), landscape model (swissTLM3D), houses (swissBUILDINGS3D) and height of the woods. France beyond Lake Geneva comes from the IGN, under the [Etalab licence 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/).
- **Cadastral survey** of the cantons of Bern, Ticino and Uri, from [geodienste.ch](https://www.geodienste.ch/services/av). Vaud and Neuchâtel release theirs only on request, so there the edges of pavements come from the photo and the shape of the ground.
- **Federal register of buildings and dwellings** of the Federal Statistical Office: year, storeys and use of a house.
- **OpenStreetMap** contributors, under the [ODbL](https://opendatacommons.org/licenses/odbl/1-0/): road classes and surfaces, vineyards, shops, benches, signs, railings.
- **Gobierno de Canarias**: aerial photo, palm map and crop map under CC BY 4.0, topographic base map and infrared photo under CC BY 3.0. Heights from Spain’s national plan, with the sentence it asks for in [SOURCES.md](../routes/SOURCES.md).
- **Poly Haven**, CC0: sky, surfaces, and the scanned plants from which trees and shrubs are put together. The shrubs on Lanzarote are plants of southern Africa that look like the ones on the island.
