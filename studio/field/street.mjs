/**
 * OSM street coverage, bridge decks and survey-supported roadside detail.
 * Small objects are batched by location, not cloned once per route metre.
 */
import * as THREE from '../vendor/three.module.js';
import {center,mapped} from './geometry.mjs';

export async function loadStreets(id){
  if(!mapped(id))throw Error('Unknown street network');
  const res=await fetch(new URL(`./${id}/streets.bin`,import.meta.url));
  if(!res.ok)throw Error('Street data unavailable');
  const bytes=await new Response(res.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  const n=new DataView(bytes).getUint32(0,true);
  const info=JSON.parse(new TextDecoder().decode(new Uint8Array(bytes,4,n)));
  const {tile,resolution,pad,cells}=info;
  const verge=new Uint8Array(bytes,4+n,info.stations*2);
  const pixels=new Uint8Array(bytes,4+n+verge.length);
  const side=tile*resolution+2*pad;
  if(info.id!==id || info.format!==1 || pixels.length!==cells.length*side*side*2 ||
     side!==196 || cells.length>400) throw Error('Invalid street network');
  return {info,pixels,verge};
}

export function streetMaps({info,pixels},textures){
  const {cells,tile,resolution,pad}=info;
  const count=Math.ceil(Math.sqrt(cells.length)), side=tile*resolution+2*pad;
  const size=side*count;
  const lookup=new Uint8Array(256*256*2);
  const blocks=new Uint8Array(size*size*2);
  for(let k=0;k<cells.length;k++){
    const [x,z]=cells[k];
    const at=2*((z+128)*256+(x+128)),i=k%count,j=Math.floor(k/count);
    lookup[at]=i+1;
    lookup[at+1]=j+1;
    for(let r=0;r<side;r++){
      const row=(k*side+r)*side*2;
      blocks.set(pixels.subarray(row,row+2*side),2*((j*side+r)*size+i*side));
    }
  }
  function tex(bytes,w,filter){
    const t=new THREE.DataTexture(bytes,w,w,THREE.RGFormat,THREE.UnsignedByteType);
    t.minFilter=t.magFilter=filter;
    t.needsUpdate=true;
    textures.push(t);
    return t;
  }
  return {streetIndex:tex(lookup,256,THREE.NearestFilter),
    streets:tex(blocks,size,THREE.LinearFilter),streetSize:size};
}

const smooth=(a,b,t)=>a+(b-a)*t;
function edge(field,d,offset){
  const c=center(field,d),a=center(field,d-1.25),b=center(field,d+1.25);
  const x=b.x-a.x,z=b.z-a.z,mag=Math.hypot(x,z)||1;
  return [c.x-z/mag*offset,c.y-.013*Math.abs(offset),c.z+x/mag*offset];
}
function up([x,y,z],h){return [x,y+h,z];}
function between(v,w,t){return v.map((c,i)=>smooth(c,w[i],t));}

export function addStreets(field,data,{scene,heightAt,east,north,low},surface){
  const root=new THREE.Group();
  root.name='Roadside';
  scene.add(root);
  const paint=new THREE.MeshLambertMaterial({vertexColors:true,side:THREE.DoubleSide});
  paint.onBeforeCompile=shader=>{
    shader.uniforms.grit={value:surface};
    shader.vertexShader='varying vec3 roadPoint;\n'+shader.vertexShader.replace('#include <begin_vertex>',
      '#include <begin_vertex>\nroadPoint=position;');
    shader.fragmentShader='uniform sampler2D grit; varying vec3 roadPoint;\n'+shader.fragmentShader.replace('#include <color_fragment>',`
      #include <color_fragment>
      vec3 p=roadPoint;
      vec3 f=texture2D(grit,p.xz*.26+p.y*.36).rgb-.5;
      vec3 r=texture2D(grit,vec2(p.x*.14-p.z*.21,p.y*.228+p.z*.01)).rgb-.5;
      diffuseColor.rgb*=1.+.42*f.r+.66*r.b+.37*f.b;
    `);
  };
  const pieces=new Map();
  const rgb=new THREE.Color();
  function quad(a,b,c,d,colour){
    const key=Math.floor(a[0]/152)*256+Math.floor(a[2]/152);
    if(!pieces.has(key))pieces.set(key,{v:[],c:[],i:[]});
    const g=pieces.get(key),base=g.v.length/3;
    g.v.push(...a,...b,...c,...d);
    rgb.setHex(colour);
    for(let i=0;i<4;i++)g.c.push(rgb.r,rgb.g,rgb.b);
    g.i.push(base,base+1,base+2,base,base+2,base+3);
  }
  // Beam in a vertical plane. Coordinates a/b denote the centre of its top.
  function beam(a,b,width,h,colour){
    const dx=b[0]-a[0],dz=b[2]-a[2],m=Math.hypot(dx,dz);
    if(m<.001)return;
    const u=-dz/m*width*.5,v=dx/m*width*.5;
    const sides=p=>[[p[0]+u,p[1],p[2]+v],[p[0]-u,p[1],p[2]-v]];
    const [l,r]=sides(a),[p,q]=sides(b);
    quad(l,r,q,p,colour);
    const corners=[l,p,q,r];
    for(let i=0;i<4;i++){
      const a=corners[i],b=corners[(i+1)%4];
      quad(a,b,up(b,-h),up(a,-h),colour);
    }
  }
  function post(pos,side,height,colour){
    const [x,y,z]=pos;
    beam([x-side*.5,y+height,z],[x+side*.5,y+height,z],side,height,colour);
  }
  const colour=0x53605c;
  function parapet(a,b){
    beam(up(a,.113),up(b,.113),.25,.43,0xabaaa1);
    beam(up(a,1.174),up(b,1.174),.073,.093,colour);
    beam(up(a,.533),up(b,.533),.034,.046,colour);
    const count=Math.ceil(Math.hypot(a[0]-b[0],a[2]-b[2])/2.35);
    for(let k=0;k<count;k++){
      post(between(a,b,k/count),.078,1.13,colour);
      for(let j=1;j<5;j++){
        post(between(a,b,(k+j/5)/count),.019,1.13,colour);
      }
    }
  }

  const ground=([x,z])=>[x,heightAt(east+x,north-z),z];
  const {decks,walls,tracks,marks,posts,lamps,rails}=data.info;
  // The OSM outline carries both directions and the tram tracks. Fit the
  // altitude along the route so the bridge surface adjoins the cycleway.
  function bridgePoint([x,z]){
    if(!decks.length)return null;
    const [a,b]=decks[0];
    const vx=b[0]-a[0],vz=b[1]-a[1],len=Math.hypot(vx,vz);
    const t=((x-a[0])*vx+(z-a[1])*vz)/len/len;
    const lateral=((x-a[0])*vz-(z-a[1])*vx)/len;
    if(t<-.016||t>1.015||lateral<-.98||lateral>32.4)return null;
    return [x,center(field,129.5+120.5*t).y-.09,z];
  }
  for(const [a,b,c,d] of decks){
    const rows=28;
    for(let k=0;k<rows;k++){
      const t=k/rows,s=(k+1)/rows;
      const loc=(a,b,r)=>[smooth(a[0],b[0],r),center(field,129.5+120.5*r).y-.09,smooth(a[1],b[1],r)];
      const p=loc(a,b,t),q=loc(a,b,s),r=loc(d,c,s),v=loc(d,c,t);
      quad(p,v,r,q,0x777777);
      for(const [x,y] of [[p,q],[v,r]]){
        parapet(x,y);
        quad(x,y,up(y,-1.05),up(x,-1.05),0x979690);
      }
      for(const pct of [.11,.49,.715,.875]){
        const mid=between(p,v,pct),end=between(q,r,pct);
        const width=pct===.49?6.2:pct===.11?5.3:.11;
        beam(up(mid,.012),up(end,.012),width,.061,pct===.49?0x858481:pct===.11?0x95948c:0xeceada);
      }
    }
  }
  for(const track of tracks){
    for(let j=1;j<track.length;j++){
      const a=bridgePoint(track[j-1])||ground(track[j-1]);
      const b=bridgePoint(track[j])||ground(track[j]);
      const dx=b[0]-a[0],dz=b[2]-a[2],m=Math.hypot(dx,dz);
      if(m<.1||Math.abs(a[1]-b[1])>.8)continue;
      for(const r of [-.5,.5]){
        const shift=p=>[p[0]-dz/m*r,p[1]+.046,p[2]+dx/m*r];
        beam(shift(a),shift(b),.116,.062,0x33383a);
        beam(up(shift(a),.012),up(shift(b),.012),.062,.014,0xb7b6af);
      }
    }
  }
  for(const [type,path] of walls){
    const points=path.map(ground);
    const crest=points.map(([x,y,z],j)=>{
      if(type!=='retaining_wall')return [x,y+.99,z];
      // Use the adjoining road level for the base. Smooth over individual
      // bumps in the DEM, accounting for grade along the whole structure.
      let count=0,extra=0;
      for(let k=Math.max(0,j-4);k<=Math.min(path.length-1,j+4);k++){
        const w=5-Math.abs(k-j);
        extra+=w*Math.max(-.15,Math.min(2.9,points[k][1]-path[k][2]));
        count+=w;
      }
      return [x,path[j][2]+.22+extra/count,z];
    });
    for(let j=1;j<path.length;j++){
      const a=points[j-1],b=points[j];
      if(type==='fence'){
        post(up(a,-.16),.078,1.23,0x666254);
        for(const h of [.46,.94])beam(up(a,h),up(b,h),.028,.038,0x67685d);
      }else{
        const a=crest[j-1],b=crest[j];
        beam(a,b,.32,4.2,0x939181);
        beam(up(a,.06),up(b,.06),.36,.082,0xaaa89e);
      }
    }
  }
  for(const [d,s,h] of rails){
    const p=center(field,d);
    const base=edge(field,d,Math.sign(s)*Math.max(p.width+.21,Math.abs(s)));
    const stone=h<.79;
    const tone=stone?0xaaa799:0xc9c9bd;
    const height=base[1]+h;
    base[1]=Math.min(base[1]-.09,heightAt(east+base[0],north-base[2])-.05);
    const width=stone?.265:.118;
    const bar=height-base[1];
    if(bar>3.5 || !Number.isFinite(bar))continue;
    post(base,width,bar,tone);
    if(!stone)post([base[0],height-.234,base[2]],width+.006,.15,0x272c2b);
  }
  for(const d of marks){
    const half=center(field,d).width-.18;
    for(let x=-Math.floor((half-.19)/.92)*.92;x<half-.19;x+=.92){
      const start=up(edge(field,d-1.51,x),.018),end=up(edge(field,d+1.51,x),.018);
      beam(start,end,.445,.018,0xefbb34);
    }
  }
  for(const p of posts){
    const a=ground(p);
    post(up(a,-.15),.057,2.33,0x81878b);
    const [x,y,z]=a;
    beam([x-.165,y+2.35,z],[x+.165,y+2.35,z],.314,.38,0xf5bd18);
    beam([x-.14,y+1.139,z],[x+.14,y+1.139,z],.092,.514,0xe5e9e4);
  }
  for(const p of lamps){
    const a=ground(p);
    post(up(a,-.05),.087,5.15,0x777c76);
    post(up(a,5.1),.389,.158,0xe4e3da);
    post(up(a,5.26),.41,.105,0x5e666a);
  }
  for(const {v,c,i} of pieces.values()){
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.Float32BufferAttribute(v,3));
    g.setAttribute('color',new THREE.Float32BufferAttribute(c,3));
    g.setIndex(i);
    g.computeVertexNormals();
    g.computeBoundingSphere();
    const part=new THREE.Mesh(g,paint);
    part.matrixAutoUpdate=false;
    root.add(part);
  }
  pieces.clear();
  return {update(e,n){
    for(const m of root.children){
      const sphere=m.geometry.boundingSphere;
      m.visible=Math.hypot(e-east-sphere.center.x,n-north+sphere.center.z)<sphere.radius+(low?380:710);
    }
  },dispose(){
    for(const p of root.children)p.geometry.dispose();
    root.removeFromParent();
    paint.dispose();
  }};
}
