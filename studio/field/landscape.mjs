/**
 * A distance-driven, rider-height view of the three bundled Swiss courses.
 * No telemetry, workout state or trainer commands are handled here.
 */
import * as THREE from '../vendor/three.module.js';
import {mapped,loadGround,onRoad,eyeAt,rideAt,surfaceHeight} from './geometry.mjs';
import {createRiders,PASSING} from '../rider.mjs';
import {createRig} from '../camera.mjs';
import {loadBuildings} from './buildings.mjs';
import {loadStreets,streetMaps,addStreets} from './street.mjs';
import {loadTrees} from './trees.mjs';
import {addVerge} from './verge.mjs';
import * as paint from './paint.mjs';

function makeLand(scene,field,material) {
  // The grid crosses cell boundaries. Share the vertex buffers and normals,
  // but cull the individual cells using their precomputed bounds.
  const all=new THREE.BufferGeometry();
  all.setAttribute('position',new THREE.BufferAttribute(field.vertices,3));
  all.setIndex(new THREE.BufferAttribute(field.triangles,1));
  all.computeVertexNormals();
  const group=new THREE.Group();
  group.name='swissALTI3D / swissALTIRegio';
  for(const [start,count,x,y,z,a,b,c] of field.info.chunks){
    const part=new THREE.BufferGeometry();
    part.setAttribute('position',all.attributes.position);
    part.setAttribute('normal',all.attributes.normal);
    part.setIndex(all.index);
    part.setDrawRange(start,count);
    part.boundingSphere=new THREE.Sphere(new THREE.Vector3((x+a)*.5,(y+b)*.5,(z+c)*.5),
       Math.hypot(a-x,b-y,c-z)*.5+1);
    const mesh=new THREE.Mesh(part,material);
    mesh.matrixAutoUpdate=false;
    group.add(mesh);
  }
  scene.add(group);
  return group;
}

function makeRoad(scene,{track,info},material){
  const group=new THREE.Group();
  group.name='Pavement';
  const step=info.length/(info.nodes-1),end=info.nodes-1;
  const sections=[];
  for(let start=0;start<end;start+=112){
    const last=Math.min(start+112,end);
    const vertices=[], uv=[], index=[], attrs=[];
    for(let i=start;i<=last;i++){
      const j=i*7,p=Math.max(0,j-7),q=Math.min(end*7,j+7);
      const x=track[j],z=track[j+2],w=track[j+3],deck=track[j+6];
      const dx=track[q]-track[p],dz=track[q+2]-track[p+2],mag=Math.hypot(dx,dz)||1;
      const shoulder=w+.29-.12*deck;
      const samples=[-shoulder-.27,-shoulder,-w+.16,0,w-.16,shoulder,shoulder+.27];
      const columns=samples.length;
      for(let k=0;k<columns;k++){
        const lateral=samples[k];
        const y=track[j+1]-.013*Math.abs(lateral)-(Math.abs(lateral)>shoulder?.223+.198*deck:0);
        vertices.push(x-lateral*dz/mag,y,z+lateral*dx/mag);
        uv.push(lateral,i*step);
        attrs.push(w,track[j+4],track[j+5],deck);
        if(i===last || k===columns-1)continue;
        const a=(i-start)*columns+k;
        index.push(a,a+1,a+columns,a+columns,a+1,a+columns+1);
      }
    }
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));
    g.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));
    g.setAttribute('crossSection',new THREE.Float32BufferAttribute(attrs,4));
    g.setIndex(index);
    g.computeBoundingSphere();
    const mesh=new THREE.Mesh(g,material);
    mesh.matrixAutoUpdate=false;
    // On the out-and-back some road stretches are shared. Use the surface
    // nearest in route distance to keep lane paint in a single direction.
    sections.push([mesh,(start+last)*.5*step]);
    group.add(mesh);
  }
  scene.add(group);
  return {group,update(d){
    if(info.id!=='zurich')return;
    for(const [mesh,m] of sections)mesh.visible=Math.abs(d-m)<880;
  }};
}

