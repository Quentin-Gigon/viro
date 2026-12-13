"""Tone-map an open sky only. The skyline itself comes from the Swiss DEM."""
import argparse
import hashlib
from pathlib import Path
import numpy as np
import requests
from PIL import Image
from field_sources import ROOT

URL="https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/kloofendal_48d_partly_cloudy_puresky_4k.hdr"
MD5="816340c969d2e60d659051d13ac3c4dc"

def rgbe(path):
    # RGBE run-length encoding per scanline. The bottom hemisphere is unused.
    with path.open('rb') as f:
        assert f.readline().strip()==b'#?RADIANCE'
        while f.readline().strip():pass
        assert f.readline().strip()==b'-Y 2048 +X 4096'
        a=np.empty((1024,4,4096),dtype=np.uint8)
        for row in a:
            assert f.read(4)==bytes([2,2,16,0])
            for band in row:
                j=0
                while j<len(band):
                    n=f.read(1)[0]
                    if n>128:
                        n-=128
                        band[j:j+n]=f.read(1)[0]
                    else:
                        band[j:j+n]=np.frombuffer(f.read(n),dtype=np.uint8)
                    j+=n
                assert j==len(band)
    rgb=np.moveaxis(a[:,:3],1,-1).astype(np.float32)
    return rgb*np.exp2(a[:,3].astype(np.float32)-136)[:,:,None]

def build(cache):
    path=cache/'sky.hdr'
    if not path.exists():
        r=requests.get(URL,headers={'User-Agent':'Sihl-Ride-offline-builder/1.0'},timeout=120)
        r.raise_for_status()
        path.write_bytes(r.content)
    assert hashlib.md5(path.read_bytes()).hexdigest()==MD5
    rgb=rgbe(path)
    disc=np.unravel_index(np.argmax(rgb[:,:,1]),rgb.shape[:2])
    print('solar centre',disc,'luminance',np.percentile(rgb[:,:,1],[0,10,30,50,75,90,99,99.9,100]))
    rgb=np.maximum(rgb,0)
    value=rgb*1.34
    film=np.clip((value*(2.51*value+.03))/(value*(2.43*value+.59)+.14),0,1)
    img=(film**(1/2.2)*255+.5).astype('uint8')
    path=ROOT/'studio/field/daylight.webp'
    Image.fromarray(img).save(path,quality=88,method=6)
    print(path.name,path.stat().st_size)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--cache',type=Path,required=True)
    build(p.parse_args().cache)

