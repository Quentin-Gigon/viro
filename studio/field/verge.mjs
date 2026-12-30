/** Small 3D blades, only on the green-verge mask derived from the orthophoto. */
import * as THREE from '../vendor/three.module.js';
import {center} from './geometry.mjs';

const vertexShader=`
attribute vec4 base;
attribute vec4 tone;
varying vec3 colour;
varying vec3 world;
uniform vec3 sun;
void main(){
  float d=length(base.xyz-cameraPosition);
  float scale=base.w*(1.-smoothstep(24.,47.,d));
  vec3 p=position*scale;
  vec2 side=vec2(tone.x,tone.y);
  p.xz=mat2(side,vec2(-side.y,side.x))*p.xz;
  float lift=position.y;
  vec3 grass=mix(vec3(.28,.347,.155),vec3(.67,.673,.339),tone.z);
  colour=grass*(.57+.67*lift+dot(side,sun.xz)*.1)*tone.w;
  world=base.xyz+p;
  gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
}`;

const fragmentShader=`
varying vec3 colour;
varying vec3 world;
uniform mat4 fromSun;
uniform sampler2D depthAtlas;
void main(){
  vec3 p=(fromSun*vec4(world,1.)).xyz*.5+.5;
  float shade=step(texture2D(depthAtlas,p.xy).r,p.z-.00059)*
     (1.-smoothstep(.37,.49,max(abs(p.x-.5),abs(p.y-.5))));
  gl_FragColor=vec4(colour*mix(vec3(1.),vec3(.52,.59,.68),shade),1.);
}`;
const bands=[.52,.88,1.33,1.97,2.9,4.3,6.2,9.4];
const extent=[.29,.41,.54,.76,1.16,1.53,2.4,3.6];
const segment=12;

function seeds(initial){
  let value=initial|0;
  return ()=>{
    value=(Math.imul(value,1664525)+1013904223)|0;
    return (value>>>0)/4294967296;
  };
}
function tuft(low){
  const vertices=[],rand=seeds(137);
  const n=low?8:14;
  for(let i=0;i<n;i++){
    const a=i*2.4,r=rand()*.57,x=Math.cos(a),z=Math.sin(a);
    const h=.51+.63*rand(),w=.036+.048*rand(),k=r+.05+.17*rand();
    const l=[x*r+z*w,-.15,z*r-x*w],b=[x*r-z*w,-.15,z*r+x*w];
    const tip=[x*(k+.27),h,z*(k+.27)];
    if(low)vertices.push(...l,...b,...tip);
    else{
      const u=[x*k+z*w*.56,h*.53,z*k-x*w*.56];
      const v=[x*k-z*w*.56,h*.53,z*k+x*w*.56];
      vertices.push(...l,...b,...u,...u,...b,...v,...u,...v,...tip);
    }
  }
  return new THREE.Float32BufferAttribute(vertices,3);
}

export function addVerge(field,verge,options,uniforms){
  const {scene,low,east,north,heightAt}=options;
  const root=new THREE.Group();
  root.name='Surveyed green verges';
  scene.add(root);
  const grass=new THREE.ShaderMaterial({uniforms,vertexShader,fragmentShader,side:THREE.DoubleSide});
  const tiles=new Map();
  const patch=tuft(low);
  const course=field.info;
  const distance=course.length/(verge.length/2-1);
  function grow(tile){
    const rand=seeds(67+4721*tile);
    const locations=[],tones=[];
    for(let j=0;j<segment;j++){
      const i=tile*segment+j,d=i*distance;
      if(i<0||d>=course.length)continue;
      const p=center(field,d),a=center(field,d-1.5),b=center(field,d+1.5);
      const dx=b.x-a.x,dz=b.z-a.z,mag=Math.hypot(dx,dz)||1;
      for(let k=0;k<2;k++){
        const bits=verge[2*i+k];
        if(!bits)continue;
        for(let band=0;band<(low?6:8);band++){
          if(!(bits&(1<<band)))continue;
          const count=low?3:band<5?8:6;
          for(let t=0;t<count;t++){
            const across=(p.width+bands[band]+(rand()-.5)*extent[band])*(k?1:-1);
            const along=(t+rand())/count-.5;
            const x=p.x+(along*dx-across*dz)/mag;
            const z=p.z+(along*dz+across*dx)/mag;
            const y=heightAt(east+x,north-z);
            if(!Number.isFinite(y)||Math.abs(y-p.y)>bands[band]*1.25+.25)continue;
            const angle=rand()*Math.PI*2;
            const scale=(.072+rand()*.19)*Math.min(1,.63+.33*bands[band]);
            locations.push(x,y-.014,z,scale);
            tones.push(Math.cos(angle),Math.sin(angle),rand()*.83,.81+.31*rand());
          }
        }
      }
    }
    if(!locations.length)return null;
    const g=new THREE.InstancedBufferGeometry();
    g.setAttribute('position',patch);
    g.setAttribute('base',new THREE.InstancedBufferAttribute(new Float32Array(locations),4));
    g.setAttribute('tone',new THREE.InstancedBufferAttribute(new Float32Array(tones),4));
    g.instanceCount=locations.length/4;
    const p=center(field,(tile+.5)*segment*distance);
    g.boundingSphere=new THREE.Sphere(new THREE.Vector3(p.x,p.y,p.z),24);
    const mesh=new THREE.Mesh(g,grass);
    mesh.matrixAutoUpdate=false;
    root.add(mesh);
    return mesh;
  }
  function remove(k){
    const mesh=tiles.get(k);
    if(mesh){
      root.remove(mesh);
      mesh.geometry.dispose();
    }
    tiles.delete(k);
  }
  let previous,facing;
  return {root,update(d,way){
    const base=Math.floor(d/(segment*distance));
    if(base===previous&&way===facing)return;
    previous=base;
    facing=way;
    const ahead=low?3:4;
    const first=Math.max(0,base-(way<0?ahead:1)),last=base+(way<0?1:ahead);
    for(const k of tiles.keys())if(k<first||k>last)remove(k);
    for(let k=first;k<=last;k++)if(!tiles.has(k))tiles.set(k,grow(k));
  },dispose(){
    for(const k of tiles.keys())remove(k);
    root.removeFromParent();
    grass.dispose();
  }};
}
