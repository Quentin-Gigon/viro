"""Extract the roadside from federal airborne laser scans. No LiDAR files ship at runtime."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

import laspy
import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import box
from build_field import centreline
from field_sources import LOCK, STAC, WGS, cells, line, session

CLIMBS=("alpine","buchenegg")
PRODUCT="swisssurface3d"


def relevant(key):
    return list(cells(line(key).buffer(14),1,(0,0)))


def catalog(s):
    out={}
    for key in CLIMBS:
        target=set(relevant(key))
        a,b,c,d=line(key).buffer(25).bounds
        lon,lat=WGS.transform([a,a,c,c],[b,d,b,d])
        bbox=','.join(f'{p:.5f}' for p in [min(lon),min(lat),max(lon),max(lat)])
        url=STAC+PRODUCT+'/items?limit=100&bbox='+bbox
        while url:
            response=s.get(url,timeout=45)
            response.raise_for_status()
            doc=response.json()
            for item in doc['features']:
                code=item['id'].split('_')[-1]
                if code in target:
                    for name,asset in item['assets'].items():
                        if name.endswith('_2056_5728.las.zip') and asset['href']>out.get(code,[''])[0]:
                            out[code]=[asset['href'],asset['file:checksum'][4:].lower()]
            url=next((link['href'] for link in doc['links'] if link['rel']=='next'),None)
        if not target.issubset(out):
            raise ValueError(f'Missing {target-out.keys()}')
    return out


def fetch(s,url,digest,tmp,cache):
    if not url.startswith("https://data.geo.admin.ch/ch.swisstopo.swisssurface3d/"):
        raise ValueError("Unexpected LiDAR source")
    source=cache/Path(url).name
    if not source.exists():
        source=tmp/Path(url).name
        with s.get(url,stream=True,timeout=180) as response,source.open('wb') as f:
            response.raise_for_status()
            for block in response.iter_content(1<<20):
                f.write(block)
    with source.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=digest:
            raise ValueError('Changed LiDAR archive')
    return source


def extract(source,target,code,xy):
    e,n=map(lambda v:int(v)*1000,code.split('-'))
    ind=np.flatnonzero((xy[:,0]>e-20)&(xy[:,0]<e+1020)&(xy[:,1]>n-20)&(xy[:,1]<n+1020))
    if not ind.size:
        raise ValueError('No overlap')
    path=xy[ind]
    tree=cKDTree(path)
    # First cull large empty areas, then select only the 28 m wide corridor.
    ll=path.min(axis=0)-15
    ur=path.max(axis=0)+15
    data=[]
    with ZipFile(source) as z:
        with z.open(next(k for k in z.namelist() if k.lower().endswith('.las'))) as f,laspy.open(f) as db:
            for points in db.chunk_iterator(260000):
                p=np.column_stack([points.x,points.y])
                mask=(p[:,0]>ll[0])&(p[:,0]<ur[0])&(p[:,1]>ll[1])&(p[:,1]<ur[1])
                if not mask.any():continue
                idx=np.flatnonzero(mask)
                good=tree.query(p[idx],distance_upper_bound=15)[0]<=14.
                take=idx[good]
                if not len(take): continue
                data.append(np.column_stack([
                    np.rint((p[take]-[e,n])*100),np.rint(np.asarray(points.z)[take]*100),
                    np.asarray(points.classification)[take],points.intensity[take],
                ]).astype(np.int32))
    rows=np.vstack(data)
    np.savez_compressed(target,q=rows.T)
    return len(rows)


def main(cache,refresh):
    sources=json.loads(LOCK.read_text())
    with session() as s:
        if refresh:
            sources[PRODUCT]=catalog(s)
            LOCK.write_text(json.dumps(sources,sort_keys=True,indent=2)+'\n')
        for key in CLIMBS:
            xy=centreline(key,1)[1]
            for code in relevant(key):
                url,digest=sources[PRODUCT][code]
                dst=cache/f'{key}-{code}-{digest[:10]}.npz'
                if dst.exists():continue
                with tempfile.TemporaryDirectory(dir=cache) as folder:
                    source=fetch(s,url,digest,Path(folder),cache)
                    print(key,code,source.stat().st_size,extract(source,dst,code,xy),flush=True)


def cloud(cache,key):
    lock=json.loads(LOCK.read_text())[PRODUCT]
    for code in relevant(key):
        e,n=[int(v)*1000 for v in code.split('-')]
        digest=lock[code][1]
        with np.load(cache/f'{key}-{code}-{digest[:10]}.npz') as f:
            r=f['q']
        yield np.column_stack([e+.01*r[0],n+.01*r[1],.01*r[2],r[3],r[4]])


def roadside(cache,key):
    """Keep groups of compact, raised returns beside a road with low ground beyond.

    These are candidate roadside markers. Many actual markers have too few returns.
    Never fill the gaps with evenly spaced copies.
    """
    from scipy.ndimage import median_filter
    from scipy.stats import binned_statistic
    from build_field import direction,road_attributes

    points=np.vstack(list(cloud(cache,key)))
    d,xy,z=centreline(key,1.5)
    normal=direction(xy)
    axis=np.column_stack((-normal[:,1],normal[:,0]))
    _,idx=cKDTree(xy).query(points[:,:2])
    lateral=np.sum((points[:,:2]-xy[idx])*normal[idx],axis=1)
    s=d[idx]+np.sum((points[:,:2]-xy[idx])*axis[idx],axis=1)
    delta=points[:,2]-np.interp(s,d,z)
    ground=(points[:,3]==2)|(points[:,3]==17)
    lane=(abs(lateral)<1.5)&ground&(abs(delta)<.89)
    ref=binned_statistic(s[lane],delta[lane],statistic='median',bins=np.arange(int(d[-1])+2))[0]
    good=np.isfinite(ref)
    correction=median_filter(np.interp(np.arange(len(ref)),np.flatnonzero(good),ref[good]),size=5)
    rel=delta-np.interp(s,np.arange(len(correction))+.5,correction)
    section=road_attributes(key,s)[0]
    # The terrain model usually filters out narrow posts or steel rails.
    # Exclude terrain, foliage, buildings, low banks and sustained salients.
    is_post=((points[:,3]==1)&(abs(lateral)>section-.56)&(abs(lateral)<section+1.40)
              &(rel>.36)&(rel<1.23)&(s>4)&(s<d[-1]-3))
    length=len(ref)
    b=np.clip(np.floor(s).astype(int),0,length-1)
    result=[]
    for sign in (-1,1):
        use=(sign*lateral>0)&ground&(abs(lateral)>section+.43)&(abs(lateral)<section+2.01)
        outer=binned_statistic(s[use],rel[use],statistic='median',bins=np.arange(length+1))[0]
        outer=median_filter(np.nan_to_num(outer,nan=1),size=5)
        use=(sign*lateral>0)&is_post&(outer[b]<.19)
        keep=np.flatnonzero(use)
        ordered=keep[np.argsort(s[keep])]
        groups=np.split(ordered,np.flatnonzero(np.diff(s[ordered])>.58)+1)
        marks=[]
        for g in groups:
            if not g.size or np.ptp(s[g])>.82 or np.ptp(lateral[g])>.57 or len(g)>38: continue
            pos=float(np.median(s[g]))
            height=float(np.max(rel[g]))
            offset=float(np.median(abs(lateral[g])))
            if height<.43:continue
            marks.append((pos,offset,height))
        # Demand at least two other plausible returns in the same row.
        x=np.asarray(marks)
        if not len(x):continue
        last=-10.
        for pos,off,h in marks:
            if pos-last<1.65:continue
            from_i,to_i=np.searchsorted(x[:,0],[pos-30,pos+30])
            local=x[from_i:to_i]
            group=(abs(local[:,1]-off)<.5)&(abs(local[:,2]-h)<.35)
            if group.sum()<3 or np.ptp(local[group,0])<7:continue
            result.append([round(pos,2),round(sign*off,2),round(h,2)])
            last=pos
    result.sort()
    print(key,'inferred roadside markers',len(result),flush=True)
    (cache/f'edges-{key}.json').write_text(json.dumps(result,separators=(',',':')))

def refine(cache,key,uv,heights,dist):
    """Sample classified bare ground in the closest 12 m, blending back into swissALTI3D."""
    if key not in CLIMBS:return heights
    for tile in cloud(cache,key):
        tile=tile[tile[:,3]==2,:3]
        lo,hi=tile[:,:2].min(axis=0),tile[:,:2].max(axis=0)
        near=np.flatnonzero((uv[:,0]>=lo[0])&(uv[:,0]<=hi[0])&(uv[:,1]>=lo[1])&(uv[:,1]<=hi[1])&(dist<12))
        if not near.size:continue
        tree=cKDTree(tile[:,:2])
        # Require local support. Four close returns smooth very small ditches.
        r,i=tree.query(uv[near],k=4)
        weight=1/(.018+r*r)
        sample=(weight*tile[i,2]).sum(axis=1)/weight.sum(axis=1)
        delta=sample-heights[near]
        blend=np.clip((12-dist[near])/3,0,1)*np.clip((1.21-r[:,-1])/.44,0,1)
        heights[near]+=np.where(abs(delta)<2.3,delta*blend,0.)
    return heights


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--cache',type=Path,required=True)
    p.add_argument('--refresh',action='store_true')
    args=p.parse_args()
    main(args.cache,args.refresh)
    for climb in CLIMBS:
        roadside(args.cache,climb)

