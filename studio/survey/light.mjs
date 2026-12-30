/**
 * Sunlight, skylight and air for every material of the surveyed landscape.
 * Colours are linear light, with 1 for white paper on level ground in the sun. show() turns them into display RGB.
 */
import * as THREE from '../vendor/three.module.js';
import { load, picture } from './squares.mjs';

/** The sun in the pictures of the plants. Every course has its own time of day, always with the sun at this height. */
export const SUN = new THREE.Vector3(-0.66, 0.986, 0.59).normalize();

// What a metre of clear air at sea level takes out of the light, and mist on top of that.
const AIR = [5.8e-6, 13.5e-6, 33.1e-6];

/** Shadows of what stands near the rider, for vertex and fragment shaders. */
export const casting = `
uniform highp sampler2DShadow castMap;
uniform mat4 castFrom;
uniform float castWide;
// Sun that gets past trees and houses to a place, seen from the camera, and how much the shadow map knows about it.
vec2 past(vec3 path,vec3 n){
  if(castWide<=0.)return vec2(1.,0.);
  vec3 q=(castFrom*vec4(cameraPosition+path+n*.05,1.)).xyz;
  vec2 e=abs(q.xy-.5)*2.;
  float know=1.-smoothstep(.84,.98,max(e.x,e.y));
  if(know<=0.)return vec2(1.,0.);
  float t=1./float(textureSize(castMap,0).x);
  float s=textureLod(castMap,q,0.)*2.;
  s+=textureLod(castMap,q+vec3(-.7,-1.2,0.)*t,0.)+textureLod(castMap,q+vec3(1.2,-.7,0.)*t,0.)+textureLod(castMap,q+vec3(.7,1.2,0.)*t,0.)+textureLod(castMap,q+vec3(-1.2,.7,0.)*t,0.);
  return vec2(s/6.,know);
}
// The same for a surface that is in the shadow map itself. Its dots are 12 to 15 cm wide, and a wall must not find
// itself in them. So the place is moved out by as much as the dots around it lie apart.
vec2 pastOwn(vec3 path,vec3 n,vec3 sun){
  float c=dot(n,sun);
  vec2 s=past(path,n*(1.+104.*castWide/float(textureSize(castMap,0).x)*sqrt(max(0.,1.-c*c))*(1.+smoothstep(.3,.05,c))));
  // Where the light only brushes along, the map is of no use at all.
  return vec2(mix(.5,s.x,smoothstep(.02,.09,c)),s.y);
}
`;

/** Grass and leaves in an aerial photo, as a camera on the ground shows them: warmer and a little brighter. */
export const verdure = `
vec3 verdure(vec3 c){
  float k=clamp(((c.g-max(c.r*.92,c.b))/max(c.g,.001)-.10)*6.,0.,1.);
  return c*mix(vec3(1.),vec3(1.25,1.16,.74),k);
}
`;

