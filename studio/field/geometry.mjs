// Each vertex uses local east, absolute orthometric height and local south.
// The route axis is the same geodesic distance the session and FIT exporter use.
import {place} from '../routes.mjs';

export const mapped = (id) => ['alpine','buchenegg','zurich'].includes(id);

export function decodeGround(buffer, id) {
  const size = new DataView(buffer).getUint32(0,true);
  if (size>180000 || size%4) throw Error('Invalid course header');
  const info=JSON.parse(new TextDecoder().decode(new Uint8Array(buffer,4,size)));
  const {nodes,points,faces}=info;
  if(info.format!==1 || info.id!==id || !mapped(id) || !(info.length>0) ||
    ![nodes,points,faces].every(n=>Number.isSafeInteger(n)&&n>1) ||
    buffer.byteLength!==4+size+4*(7*nodes+3*points+3*faces))throw Error('Invalid course geometry');
  const data=new Int32Array(buffer,size+4);
  let offset=0;
  function read(count,stride,output,scale){
    const out=new output(count*stride);
    for(let axis=0;axis<stride;axis++){
      let acc=0;
      for(let i=axis; i<out.length;i+=stride){
        acc+=data[offset++];
        out[i]=acc*scale;
      }
    }
    return out;
  }
  const track=read(nodes,7,Float32Array,.01), vertices=read(points,3,Float32Array,.01),
        triangles=read(faces,3,Uint32Array,1);
  return {info,track,vertices,triangles};
}

export async function loadGround(id){
  if(!mapped(id))throw Error('No survey for this course');
  const response=await fetch(new URL(`./${id}/ground.bin`,import.meta.url));
  if(!response.ok) throw Error('Terrain file unavailable');
  const stream=response.body.pipeThrough(new DecompressionStream('gzip'));
  return decodeGround(await new Response(stream).arrayBuffer(),id);
}

function cubic(a,b,c,d,t) {
  return b+.5*t*(c-a+t*(2*a-5*b+4*c-d+t*(3*(b-c)+d-a)));
}
export function center(field,d){
  const {track,info}=field;
  const max=info.nodes-1;
  const i=Math.min(max,Math.max(0,d*max/info.length)), b=Math.min(max-1,Math.floor(i)), t=i-b;
  const sample=k=>{
    const a=track[7*b+k],c=track[7*(b+1)+k];
    return cubic(b?track[7*(b-1)+k]:2*a-c,a,c,b+2<=max?track[7*(b+2)+k]:2*c-a,t);
  };
  return {x:sample(0),y:sample(1),z:sample(2),width:sample(3)};
}

// The road position after so many metres of riding, and which way the rider faces: 1 along the route line, -1
// against it. A one-way course (field.oneWay) is ridden there and back, the others lap by lap.
export function onRoad(field,ridden){
  const {meters,back}=place({length:field.info.length,oneWay:field.oneWay},ridden);
  return {d:meters,way:back?-1:1};
}

// The nearest place where the rider turns round, if it is under 15 m away. delta counts metres since that turn.
// Zürich's own line turns at Küsnacht, and a new lap turns at Bürkliplatz. One-way courses turn at both ends.
// Every ride begins facing the right way, so there is no turn at its start.
function turnNear(field,ridden){
  const {id,length}=field.info;
  const turns=field.oneWay?[[length,length,-12],[2*length,0,12]]:id==='zurich'?[[6427.7,6427.7,-12],[length,length,-12]]:[];
  const cycle=field.oneWay?2*length:length;
  for(const [at,d,before] of turns){
    const lap=Math.round((ridden-at)/cycle), delta=ridden-at-lap*cycle;
    if(lap<0||Math.abs(delta)>=15)continue;
    const end=center(field,d), start=center(field,d+before);
    const mag=Math.hypot(end.x-start.x,end.z-start.z);
    return {delta,end,ex:(end.x-start.x)/mag,ez:(end.z-start.z)/mag,rise:(end.y-start.y)/mag};
  }
  return null;
}

