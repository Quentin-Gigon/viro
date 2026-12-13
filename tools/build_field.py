"""Prepare compact Swiss scenes for Sihl Ride. All processing takes place before a ride."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image
from pyproj import Geod
from scipy.interpolate import CubicHermiteSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter, gaussian_filter1d
from scipy.spatial import cKDTree, Delaunay

from build_swiss_routes import ROADS, decode_line
from field_sources import Aerial, COURSES, Ground, ORIGIN, ROOT, line

DEST = ROOT / "studio/field"


def centreline(key, step=1.5):
    """Fit tangent-continuous bends through the frozen high-resolution road."""
    xy = np.array(line(key).coords)
    path = np.array(decode_line(ROADS[key]))
    geod = Geod(ellps="WGS84")
    profile = np.array(json.loads((ROOT / "studio/routes" / f"{key}.json").read_text())["points"])
    ds = geod.inv(*path[:-1].T, *path[1:].T)[2]
    chain = np.r_[0, np.cumsum(ds)]
    length = profile[-1,0]
    chain *= length/chain[-1]
    d = np.linspace(0,length,round(length/step)+1)
    delta = np.diff(xy,axis=0)/ds[:,None]
    tangent = np.vstack([delta[:1], (delta[1:]+delta[:-1])*.5, delta[-1:]])
    # Add knots at intervals on long links so turns do not bow out of a straight.
    fraction = np.minimum(5/ds, .3)
    add = np.minimum(ds*fraction, np.diff(chain)*.35)
    knots = np.stack([chain[:-1],chain[:-1]+add,chain[1:]-add],axis=1).ravel()
    mid = np.stack([xy[:-1],xy[:-1]+delta*add[:,None],xy[1:]-delta*add[:,None]],axis=1)
    ends = np.stack([tangent[:-1],delta,delta],axis=1)
    road = CubicHermiteSpline(np.r_[knots,length],np.vstack([mid.reshape(-1,2),xy[-1]]),
                              np.vstack([ends.reshape(-1,2),tangent[-1]]))(d)
    smooth = gaussian_filter1d(road,1.72/step,axis=0,mode='nearest')
    fade = np.minimum(1,np.minimum(d,length-d)*.16)
    road = road + (smooth-road)*fade[:,None]
    z = PchipInterpolator(profile[:,0],profile[:,1])(d)
    return d, road, z


def direction(xy):
    t = np.gradient(xy,axis=0)
    unit = t/np.maximum(1e-8,np.linalg.norm(t,axis=1,keepdims=True))
    return np.stack([unit[:,1],-unit[:,0]],axis=-1)


def analyse(key, cache):
    d, road, z = centreline(key,1)
    right = direction(road)
    terrain = Ground(key,cache)
    aerial = Aerial(key,cache)
    cross = np.arange(-18,18.01,.25)
    coords = road[:,None,:]+right[:,None,:]*cross[None,:,None]
    colors=[]
    for p in np.array_split(coords,6):
        colors.append(aerial(p[:,:,0],p[:,:,1],(17,18)))
    rgb=np.concatenate(colors)
    t=terrain(coords[:,:,0],coords[:,:,1])
    np.savez(cache/f"cross-{key}.npz",d=d,rgb=rgb,terrain=t,z=z,cross=cross)
    rows=1000
    n=(len(d)+rows-1)//rows
    pad=np.pad(rgb,((0,n*rows-len(d)),(0,0),(0,0)),mode="constant")
    ribbon=np.concatenate(list(pad.reshape(n,rows,len(cross),3)),axis=1)
    for x in range(n):
        ribbon[::100,x*len(cross):x*len(cross)+14]=[255,128,20]
        ribbon[:,x*len(cross)]=[255,255,255]
        ribbon[::10,x*len(cross)+len(cross)//2]=[255,110,33]
    Image.fromarray(ribbon).save(cache/f"road-{key}.jpg",quality=95)
    print(key, "P99 road height discrepancy", round(np.quantile(abs(z-t[:,len(cross)//2]),.99),2))


def ranges(d, spans):
    value = np.zeros_like(d)
    for a,b in spans:
        value[(d>=a) & (d<=b)]=1
    return value


def road_attributes(key, d):
    # Estimate pavement width and presence of a centre stripe from SWISSIMAGE
    # cross-sections. Distances refer to the archived road, not current conditions.
    if key=="alpine":
        width=np.interp(d,[0,155,210,1200,1860,2210,2500,2610,2670,2700,3200,4400,5050,
                           5490,5560,5800,6200,6560,7000,7300,7680,7800,8440,8600,8950,
                           9460,9670,10800,11020,11800,12030,12190,12308],
                          [3.3,3,2.6,2.85,2.8,2.88,2.92,3,3,2.74,2.68,2.68,2.84,
                           3.35,3.3,2.68,2.65,2.72,2.95,2.88,2.9,3,3.05,2.81,2.78,
                           2.7,2.8,2.95,2.88,2.7,2.68,3.15,3.28])
        centre=ranges(d,[(2573,2657),(3918,3984),(5478,5580),(6990,7293),
                         (7433,7656),(7795,8522)])
        edge=ranges(d,[(2570,2664),(3923,3984),(5455,5590),(6994,7260),(7431,7655),
                       (7787,8522),(11090,11263)])
        bridge=ranges(d,[(1144,1156),(7505,7521),(7593,7604),(9716,9735),(11232,11246)])
    elif key=="buchenegg":
        width=np.interp(d,[0,120,270,430,620,730,1180,1700,2120,2900,3190,3280,3760,3846],
                          [3.12,3.1,3.06,2.6,2.45,2.5,2.72,2.83,2.68,2.7,2.67,2.53,2.74,2.8])
        centre=np.zeros_like(d)
        edge=np.zeros_like(d)
        bridge=np.zeros_like(d)
    else:
        width=np.interp(d,[0,115,130,258,285,460,513,1230,1730,2080,2655,2810,3000,
                           3040,4380,4650,5640,6300,6590,8140,8630,8890,9440,9570,
                           10400,10490,10800,10920,11730,11900,12220,12300,12650,12670,12790,12860,12918],
                          [2.1,2.1,2.35,2.35,2.1,2.1,2.9,3,2.72,2.9,4,4.5,4.15,
                           3.1,3.3,3.8,4.15,4.45,4.45,3.9,3.4,1.5,1.6,1.76,
                           2,2.8,3.2,3.5,3.45,2.5,2.6,1.85,2.05,2.35,2.35,2.15,2.15])
        centre=ranges(d,[(1650,2180),(2250,2610),(3660,4040),(4140,8820),(10500,11730)])
        edge=ranges(d,[(4120,8800)])
        bridge=ranges(d,[(120,257),(12661,12798)])
    return width,centre,edge,bridge


def samples(xy, low, high, step, tree):
    # Query only nearby grid patches at fine resolutions.
    side=16
    tile=step*side
    border=math.ceil(high/tile)+1
    pad=np.mgrid[-border:border+1,-border:border+1].reshape(2,-1).T
    blocks=np.unique(np.floor(xy[::max(1,int(tile/4))]/tile).astype(int),axis=0)
    blocks=np.unique((blocks[:,None,:]+pad[None,:,:]).reshape(-1,2),axis=0)
    uv=(np.mgrid[0:side,0:side].reshape(2,-1).T+.5)*step
    candidates=(tile*blocks[:,None,:]+uv[None,:,:]).reshape(-1,2)
    dist=tree.query(candidates,distance_upper_bound=high+step)[0]
    return candidates[(dist>=low)&(dist<high)]


def triangulate(key, heights, d, xy, z, width, bridge, cache):
    tree=cKDTree(xy)
    right=direction(xy)
    # Put support points on the actual road bed. Additional points at the two
    # verges prevent a distant triangle from covering the pavement on hairpins.
    layers=[xy[::2]]
    for side in [-1,1]:
        for shift in [.34,1.36]:
            layers.append(xy+right*((width+shift)*side)[:,None])
    for a,b,step in [(5.2,10,1.46 if key!='zurich' else 2.2),(10,15,2.45),(15,38,4.6),(38,95,8.6),(95,240,15),
                     (240,550,23),(550,1450,38),(1450,3400,62)]:
        layers.append(samples(xy,a,b,step,tree))
    centre = np.array(ORIGIN[key])
    for a,b,step in [(3400,7400,86),(7400,22000,132)]:
        vec=np.linspace(-14325,14325,round(28650/step)+1)
        coords=np.stack(np.meshgrid(vec,vec),axis=-1).reshape(-1,2)+centre
        distance=tree.query(coords)[0]
        layers.append(coords[(distance>=a)&(distance<b)])
    uv=np.vstack(layers)
    uv=np.round(uv*50)/50
    # Keep a single support point on shared road surfaces.
    uv=np.unique(uv,axis=0)
    H=heights(*uv.T).astype(float)
    if not np.isfinite(H).all():
        raise ValueError("DEM coverage failure")
    dist,idx=tree.query(uv)
    if key!='zurich':
        from field_lidar import refine
        H=refine(cache,key,uv,H,dist)
    tangent=np.column_stack([-right[idx,1],right[idx,0]])
    along=np.sum((uv-xy[idx])*tangent,axis=1)
    off=np.sqrt(np.maximum(0,dist**2-along**2))
    # Do not extend a levelling cut through the mountain past an endpoint.
    off=np.where((idx==0)|(idx==len(xy)-1),dist,off)
    rel=off-width[idx]
    bed=np.interp(d[idx]+along,d,z)-.11-.015*off
    weight=np.clip((rel-.37)/1.2,0,1)
    weight=np.where((bridge[idx]>.4)&(H<bed),1,weight)
    H+=(bed-H)*(1-weight)
    # Stable signed centimetre detail close to the road, no global float precision loss.
    pos=np.column_stack([uv[:,0]-centre[0],H,centre[1]-uv[:,1]])
    faces=Delaunay(uv).simplices
    centers=pos[faces[:,0],:][:,[0,2]] + pos[faces[:,1],:][:,[0,2]] + pos[faces[:,2],:][:,[0,2]]
    centers/=3
    # Pack nearby regions together for frustum culling and delta compression.
    close=dist[faces].min(axis=1)<340
    size=np.where(close,384,2160)
    bx,by=np.floor(centers.T/size).astype(int)
    cell=(bx+128)*256+by+128+close.astype(int)*65536
    order=np.lexsort((centers[:,0],np.floor(centers[:,1]/12),cell))
    faces=faces[order]
    starts=np.r_[0, np.flatnonzero(np.diff(cell[order]))+1, len(faces)]
    ranges=[]
    for first,last in zip(starts,starts[1:]):
        p=pos[faces[first:last].ravel()]
        ranges.append([int(first*3),int((last-first)*3),*np.floor(p.min(0)).astype(int).tolist(),
                       *np.ceil(p.max(0)).astype(int).tolist()])
    _,indices,inv=np.unique(faces.ravel(),return_index=True,return_inverse=True)
    sort=np.argsort(indices)
    pos=pos[faces.ravel()[indices[sort]]]
    faces=np.argsort(sort)[inv].reshape(-1,3)
    return pos,faces,ranges


def texture(key, out, aerial, longside=3584):
    e,n=ORIGIN[key]
    dx,dy={"alpine":(8064,4416),"buchenegg":(2880,2496),"zurich":(4928,7232)}[key]
    w,h=[int(64*round(v/max(dx,dy)*longside/64)) for v in (dx,dy)]
    for filename,extent,size,levels,quality in [
        ("range",(28672,28672),(2048,2048),(13,),82),
        ("valley",(dx,dy),(w,h),(13,15,17),84),
    ]:
        x=(np.arange(size[0])+.5)/size[0]-.5
        y=.5-(np.arange(size[1])+.5)/size[1]
        texture=np.empty((size[1],size[0],3),np.uint8)
        for rows in np.array_split(np.arange(size[1]),16):
            texture[rows]=aerial(e+extent[0]*x[None,:],n+extent[1]*y[rows,None],levels)
        if (texture.sum(axis=2)<3).mean()>.001:
            raise ValueError(f"Missing SWISSIMAGE {key} {filename}")
        Image.fromarray(texture).save(out/(filename+".webp"),quality=quality,method=4)
    return [dx,dy]


def pack(out,header,blocks):
    import gzip
    import struct
    blob=json.dumps(header,separators=(",",":")).encode()
    blob+=b" "*((-len(blob))%4)
    data=bytearray(struct.pack("<I",len(blob)))
    data.extend(blob)
    for array in blocks:
        data.extend(array.tobytes())
    out.write_bytes(gzip.compress(bytes(data),compresslevel=8,mtime=0))


def build(key,cache,only_mesh=False):
    out=DEST/key
    out.mkdir(parents=True,exist_ok=True)
    print(key,flush=True)
    d,road,z=centreline(key)
    width,centre,edge,bridge=road_attributes(key,d)
    dem=Ground(key,cache)
    pos,tri,chunks=triangulate(key,dem,d,road,z,width,bridge,cache)
    print("terrain",len(pos),len(tri),len(chunks),flush=True)
    if not only_mesh:
        extent=texture(key,out,Aerial(key,cache))
    else:
        extent={"alpine":[8064,4416],"buchenegg":[2880,2496],"zurich":[4928,7232]}[key]
    e,n=ORIGIN[key]
    track=np.column_stack([road[:,0]-e,z,n-road[:,1],width,centre,edge,bridge])
    attributes=np.rint(track*100).astype("<i4")
    vertices=np.rint(pos*100).astype("<i4")
    triangles=tri.astype("<i4")
    header={"format":1,"id":key,"east":e,"north":n,"length":float(d[-1]),
            "nodes":len(road),"points":len(pos),"faces":len(tri),
            "chunks":chunks,"valley":extent,"range":[28672,28672]}
    def delta(v):
        return np.diff(v.T,axis=1,prepend=np.zeros((v.shape[1],1),np.int32)).astype("<i4")
    pack(out/"ground.bin",header,[delta(attributes),delta(vertices),delta(triangles)])
    print("ground bytes",(out/"ground.bin").stat().st_size,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--cache",required=True,type=Path)
    p.add_argument("--course", choices=COURSES)
    p.add_argument("--analyse",action="store_true")
    p.add_argument("--mesh",action="store_true")
    args=p.parse_args()
    for name in ([args.course] if args.course else COURSES):
        if args.analyse:
            analyse(name,args.cache)
        else:
            build(name,args.cache,args.mesh)

