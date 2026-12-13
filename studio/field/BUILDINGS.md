# Surveyed buildings along the Swiss courses

**Building geometry and aerial imagery ©swisstopo (swissBUILDINGS3D 3.0 Beta, SWISSIMAGE).**

These local models show structures along the frozen rides. A record represents a CityGML building object. Attached parts can be separate records. The counts describe this extract and do not measure the number of homes.

| Course | Maximum distance from road line | Objects | Source triangles after rounding | File bytes |
| --- | ---: | ---: | ---: | ---: |
| [Furka Pass](alpine/buildings.bin) | 500 m | 248 | 10,577 | 89,311 |
| [Buchenegg](buchenegg/buildings.bin) | 500 m | 520 | 36,598 | 292,190 |
| [Zürich Lakefront](zurich/buildings.bin) | 150 m | 1,667 | 219,139 | 1,689,679 |

## Sources and reuse

The Federal Office of Topography swisstopo permits processing, distribution and commercial use under its [terms for free geodata and geoservices](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices). Source attribution is mandatory. Keep the credit above with the data and include **©swisstopo** in displayed and distributed work. These terms apply separately from the repository's MIT software licence.

* [swissBUILDINGS3D 3.0 Beta](https://data.geo.admin.ch/api/stac/v1/collections/ch.swisstopo.swissbuildings3d_3_0), 2025 edition, tiled CityGML 2.0. The [builder](../../tools/build_course_buildings.py) lists all 13 tile IDs and pins the SHA-256 digests published by swisstopo. Coordinates use LV95 east and north (EPSG 2056) and LN02 elevation (EPSG 5728), in metres.
* [SWISSIMAGE Background](https://data.geo.admin.ch/api/stac/v1/collections/ch.swisstopo.swissimage/items/swissimage) supplied the roof colour estimates. The [field input lock](../../tools/field_inputs.json) records the 0.5 m Web Mercator PMTiles archive and its catalogue checksum. Only Swiss imagery contributes to these three courses.
* The selection corridor follows [the archived BRouter lines](../routes/SOURCES.md), road geometry © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The building files contain the selected Swiss geometry and colour estimates. They store no road coordinates.

Inputs were checked on 13 December 2026. A catalogue edition or publication date can differ from the date of fieldwork or photography.

## Coverage and interpretation

The builder projects the full archived lines with pyproj and selects whole objects by the distance to a projected roof or wall triangle ring. Zürich uses a narrower corridor to bound the dense city model. The Furka corridor just reaches sheet 1251-11 south of the summit. The [available 2020 geodatabase](https://data.geo.admin.ch/api/stac/v1/collections/ch.swisstopo.swissbuildings3d_3_0/items/swissbuildings3d_3_0_2020_1251-11) has no building surfaces within 500 m of the line. Its northernmost geometry ends at N 1,157,877.21 m, over 509 m south of the line's southernmost point.

The extract uses the labelled LoD2 roof, wall and ground surfaces once. The alternative solid representation would duplicate the shell and lose roof overhangs. Ground surfaces capture footprints, including courtyards and raised undersides. Foundations can extend below the visible terrain. The renderer preserves the source elevations, even on slopes. It samples the displayed terrain for shading and façade details. Differences between the building model, road alignment, photography and simplified terrain can expose a foundation, bury part of a wall or place a road edge against a building.

* The extract omits roof-only structures without measured supporting geometry, unlabelled solids and underground objects. Other infrastructure appears only where included in the building model. Empty areas stay empty.
* At approximately 2,675–2,692 m on Zürich, the rider camera crosses the model with ID `ID_0FEBF3BE-D823-4634-976F-18DF4D901556`. This one conflicting building is omitted. The elevated span near Tiefenbrunnen, `ID_934F628F-A852-4DA9-B04E-7040F90D5584`, retains its measured underside about 4.25 m above the rider's eyes on the return. The source models a support at one end. The renderer adds no piers.
* One median RGB sample per object comes from 63 points distributed by projected roof area at the best available image level in the shared field cache. Orthophoto displacement, foliage and cast shadows can affect the estimate. Roof colours are moderated for scene lighting. A roof's precise covering, the façade finishes, storey layout, openings, shutters, vents, trim and local shading are illustrative. A stable byte derived from the object ID varies those finishes.
* At full quality the renderer adds a narrow fascia along the outside edges of measured roof triangles. Mobile mode skips the fascia and uses a shorter viewing distance. Both modes batch nearby objects by grid cell, cull cells by distance and camera frustum, and release distant geometry. There is no online lookup or synthetic building fallback.

## Rebuild and verify

From the repository root, the first two commands check the installed files and the renderer offline. Rebuilding was tested with Python 3.13. The build streams the compressed CityGML archives, about 542 MB in total. The [shared imagery reader](../../tools/field_sources.py) also retrieves about 32 MB of aerial blocks if absent. A populated shared cache allows offline regeneration. Omitting `--cache` uses a temporary directory. Pass `--course alpine`, `--course buchenegg` or `--course zurich` for one extract.

```sh
python3 tools/build_course_buildings.py --check
node --test tests/buildings.test.mjs

python3.13 -m venv /tmp/sihl-buildings
/tmp/sihl-buildings/bin/python -m pip install numpy==2.5.5 shapely==2.2.0 pyproj==3.8.0 scipy==1.18.1 \
  pillow==13.0.0 requests==2.34.2 mercantile==1.2.1 pmtiles==3.8.2
/tmp/sihl-buildings/bin/python tools/build_course_buildings.py --cache /tmp/sihl-field-inputs
```

The builder checks the result against the released SHA-256 before writing. Review changed inputs and camera clearance before pinning a new edition. The [runtime tests](../../tests/buildings.test.mjs) check known roof coordinates and elevations, the two Zürich clearance cases, loading, culling, disposal and invalid input.

## Binary layout

`SBL1` files are little-endian. The four ASCII magic bytes and a uint32 object count precede the records in sorted CityGML ID order.

1. Two uint32 anchors hold whole metres east and north. A uint16 stores the terrain reference in decimetres above sea level.
2. Two bytes hold the surface category and appearance seed. The categories are ordinary building (0), sacred building or chapel (1), elevated span (2), other shell (3) and high-rise (4). Five uint16 counts give the vertex, roof triangle, ground triangle, wall triangle and wall plane counts. Three bytes hold the sampled sRGB roof colour.
3. Unique vertex triples store signed int16 centimetre offsets from the anchor in east, north, height order. This is storage precision. It does not describe the survey accuracy. Triangles collapsing to zero area at this precision are dropped.
4. One uint16 per connected wall plane gives its triangle count. Triangle indices follow in roof, ground and grouped wall order. Indices are uint8 for up to 256 vertices, otherwise uint16. Plane grouping uses the source precision so adjacent faces can share a continuous surface pattern.

[buildings.mjs](buildings.mjs) fetches one course-relative asset. The returned factory builds in local east, absolute height, local south order and releases its meshes, material and texture on disposal.
