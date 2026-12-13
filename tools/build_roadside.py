"""Project local OSM roads and structures onto the Swiss course tiles."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree
from shapely import STRtree
from shapely.geometry import box, LineString, Point, Polygon
from shapely.affinity import translate

from build_field import DEST, centreline, direction, road_attributes, pack
from field_sources import ORIGIN, COURSES, line

# Default widths in metres when a mapper has not given a width.
PATHS = {
    'primary':6.6,'secondary':6.25,'tertiary':5.7,'residential':5.1,
    'primary_link':5.5,'secondary_link':5.3,'unclassified':4.8,'service':3.45,
    'living_street':4.7,'road':4.3,'track':2.6,'path':1.18,'cycleway':2.2,
    'pedestrian':4.0,'footway':1.8,'busway':3.0,
}
PAVED = ('asphalt','paved','concrete','paving_stones','concrete:plates')
TILE=64
RES=3
MARGIN=2
SIZE=TILE*RES+2*MARGIN


def roads(rows,key,route):
    """Use two channels, coverage and premultiplied luminance, with padding for filtering."""
    shapes=[]
    corridor=route.buffer(53)
    for identifier,tags,points in rows:
        kind=tags.get('highway')
        if kind not in PATHS or len(points)<2: continue
        if tags.get('tunnel') in ('yes','building_passage') or tags.get('layer','0').startswith('-'):continue
        way=LineString(points)
        if not corridor.intersects(way):continue
        path=kind in ('track','path','footway','pedestrian','cycleway')
        width=PATHS[kind]
        if kind not in ('footway','track','path') and tags.get('lanes','').isdigit():
            width=max(2.8,min(14,int(tags['lanes'])*3.07))
        try:width=float(tags.get('width',width))
        except ValueError:pass
        width=min(16,max(.66,width))
        earth=tags.get('surface') not in PAVED and (kind in ('path','track') or tags.get('surface') in ('gravel','dirt','ground','grass','fine_gravel'))
        tone=145 if earth else 136 if path else 93
        # The main ribbon already has measured widths. Clip coincident
        # centre lines while retaining roads past endpoints and at junctions.
        if tags.get('area')=='yes' and way.is_ring:
            part=Polygon(points)
        else:
            if key!='zurich' and kind in ('primary','tertiary','residential','unclassified'):
                way=way.difference(route.buffer(.72,cap_style="flat"))
            if way.is_empty:continue
            part=way.buffer(width*.5,quad_segs=4)
        if part.is_empty:continue
        priority=1 if path else 2
        if kind=='footway' and tags.get('footway')=='crossing': continue
        shapes.append((priority,part,tone))
        if path and not earth and key=='zurich' and tags.get('footway')=='sidewalk':
            shapes.append((0,way.buffer(width*.5+.18,quad_segs=4),71))
    return sorted(shapes,key=lambda x:x[0])


def pieces(shape):
    if shape.is_empty:return
    if shape.geom_type=='Polygon':
        yield shape
    elif hasattr(shape,'geoms'):
        for piece in shape.geoms:yield from pieces(piece)


def raster(shapes,origin):
    tree=STRtree([shape for _,shape,_ in shapes])
    area=box(0,0,0,0)
    used=set()
    for _,shape,_ in shapes:
        part=translate(shape,xoff=-origin[0],yoff=-origin[1])
        x,z,w,h=part.bounds
        for i in range(int(np.floor((x-1)/TILE)),int(np.ceil((w+1)/TILE))):
            for j in range(int(np.floor((-h-1)/TILE)),int(np.ceil((-z+1)/TILE))):
                used.add((i,j))
    result=[]
    cells=[]
    for i,j in sorted(used):
        a=origin[0]+i*TILE
        b=origin[1]-j*TILE
        area=box(a-2,b-TILE-2,a+TILE+2,b+2)
        # Fill with 2x supersampling for smooth edges and narrow paths.
        im=Image.new('L',(SIZE*2,SIZE*2))
        brush=ImageDraw.Draw(im)
        def pixel(pt):
            return (round(((pt[0]-a)*RES+MARGIN)*2),round(((b-pt[1])*RES+MARGIN)*2))
        for k in sorted(tree.query(area)):
            _,shape,tone=shapes[k]
            for p in pieces(shape.intersection(area)):
                brush.polygon([pixel(v) for v in p.exterior.coords],fill=tone)
        if not im.getbbox():continue
        flat=np.asarray(im)
        coverage=Image.fromarray(np.uint8(flat>0)*255)
        small=[np.asarray(x.resize((SIZE,SIZE),Image.Resampling.BOX)) for x in (coverage,im)]
        cells.append([i,j])
        result.append(np.stack(small,-1))
    return cells,np.stack(result)


def details(rows,key,route):
    # Anchor pillars, stop signs, railings and bridges to their own source data.
    d,xy,z=centreline(key,.5)
    width,_,_,_=road_attributes(key,d)
    right=direction(xy)
    tree=cKDTree(xy)
    e,n=ORIGIN[key]
    out={'decks':[],'marks':[],'posts':[],'walls':[],'tracks':[],'lamps':[],'rails':[]}
    def local(coords):
        return [[round(x-e,2),round(n-y,2)] for x,y in coords]
    for ident,t,p in rows:
        if len(p)==1:
            dist,i=tree.query(p[0])
            if dist>11:continue
            hw=t.get('highway')
            if hw=='crossing' and dist<1.24 and (t.get('crossing:markings')=='zebra' or t.get('crossing') in ('zebra','marked')) and t.get('crossing:markings')!='no':
                out['marks'].append(round(d[i],1))
            if hw=='street_lamp' and dist>width[i]+.16:
                out['lamps'].append(local(p)[0])
            if hw=='bus_stop' and dist>width[i]+.22 and dist<8 and t.get('name'):
                out['posts'].append([*local(p)[0],round(d[i],1),t['name'][:32]])
            continue
        way=LineString(p)
        if way.distance(route)>42:continue
        if t.get('railway')=='tram' and t.get('tunnel')!='yes':
            for g in lines(way.intersection(route.buffer(46))):
                out['tracks'].append(local(g.segmentize(2.75).coords))
        if ident==356474416:
            # The long edges from the OSM Quaibrücke outline. The cycleway runs
            # along its south face. Preserve the full bridge and its two tracks.
            out['decks'].append(local([p[1],p[2],p[-2],p[0]]))
        if t.get('barrier') not in ('retaining_wall','wall','fence','guard_rail'):continue
        if way.distance(route)>14:continue
        for g in lines(way.intersection(route.buffer(21))):
            if g.length<2:continue
            pts=np.array(g.segmentize(2.14).coords)
            dist,idx=tree.query(pts)
            side=np.sum(right[idx]*(pts-xy[idx]),axis=1)
            # Reject a fence crossing the lane. Small map tolerances on a
            # retaining wall are resolved toward the outside of the pavement.
            if (np.min(side)<-.2 and np.max(side)>.2) or np.median(dist)<2.:continue
            difference=np.maximum(0,width[idx]+.29-abs(side))
            pts+=right[idx]*(np.sign(side)*difference)[:,None]
            out['walls'].append([t['barrier'],[[*v,round(float(z[i]),2)] for v,i in zip(local(pts),idx)]])
    out['marks'].sort()
    return out


def lines(g):
    if g.is_empty:return
    if g.geom_type=='LineString': yield g
    elif hasattr(g,'geoms'):
        for p in g.geoms:yield from lines(p)


def green_verges(cache,key):
    """At metre stations, mark green cover in eight narrow bands per side."""
    src=np.load(cache/f'cross-{key}.npz')
    d=src['d']
    rgb=src['rgb']
    width=road_attributes(key,d)[0]
    shifts=np.array([.52,.88,1.33,1.97,2.9,4.3,6.2,9.4])
    masks=[]
    for side in [-1,1]:
        at=np.rint((width[:,None]+shifts[None,:])*4*side+72).astype(int)
        r,g,b=np.moveaxis(rgb[np.arange(len(d))[:,None],at].astype(float),-1,0)
        green=(g-b>12)&(g-r>-7)&(g>48)&(r<210)
        masks.append(np.packbits(green,axis=1,bitorder='little'))
    return np.hstack(masks).astype(np.uint8)


def build(cache,key):
    rows=json.loads((cache/f'ways-{key}.json').read_text())
    route=line(key)
    shapes=roads(rows,key,route)
    # Discard portions outside the corridor before rasterising long ways.
    area=route.buffer(58)
    limited=[(k,p.intersection(area),lum) for k,p,lum in shapes if p.intersects(area)]
    grid,data=raster(limited,ORIGIN[key])
    items=details(rows,key,route)
    if key in ('alpine','buchenegg'):
        source=cache/f'edges-{key}.json'
        items['rails']=json.loads(source.read_text())
    print(key,len(grid),data.nbytes//1000,'kB', {k:len(v) for k,v in items.items()},flush=True)
    verge=green_verges(cache,key)
    pack(DEST/key/'streets.bin',{'format':1,'id':key,'cells':grid,'tile':TILE,'resolution':RES,'pad':MARGIN,'stations':len(verge),**items},[verge,data])


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--cache',type=Path,required=True)
    p.add_argument('--course',choices=COURSES)
    options=p.parse_args()
    for key in ([options.course] if options.course else COURSES):build(options.cache,key)