export const common = `
precision highp float;
uniform vec3 sun,direct,skylight,zenith;
uniform sampler2D airlight;
uniform float sunAt,mist,seconds,exposure,wind;
const float TURN=.15915494;
${casting}${verdure}
// How bright the sky is low above the horizon in this direction.
vec3 distance_(vec3 way){
  float u=sunAt+atan(way.x*sun.z-way.z*sun.x,dot(way.xz,sun.xz))*TURN;
  return textureLod(airlight,vec2(u,.5),0.).rgb;
}
// The sky without its clouds, as water and glass mirror it. Low down there are mostly hills.
vec3 mirrored(vec3 way){
  float up=max(way.y,0.);
  return mix(distance_(way),zenith,pow(up,.55))*mix(.42,1.,smoothstep(.01,.17,up));
}
// Noise with values from 0 to 1, and how it slopes.
float chance(vec2 i){vec3 q=fract(vec3(mod(i,1931.).xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
vec3 rippled(vec2 p){
  vec2 i=floor(p),f=fract(p),u=f*f*f*(f*(f*6.-15.)+10.),v=30.*f*f*(f*(f-2.)+1.);
  float a=chance(i),b=chance(i+vec2(1.,0.)),c=chance(i+vec2(0.,1.)),e=chance(i+1.);
  return vec3(mix(mix(a,b,u.x),mix(c,e,u.x),u.y),v*(vec2(b-a,c-a)+(a-b-c+e)*u.yx));
}
// Water: its own colour from the photo, the sky on its waves, and the sun on them. Waves too small to see one by one
// still turn the mirrored sky up and spread the glitter.
vec3 water(vec3 body,vec3 path,vec2 at,float sunny){
  float d=length(path),foot=max(length(dFdx(at)),length(dFdy(at)));
  vec3 view=path/d;
  vec2 q=mat2(.8,-.6,.6,.8)*at,g=vec2(0.);
  // Gusts darken the water in patches and lanes. From far away and low above it only the longest can be told apart.
  vec3 told=1.-smoothstep(vec3(.2),vec3(.9),foot/vec3(1100.,60.,16.));
  float gust=.5+(rippled(q/vec2(2600.,1100.)+seconds*vec2(.002,.0)).x-.5)*.7*told.x
    +(rippled(q/vec2(90.,38.)+seconds*vec2(.03,.0)).x-.5)*.55*told.y+(rippled(q/vec2(23.,11.)+seconds*vec2(.06,.0)).x-.5)*.35*told.z;
  // The smallest ripples, a few centimetres long, lean more than all others and are never seen one by one.
  float blow=wind*mix(.55,1.45,smoothstep(.2,.8,gust)),lost=.004+.024*blow/(1.+.5*blow);
#ifdef LOW
  const int WAVES=3;
#else
  const int WAVES=5;
#endif
  float long_=3.6;
  for(int k=0;k<WAVES;k++){
    // Crests lie across the wind. Small waves run slower than big ones.
    float seen=1.-smoothstep(.18,.7,foot/long_),steep=.085*blow*(k==0?.55:1.);
    if(seen>0.){
      vec2 w=rippled(q/long_*vec2(1.,.42)+vec2(-seconds*1.25*sqrt(1./long_),float(k)*17.3)).yz;
      g+=w*vec2(1.,.42)*steep*seen;
    }
    lost+=steep*steep*.30*(1.-seen*seen);
    long_*=.47;
    q=mat2(.92,.39,-.39,.92)*q;
  }
  vec3 n=normalize(vec3(-dot(g,vec2(.8,.6)),1.,-dot(g,vec2(-.6,.8))));
  // From low above the water one sees mostly the sides of the waves that lean towards the eye. They mirror the sky higher
  // up and less of it, and hide the others. That is why a lake is darker than the sky above it.
  float lean=1.25*sqrt(lost);
  vec3 back=reflect(view,n);
  back=normalize(vec3(back.x,abs(back.y)+2.*lean,back.z));
  float f=(.02+.98*pow(1.-clamp(dot(-view,n)+lean*1.2,0.,1.),5.))*(1.-lean),up=max(back.y,0.);
  // Between the clouds the sky is bluer than its mean.
  vec3 above=mix(distance_(back),zenith*vec3(.64,1.,1.22),pow(up,.35))*mix(.42,1.,smoothstep(.01,.17,up));
  // The share of the small waves that stand right to throw the sun into the eye.
  vec3 h=normalize(sun-view);
  vec2 off=h.xz/h.y+n.xz/n.y*-1.;
  float s2=lost*.5+.0008,glitter=exp(-dot(off,off)/(2.*s2))/(6.2832*s2);
  vec3 sunlit=direct/sun.y*3.1416*(.02+.98*pow(1.-clamp(dot(h,sun),0.,1.),5.))*glitter/(4.*max(-view.y,.06)*h.y*h.y*h.y*h.y);
  return body*(direct*sunny*.75+skylight)*(1.-f)+above*f+min(sunlit*sunny,vec3(6.));
}
// A colour seen through the air between it and the camera.
vec3 through(vec3 colour,vec3 path){
  float d=length(path),high=cameraPosition.y+path.y*.5;
  vec3 lost=d*(vec3(${AIR.map((v) => v.toExponential(2)).join(',')})*exp(-high/8000.)+mist*exp(-max(0.,high)/1700.));
  vec3 clear=exp(-lost);
  // The picture is exposed for the land round the rider, not for the sky.
  return colour*clear*exposure+distance_(path/max(d,.01))*(1.-clear);
}
// Light from the sky at a place. The less of it is open, the more comes from leaves and slopes in the sun, and is warmer.
vec3 shaded(float open){return mix(vec3(.345,.335,.255),skylight,.3+.7*smoothstep(.2,.85,open))*open;}
// Light on a surface. sunny: share of direct sun, open: share of open sky.
vec3 lit(vec3 n,float sunny,float open){
  vec3 sky=shaded(open),up=mix(sky,vec3(dot(sky,vec3(.3,.6,.1))),.3)*(.5+.5*n.y);
  vec3 ground=(direct+skylight)*vec3(.165,.160,.125)*(.5-.5*n.y);
  return direct*(max(0.,dot(n,sun))/sun.y*sunny)+up+ground;
}
vec3 show(vec3 light){
  vec3 over=max(light-.6,0.);
  light=min(light,.6)+.4*(1.-exp(-over/.4));
  vec3 c=mix(12.92*light,1.055*pow(max(light,1e-6),vec3(1./2.4))-.055,step(.0031308,light));
  // A little noise, so that no steps show in the sky.
  return c+(fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))))-.5)/255.;
}
`;

