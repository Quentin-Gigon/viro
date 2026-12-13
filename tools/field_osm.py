"""Extract local road furniture and junctions from the dated Geofabrik Swiss PBF.

Keep this intermediate outside the app. Only the selected course features
are included in the published derivative. See studio/field/SOURCES.md.
"""
import argparse
import hashlib
import json
from pathlib import Path

import osmium
from shapely.geometry import Point, LineString
from shapely.prepared import prep
from field_sources import SWISS, WGS, line, COURSES

REGION = "switzerland-261212.osm.pbf"
DIGEST = "b1a9bbcec73c62058dc00633d6397c26"


def select(cache):
    boxes={}
    areas={}
    result={key:[] for key in COURSES}
    for key in COURSES:
        bounds=line(key).buffer(225)
        x,y,u,v=bounds.bounds
        lo,la=WGS.transform(x-125,y-125)
        hi,ha=WGS.transform(u+125,v+125)
        boxes[key]=(lo,la,hi,ha)
        areas[key]=prep(bounds)
    source=cache/REGION
    with source.open('rb') as f:
        if hashlib.file_digest(f,'md5').hexdigest()!=DIGEST:
            raise ValueError('Geofabrik snapshot changed')
    print(boxes,flush=True)
    stream=(osmium.FileProcessor(str(source),osmium.osm.NODE | osmium.osm.WAY)
           .with_locations("sparse_file_array")
           .with_filter(osmium.filter.KeyFilter("barrier","highway","bridge","man_made","natural","railway","water","traffic_sign","public_transport","waterway","aerialway","power")))
    for o in stream:
        if o.is_node():
            if not o.location.valid():continue
            loc=o.location
        else:
            if not len(o.nodes) or not o.nodes[0].location.valid(): continue
            loc=o.nodes[0].location
        x,y=loc.lon,loc.lat
        for key,(a,b,c,d) in boxes.items():
            if not a<x<c or not b<y<d: continue
            if o.is_node():
                xy=[SWISS.transform(x,y)]
                geo=Point(*xy[0])
            else:
                if len(o.nodes)<2 or not all(n.location.valid() for n in o.nodes):continue
                xy=list(zip(*SWISS.transform(*zip(*[(n.lon,n.lat) for n in o.nodes]))))
                geo=LineString(xy)
            if not areas[key].intersects(geo): continue
            tags={k:v for k,v in o.tags if k in [
              "barrier","highway","bridge","man_made","natural","railway","water","traffic_sign",
              "public_transport","waterway","aerialway","power","tower:type","layer","material",
              "lanes","footway","cycleway","wall","fence_type","cutting","embankment","width",
              "tunnel","sidewalk","sidewalk:both","sidewalk:oneway","sidewalk:left","sidewalk:right",
              "kerb","surface","height","name","tracktype","crossing","crossing:markings","direction",
              "lit","maxspeed","markings","oneway","area","parking","crossing_ref","bus","ref"] }
            result[key].append([o.id,tags,[[round(e,2),round(n,2)] for e,n in xy]])
    for key in COURSES:
        print(key,len(result[key]))
        (cache/f"ways-{key}.json").write_text(json.dumps(result[key],ensure_ascii=False,separators=(',',':')))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--cache",required=True,type=Path)
    select(parser.parse_args().cache)