function sunlight(scene,renderer,uniforms,hidden,low) {
  // A small world-fixed depth capture covers the next bend. The structures
  // render with their own materials so that transparent foliage casts gaps.
  const size=low?768:1536, half=59;
  const target=new THREE.WebGLRenderTarget(size,size,{
    depthBuffer:true,depthTexture:new THREE.DepthTexture(size,size,THREE.UnsignedIntType)
  });
  const light=new THREE.OrthographicCamera(-half,half,half,-half,1,274);
  const axis=new THREE.Vector3();
  uniforms.depthAtlas.value=target.depthTexture;
  uniforms.texel.value=1/size;
  let last=-Infinity;
  return {
    update(field,ridden){
      if(Math.abs(last-ridden)<20)return;
      last=ridden;
      const pos=eyeAt(field,ridden+23);
      light.position.set(pos.x,pos.y,pos.z).addScaledVector(uniforms.sun.value,134);
      light.lookAt(pos.x,pos.y,pos.z);
      light.updateMatrixWorld();
      const resolution=2*half/size;
      for(const col of [0,1]){
        axis.setFromMatrixColumn(light.matrixWorld,col);
        const off=axis.dot(light.position);
        light.position.addScaledVector(axis,Math.round(off/resolution)*resolution-off);
      }
      light.updateMatrixWorld();
      uniforms.fromSun.value.multiplyMatrices(light.projectionMatrix,light.matrixWorldInverse);
      const receivers=hidden(),shown=receivers.map(m=>m.visible);
      for(const m of receivers)m.visible=false;
      renderer.setRenderTarget(target);
      try{renderer.render(scene,light);}
      finally{
        renderer.setRenderTarget(null);
        receivers.forEach((m,i)=>{m.visible=shown[i];});
      }
    },
    dispose(){target.dispose();}
  };
}