const skyVertex = `
out vec3 ray;
void main(){
  vec3 v=vec3(position.xy/vec2(projectionMatrix[0][0],projectionMatrix[1][1]),-1.);
  ray=(vec4(v,0.)*viewMatrix).xyz;
  gl_Position=vec4(position.xy,1.,1.);
}`;

const skyFragment = `${common}
in vec3 ray;
uniform sampler2D sky;
out vec4 colour;
void main(){
  vec3 v=normalize(ray);
  float u=sunAt+atan(v.x*sun.z-v.z*sun.x,dot(v.xz,sun.xz))*TURN;
  float high=asin(clamp(v.y,0.,1.))*4.*TURN;
  // The picture has more rows near the horizon.
  float row=(sqrt(.3025+1.8*high)-.55)/.9;
  vec3 c=textureGrad(sky,vec2(u,1.-row),vec2(0.),vec2(0.)).rgb;
  colour=vec4(mix(show(distance_(v)),c,smoothstep(-.004,.03,v.y)),1.);
}`;

/** The sky picture with its sunlight, and the uniforms that all materials share. */
export async function createLight({ mist = 3e-5, wind = 0.55, sun: way = SUN, low }) {
  const file = await load(new URL('./sky.bin', import.meta.url));
  const image = await picture(file.block('picture'), low ? [4096, 512] : 0);
  const sky = new THREE.Texture(image);
  sky.flipY = false;
  sky.generateMipmaps = false;
  sky.minFilter = THREE.LinearFilter;
  sky.wrapS = THREE.RepeatWrapping;
  sky.needsUpdate = true;
  const { air, direct, sky: ambient, sun, zenith } = file.header;
  const ring = new Uint16Array(4 * air.length);
  air.forEach((c, i) => [...c, 1].forEach((v, k) => (ring[4 * i + k] = THREE.DataUtils.toHalfFloat(v))));
  const airlight = new THREE.DataTexture(ring, air.length, 1, THREE.RGBAFormat, THREE.HalfFloatType);
  airlight.minFilter = airlight.magFilter = THREE.LinearFilter;
  airlight.wrapS = THREE.RepeatWrapping;
  airlight.needsUpdate = true;
  const uniforms = {
    sun: { value: way }, direct: { value: new THREE.Vector3(...direct) }, skylight: { value: new THREE.Vector3(...ambient) }, zenith: { value: new THREE.Vector3(...zenith) },
    airlight: { value: airlight }, sunAt: { value: sun.at }, mist: { value: mist }, seconds: { value: 0 }, exposure: { value: 1.22 }, wind: { value: wind },
    castMap: { value: null }, castFrom: { value: new THREE.Matrix4() }, castWide: { value: 0 },
  };
  const material = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3, uniforms: { ...uniforms, sky: { value: sky } },
    vertexShader: skyVertex, fragmentShader: skyFragment, depthWrite: false, depthFunc: THREE.LessEqualDepth,
  });
  const dome = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material);
  dome.frustumCulled = false;
  dome.renderOrder = 90;
  return {
    uniforms, dome,
    dispose() {
      sky.dispose();
      image.close();
      airlight.dispose();
      material.dispose();
      dome.geometry.dispose();
    },
  };
}