// At a bend the rider looks through the turn. This only changes the view.
// A camera never cuts directly between the 18 m profile sample points.
export function eyeAt(field,ridden,speed=0,reduced=false){
  const {d,way}=onRoad(field,ridden);
  const p=center(field,d),a=center(field,d-2.75*way),b=center(field,d+2.75*way);
  const tx=b.x-a.x,tz=b.z-a.z, norm=Math.hypot(tx,tz)||1;
  const f=center(field,d-3.5*way),g=center(field,d+8.5*way);
  const dx=g.x-f.x, dz=g.z-f.z, len=Math.hypot(dx,dz)||1;
  const moving=reduced?0:Math.min(1,speed*.18);
  // A survey course knows both edges of its road, and so where one rides (survey/lane.mjs).
  const line=field.beside?field.beside(d,way):Math.min(p.width*.55,1.46);
  const offset=line+moving*.01*Math.sin(d*1.3);
  const x=p.x-tz/norm*offset,z=p.z+tx/norm*offset;
  const y=p.y+1.56-line*(field.crown||.013)+moving*.003*Math.sin(d*2.6);
  const slope=(g.y-f.y)/Math.max(3,len);
  const bend=(tx*dz-tz*dx)/(len*norm);
  // Both directions share the same centreline where the rider turns round.
  // Draw a U-turn between the lanes, without changing the logged distance.
  const turn=turnNear(field,ridden);
  if(turn){
    const {delta,end,ex,ez,rise}=turn;
    const ease=t=>t*t*(3-2*t);
    const u=ease(Math.min(1,Math.max(0,.5+delta/17)));
    const theta=Math.PI*u;
    const r=1.46+1.18*Math.sin(theta);
    const forward=-Math.hypot(delta,2.64)+2.64*Math.sin(theta);
    const lateral=r*Math.cos(theta);
    const blend=ease(Math.min(1,(15-Math.abs(delta))/6));
    const mix=(a,b)=>a+(b-a)*blend;
    return {x:mix(x,end.x+ex*forward-ez*lateral),y,z:mix(z,end.z+ez*forward+ex*lateral),
      dx:mix(dx/len,ex*Math.cos(theta)+ez*Math.sin(theta)),
      dz:mix(dz/len,ez*Math.cos(theta)-ex*Math.sin(theta)),dy:mix(slope,rise*Math.cos(theta))-.047,roll:0};
  }
  return {x,y,z,dx:dx/len,dz:dz/len,dy:slope-.047,roll:-bend*moving*.19};
}

// Build a sparse lookup over near triangles so structures and trees can be
// grounded on the actual rendered triangles, including along a road cutting.
export function surfaceHeight(field) {
  const {vertices:v,triangles:t,info}=field;
  const bins = new Map();
  const coord=x=>Math.floor(x/30);
  const bucket=(x,z)=>x*2048+z;
  for(let i=0;i<t.length;i+=3){
    const a=t[i]*3,b=t[i+1]*3,c=t[i+2]*3;
    const x0=coord(Math.min(v[a],v[b],v[c])),x1=coord(Math.max(v[a],v[b],v[c]));
    const z0=coord(Math.min(v[a+2],v[b+2],v[c+2])),z1=coord(Math.max(v[a+2],v[b+2],v[c+2]));
    if(x0>200||z0>200||x1< -200||z1< -200)continue;
    for(let col=x0;col<=x1;col++)for(let row=z0;row<=z1;row++){
      const key=bucket(col,row),bin=bins.get(key);
      if(bin)bin.push(i);else bins.set(key,[i]);
    }
  }
  return function heightAt(e,n){
    const x=e-info.east,z=info.north-n;
    const candidates=bins.get(bucket(coord(x),coord(z)));
    if(!candidates)return NaN;
    for(const i of candidates){
      const a=t[i]*3,b=t[i+1]*3,c=t[i+2]*3;
      const x0=v[a],z0=v[a+2],x1=v[b]-x0,z1=v[b+2]-z0,x2=v[c]-x0,z2=v[c+2]-z0;
      const det=x1*z2-z1*x2;
      if(Math.abs(det)<1e-8)continue;
      const u=((x-x0)*z2-(z-z0)*x2)/det;
      if(u< -1e-6||u>1.000001)continue;
      const w=(x1*(z-z0)-z1*(x-x0))/det;
      if(w>= -1e-6 && w+u<=1.000001) return v[a+1]+u*(v[b+1]-v[a+1])+w*(v[c+1]-v[a+1]);
    }
    return NaN;
  };
}

// Where the bike touches the road: the same lane line as the eye, on the
// road surface, with its travel direction and the bend it is riding.
// aside: metres to the left of that line, for somebody else on the road.
export function rideAt(field,ridden,aside=0){
  const near=m=>eyeAt(field,Math.max(0,ridden+m),0,true);
  const here=near(0), a=near(-1.6), b=near(1.6);
  const ground=p=>p.y-1.56;
  const dx=b.x-a.x,dz=b.z-a.z,flat=Math.hypot(dx,dz)||1;
  const rise=(ground(b)-ground(a))/flat;
  const norm=Math.hypot(1,rise);
  const p=near(-4), q=near(4);
  const h1=Math.atan2(here.x-p.x,-(here.z-p.z)), h2=Math.atan2(q.x-here.x,-(q.z-here.z));
  let turn=h2-h1;
  turn=((turn+Math.PI)%(2*Math.PI)+2*Math.PI)%(2*Math.PI)-Math.PI;
  const span=Math.hypot(here.x-p.x,here.z-p.z)+Math.hypot(q.x-here.x,q.z-here.z);
  return {x:here.x+aside*dz/flat,y:ground(here),z:here.z-aside*dx/flat,
    heading:{x:dx/flat,z:dz/flat},
    forward:{x:dx/flat/norm,y:rise/norm,z:dz/flat/norm},
    turn:span>.01?2*turn/span:0};
}