export async function createField(canvas,{profile,quality}){
  const id=profile.id;
  if(!mapped(id))throw Error('No Swiss survey for this course');
  const low=quality==='low';
  const textures=[];
  const sensor=new THREE.TextureLoader();
  const texture=async (path,tile=false)=>{
    const t=await sensor.loadAsync(new URL(path+'.webp',import.meta.url).href);
    t.flipY=false;
    if(tile)t.wrapS=t.wrapT=THREE.RepeatWrapping;
    t.anisotropy=tile?(low?2:4):1;
    textures.push(t);
    return t;
  };
  const [field,buildings,trees,roads,nearTile,farTile,surface,weather,clouds]=await Promise.all([
    loadGround(id),loadBuildings(id),loadTrees(id),loadStreets(id),
    texture('./'+id+'/valley'),texture('./'+id+'/range'),
    texture('../scenery/surfaces',true),texture('../scenery/weather',true),texture('./daylight',true)
  ]);
  clouds.wrapT=THREE.ClampToEdgeWrapping;
  const {info}=field;
  if(Math.abs(info.length-profile.length)>.5)throw Error('Course geometry revision mismatch');
  field.oneWay=profile.oneWay;
  const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(55,1,.145,23500);
  const sun=new THREE.Vector3(-.66,.986,.59).normalize();
  scene.fog=new THREE.FogExp2(0xb1c9df,.00038);
  const light=new THREE.DirectionalLight(0xffefd9,2.26);
  light.position.copy(sun);
  scene.add(light,new THREE.HemisphereLight(0xe6f2ff,0xb8b1a4,1.84));
  const options={scene,east:info.east,north:info.north,heightAt:surfaceHeight(field),low};
  const town=buildings(options),layers=[town,trees(options),addStreets(field,roads,options,surface)];
  const renderer=new THREE.WebGLRenderer({canvas,antialias:true,powerPreference:low?'low-power':'high-performance'});
  const uniforms=Object.fromEntries(Object.entries({
    ...streetMaps(roads,textures),nearTile,farTile,surface,weather,clouds,span:new THREE.Vector2(...info.valley),
    extent:new THREE.Vector2(...info.range),sun,seconds:0,texel:0,
    fromSun:new THREE.Matrix4(),depthAtlas:null
  }).map(([key,value])=>[key,{value}]));
  const materials=[];
  function shader(vertexShader,fragmentShader,extra={}){
    const m=new THREE.ShaderMaterial({uniforms,vertexShader,fragmentShader,
      defines:id==='zurich'?{LAKE:1}:{},extensions:{derivatives:true},...extra});
    materials.push(m);
    return m;
  }
  const sky=new THREE.Mesh(new THREE.PlaneGeometry(2,2),
    shader(paint.skyVertex,paint.skyFragment,{depthWrite:false}));
  sky.frustumCulled=false;
  sky.renderOrder=100;
  scene.add(sky);
  const land=makeLand(scene,field,shader(paint.landVertex,paint.landFragment));
  const road=makeRoad(scene,field,shader(paint.roadVertex,paint.roadFragment,{side:THREE.DoubleSide}));
  const verge=addVerge(field,roads.verge,options,uniforms);
  // The rider reads the same sun-depth atlas as the road, so it darkens
  // under trees and buildings. It is never drawn into that atlas itself.
  const riders=createRiders(scene,{low,shadow:[.54,.598,.697],shade:{
    uniforms:{fromSun:uniforms.fromSun,depthAtlas:uniforms.depthAtlas,texel:uniforms.texel},
    tint:[.54,.598,.697],
    glsl:`uniform mat4 fromSun;
uniform sampler2D depthAtlas;
uniform float texel;
float sceneShade(vec3 p){
  vec3 s=(fromSun*vec4(p,1.)).xyz*.5+.5;
  float w=1.-smoothstep(.388,.497,max(abs(s.x-.5),abs(s.y-.5)));
  if(w<=.001||s.z<.0||s.z>=1.)return 0.;
  vec2 grid=s.xy/texel-.5,base=(floor(grid)+.5)*texel,f=fract(grid);
  float z=s.z-.0009;
  float a=step(texture2D(depthAtlas,base).r,z);
  float b=step(texture2D(depthAtlas,base+vec2(texel,0.)).r,z);
  float c=step(texture2D(depthAtlas,base+vec2(0.,texel)).r,z);
  float d=step(texture2D(depthAtlas,base+vec2(texel)).r,z);
  return mix(mix(a,b,f.x),mix(c,d,f.x),f.y)*w;
}`}});
  const rider=riders.spawn({color:0xd52b1e}),ghost=riders.spawn({ghost:true});
  const shadow=sunlight(scene,renderer,uniforms,()=>[sky,land,road.group,verge.root,...riders.objects],low);
  const rig=createRig(),heightAt=options.heightAt;
  const floor=(x,z)=>heightAt(info.east+x,info.north-z);
  let dead=false,w=0,h=0,scale=0,clock=0;
  function render(frame={}){
    if(dead)return;
    const width=canvas.clientWidth||1,height=canvas.clientHeight||1;
    const ratio=width/height;
    const next=Math.min(globalThis.devicePixelRatio||1,low?1.45:1.8,Math.sqrt((low?970000:2360000)/(width*height)));
    if(width!==w||height!==h||scale!==next){
      w=width;h=height;scale=next;
      renderer.setSize(Math.max(1,Math.floor(w*scale)),Math.max(1,Math.floor(h*scale)),false);
      camera.aspect=ratio;
      camera.fov=Math.min(78,Math.max(36,2*Math.atan(1.055/Math.max(1.3,ratio))*180/Math.PI));
      camera.updateProjectionMatrix();
    }
    const ridden=Math.max(0,Number.isFinite(frame.distance)?frame.distance:0);
    const {d,way}=onRoad(field,ridden);
    const now=performance.now(),dt=clock?Math.min(.1,(now-clock)/1000):0;
    clock=now;
    const p=eyeAt(field,ridden,frame.speed||0,frame.reducedMotion);
    const bike=rideAt(field,ridden);
    const view=frame.view||'first';
    const eye={position:{x:p.x,y:p.y,z:p.z},target:{x:p.x+p.dx,y:p.y+p.dy,z:p.z+p.dz},roll:p.roll};
    const shot=rig.place(view,bike,eye,{dt,reduced:frame.reducedMotion||frame.still,floor,clear:town.clear,aspect:ratio,fov:camera.fov});
    camera.position.set(shot.position.x,shot.position.y,shot.position.z);
    camera.lookAt(shot.target.x,shot.target.y,shot.target.z);
    if(shot.roll)camera.rotateZ(shot.roll);
    camera.updateMatrixWorld();
    // Hide the rider only once the camera is inside the helmet.
    const hx=bike.x+bike.heading.x*.35-camera.position.x,hy=bike.y+1.45-camera.position.y,hz=bike.z+bike.heading.z*.35-camera.position.z;
    rider.setVisible(hx*hx+hy*hy+hz*hz>.55);
    rider.update({position:bike,forward:bike.forward,turn:bike.turn,speed:frame.speed,
      cadence:frame.cadence,coasting:frame.coasting,dt,sun});
    // By its place on the road, not by the metres ridden: it may well be on its way back already.
    const other=frame.ghost,at=other&&rideAt(field,other.distance,PASSING);
    ghost.setVisible(!!at&&Math.hypot(at.x-bike.x,at.z-bike.z)<400);
    if(ghost.root.visible)
      ghost.update({...other,position:at,forward:at.forward,turn:at.turn,dt,sun,camera:camera.position});
    uniforms.seconds.value=frame.reducedMotion?0:frame.time||0;
    road.update(d);
    verge.update(d,way);
    for(const layer of layers)layer.update(info.east+camera.position.x,info.north-camera.position.z,camera);
    shadow.update(field,ridden);
    renderer.render(scene,camera);
  }
  function dispose(){
    if(dead)return;
    dead=true;
    for(const layer of layers)layer.dispose();
    riders.dispose();
    verge.dispose();
    shadow.dispose();
    scene.traverse(m=>m.geometry?.dispose());
    scene.clear();
    for(const m of materials)m.dispose();
    for(const t of textures)t.dispose();
    const gl=renderer.getContext();
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);
    renderer.resetState();
    renderer.dispose();
  }
  return {render,dispose};
}
