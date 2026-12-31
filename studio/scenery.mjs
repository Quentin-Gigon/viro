/**
 * Distance-driven landscapes. One Three renderer per canvas, no frame loop or
 * DOM controls. Units are metres, +Y is up, forward is -Z. Only a small ring
 * of terrain sections travels past the viewer, even on long rides.
 *
 * Original ridgelines, skyline, foliage and clouds in ./scenery/. Surface
 * channels derived from Poly Haven CC0 asphalt_02, leafy_grass, rock_face_03.
 * All palette values and texture samples in these shaders are display RGB.
 */
import * as THREE from './vendor/three.module.js';
import {landmarks} from './landmarks.mjs';
import {createRiders,PASSING} from './rider.mjs';
import {createRig,turnRate} from './camera.mjs';
import {createPrograms} from './programs.mjs';

const { PI, sin, cos, abs, min, max, sqrt, floor } = Math;
const clamp = (x, lo, hi) => min(max(x, lo), hi);
const mod = (a, b) => a - floor(a / b) * b;
const sectionLength = 32;
const waterY = -3.25;
const roadRadius = 2.77;
// The avatar's lane line, right of the centre dashes. The first-person eye
// keeps its original line.
const riderLine = .92;

function randomStream(seed) {
  let x = seed | 0;
  return () => {
    x = (x + 0x6D2B79F5) | 0;
    let t = Math.imul(x ^ (x >>> 15), 1 | x);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// How far a ridden distance is into the vineyards, villages, woods or cobbles in the course file (`land`): 0 outside,
// 1 from 30 m into a stretch. The way back of a one-way course passes them in reverse.
// With `reach`, 1 anywhere in a stretch, falling to 0 that many metres before and after it.
function alongside({length, oneWay, land = {}}) {
  return (kind, s, reach = 0) => {
    const leg = floor(s/length), m = s-leg*length, at = oneWay && mod(leg,2) ? length-m : m, fade = reach || 30;
    let most = 0;
    for (const [a,b] of land[kind] || []) {
      most = max(most, clamp((min(a>0 ? at-a : fade, b<length ? b-at : fade)+reach)/fade, 0, 1));
    }
    return most;
  };
}

// Vineyards climb from the road in steps. Where each dry-stone wall stands and its height, in metres.
const vineWalls = [[6.6,1.4],[11.6,1.7],[17.4,1.9],[24,2.1],[31.5,2.3],[40,2.4],[50,2.4]];
function terraces(r) {
  let h = .13*(r-3.05) - max(0,r-60)*.9;
  for (const [at,rise] of vineWalls) h += rise*clamp((r-at)/.2+.5,0,1);
  return h;
}

// Elevation is local relief. Grade controls the angle of the horizon. Splitting
// these lets the simulation supply any route profile, including a direct seek.
function course(theme, profile) {
  const alpine = theme === 'alpine', hills = theme === 'buchenegg' || theme === 'hills', volcanic = theme === 'volcanic';
  const lake = !alpine && !hills && !volcanic, night = theme === 'aurora';
  const land = profile?.land ? alongside(profile) : volcanic ? () => 0 : undefined;
  const bend = alpine ? 1.18 : hills ? .96 : night ? .89 : volcanic ? .78 : 1;
  const variation = alpine ? .051 : hills ? .032 : night ? .043 : 0;
  const phase = hills ? -1.54 : night ? 2.09 : 1.26;
  const offset = s => variation ? 2.93*sin(variation*s+phase) : 0;
  const heading = s => 2.93*variation*cos(variation*s+phase);
  const climb = alpine ? 2.45 : hills ? 1.8 : 1;
  const x = s => bend * (10 * (cos(s * .032) - 1) + 3.8 * (cos(s * .049 + .5) - .878) + 10 * sin(s * .015 + .31)) + offset(s);
  const y = s => climb * (.39 * sin(s * .025 + .8) + .68 * sin(s * .01) + .12 * sin(s * .075 + 2.3));
  const slope = s => bend * (-.32 * sin(s * .032) - .1862 * sin(s * .049 + .5) + .15 * cos(s * .015 + .31)) + heading(s);
  const span = s => sqrt(1 + slope(s) ** 2);

  // Lanzarote is open country: low swells of earth, lava that froze as it broke, and a rough shore.
  function bare(s, r, d) {
    const lava = land('lava', s), out = min(1, d/18);
    let rise = .12*sin(min(PI, d*1.3)) + out*(.5*sin(s*.021 + r*.047) + .38*sin(s*.049 - r*.083)) + min(d,70)*.022;
    // Far from the road the mesh is too coarse for the small waves: they would turn into long straight ridges.
    const small = clamp((30-d)/16, 0, 1);
    if (lava) rise += lava*min(1, d/2.6)*(small*(.55*abs(sin(s*.71 + r*.93)*sin(s*.37 - r*.61))
      + .42*abs(sin(s*1.63 - r*1.21 + 1.3))) + .75*max(0, sin(s*.113 + r*.19)*sin(s*.071 - r*.137)));
    const sea = land(r<0 ? 'seaLeft' : 'seaRight', s);
    if (sea) rise += sea*(min(d,5.5)*-.09 - max(0, d-5.5)*.95 - rise*min(1, d/12));
    return rise;
  }

  function ground(s, r) {
    const h = y(s), d = max(0, abs(r) - 3.05);
    if (d === 0) return h - abs(r) * .016;
    if (r < 0 && lake) return h - .049 - max(0, d - .48) * 1.17;
    if (volcanic) return h - .049 + bare(s, r, d);
    const mound = sin(s * .044 + r * .163) * .34 + sin(s * .018 - r * .13) * .57;
    const knoll = (.38 + .62 * sin(s * .021 + 1.9)) * sin(min(PI, d * .064));
    if (r < 0) return h - .049 + min(d, 45) * ((alpine ? -.42 : -.14) + mound * .13) + 2.8 * knoll;
    const incline = alpine ? .36 + .26 * sin(s * .037 + 1.7) : hills ? .14 : .17;
    const bank = .17 * sin(min(PI, d * 1.45));
    const ridge = d < 34 ? d : 34 + 16 * (1 - Math.exp((34-d)/16)) - max(0,d-63)*.91;
    const meadow = bank + ridge * (incline + .119 * mound) + knoll * 1.22;
    const vines = land ? land('vines',s) : 0;
    return h - .049 + (vines ? meadow + (terraces(r)-meadow)*vines : meadow);
  }
  return { alpine, hills, lake, night, volcanic, land, x, y, slope, span, ground };
}

// How much of the trees' shade falls on a point, read from the sun-depth atlas that drawShadowMap() bakes.
const shadeLookup = (name, bias = .00062) => `
uniform sampler2D shadeMap;
uniform mat4 lightSpace;
uniform float slideZ, texel;
float ${name}(vec3 world) {
  vec3 p = (lightSpace * vec4(world.x,world.y,world.z-slideZ,1.)).xyz * .5 + .5;
  float w = 1.-smoothstep(.37,.498,max(abs(p.x-.5),abs(p.y-.5)));
  if (w<=0.) return 0.;
  vec2 grid=p.xy/texel-.5;
  vec2 base=(floor(grid)+.5)*texel;
  vec2 f=fract(grid);
  float z=p.z-${bias};
  float a=step(texture2D(shadeMap,base).r,z);
  float b=step(texture2D(shadeMap,base+vec2(texel,0.)).r,z);
  float c=step(texture2D(shadeMap,base+vec2(0.,texel)).r,z);
  float d=step(texture2D(shadeMap,base+vec2(texel)).r,z);
  return mix(mix(a,b,f.x),mix(c,d,f.x),f.y)*w;
}
`;
// Broken shadows painted along the road. They follow the terrain in world space and stay put when the rider stops.
const dappleLookup = (hills, bare = false) => bare ? `
float dappled(float x, float z) { return 0.; }
` : `
float dappled(float x, float z) {
  float shade = texture2D(weather,vec2(x*.025,(z+1.58*x)/48.)).r;
  float branch = texture2D(weather,vec2(x*.077,(z+1.58*x)/16.)).g;
  return ${hills ? 'smoothstep(.41,.66,shade*.68+branch*.32)' : 'smoothstep(.53,.79,shade*.79+branch*.21)*.51'};
}
`;
// What shade multiplies the ground by, and how much of it a tree's shadow brings.
const shadeTint = [.525,.641,.759], treeWeight = .94;

// A common aerial perspective ties the 3D roadside to the distant alpine layers.
const atmosphere = `
uniform float clockTime, rideZ, maxRange, snowLine;
uniform vec2 sun;
uniform sampler2D weather, surface;
#ifdef CAST_SHADOWS
${shadeLookup('treeShade')}
  float underTree(vec3 world) {
    float near = 1.-smoothstep(31.,58.,length(world-cameraPosition));
    return near>0. ? treeShade(world)*near : 0.;
  }
#endif
float square(float x) { return x*x; }
float facingSun(vec3 dir) {
  return max(0., dot(normalize(dir), normalize(vec3(sin(sun.x),sun.y,-cos(sun.x)))));
}
vec3 aerial(vec3 c, vec3 p) {
  vec3 v = p - cameraPosition;
  float d = length(v);
  float mist = 1. - exp(-d * (.0018 + d * .000004));
  float farMix = smoothstep(maxRange*.69, maxRange, d);
  #ifdef NIGHT
    vec3 haze = vec3(.085,.18,.265);
  #else
    float amber = pow(facingSun(v), 11.);
    vec3 haze = mix(vec3(.665,.777,.815), vec3(1.,.805,.57), amber);
    c += amber * vec3(.12,.055,.018) * (.38+.62*smoothstep(2.,40.,d));
  #endif
  #ifdef VOLCANIC
    // Dry air with a little dust. The plain stays in sight as far as the volcanoes.
    return mix(c, mix(vec3(.755,.735,.69), haze, amber), min(.42, mist));
  #endif
  return mix(c, haze, mix(mist, 1., farMix));
}
`;

// Equirectangular, separately lit ridges and shore. The lake reflects the same
// view with a perturbed normal and an anisotropic highlight toward the sun.
const skyVertex = `
uniform float horizonShift;
varying vec3 viewRay;
varying vec2 screenPoint;
void main() {
  vec3 viewDir = vec3(position.xy / vec2(projectionMatrix[0][0], projectionMatrix[1][1]), -1.);
  viewRay = (vec4(viewDir,0.) * viewMatrix).xyz;
  viewRay.y += horizonShift*length(viewRay.xz);
  screenPoint = position.xy;
  gl_Position = vec4(position.xy,1.,1.);
}
`;
const skyFragment = atmosphere + `
varying vec3 viewRay;
varying vec2 screenPoint;
uniform sampler2D mountains, city, clouds;
uniform vec3 disk;
uniform float peakHeight, ridgeYaw, townYaw, waterDepth;
#ifdef VOLCANIC
  uniform vec2 coast;  // 1 where the sea is on the left and on the right, less on the way there
  uniform vec4 strand; // where the shore on the left and on the right begins and ends, in metres up the road
  uniform vec3 plain;  // the colour of the land around the road
  float seaward(float angle) { return max(coast.x*smoothstep(-.02,-.24,sin(angle)),coast.y*smoothstep(.02,.24,sin(angle))); }
  float between(vec2 shore, float s) { return smoothstep(shore.x-25.,shore.x+25.,s)*(1.-smoothstep(shore.y-25.,shore.y+25.,s)); }
  // Where the level plane beside and beyond the road is water. Close by, land is always drawn over it.
  float flooded(vec3 p, float angle) {
    float side = sin(angle), close = step(-280.,p.z)*(1.-smoothstep(45.,75.,abs(p.x-cameraPosition.x)));
    return max(close*smoothstep(0.,.1,max(coast.x,coast.y)),
      max(smoothstep(0.,-.06,side)*between(strand.xy,-p.z),smoothstep(0.,.06,side)*between(strand.zw,-p.z)));
  }
#endif
// Angles run from straight up the road, positive to the right. behind() counts from straight back instead.
float ahead(float angle) { return mod(angle+3.14159265,6.2831853)-3.14159265; }
float behind(float angle) { return mod(angle,6.2831853)-3.14159265; }
// The painted panorama covers the half ahead. Taper the last few degrees of an ultrawide view into it.
float frontU(float angle) {
  float edge = max(0.,abs(angle)-1.38);
  float mapped = min(abs(angle),1.38)+.2*(1.-exp(-edge/.2));
  return .5+sign(angle)*mapped/3.2;
}
// The half behind shows its right-hand end once more, turned round, wider and lower, so that a camera that looks back
// meets other peaks. The shore there only has the houses from the edge of town, back and forth, and none of the churches.
float rearU(float angle) { return .745-.24*sin(clamp(angle*.75,-1.5707963,1.5707963)); }
float shoreU(float angle) { return .62+.36*abs(fract(angle*.434+.33)*2.-1.); }
vec4 ridge(float u, float y, float size) {
  #if defined(ALPINE) || defined(NIGHT)
    // This atlas extends beneath the horizon to a second wooded valley.
    float v = (.25 + .7*(y>0. ? y/size : y)/peakHeight)/.9;
  #else
    float v = y/(size*peakHeight);
  #endif
  // The highest peak touches the top of its picture. Nothing stands above it.
  return texture2D(mountains,clamp(vec2(u,v),vec2(.001),vec2(.999)))*(1.-smoothstep(.98,.999,v));
}
// Beside the rider, where the two halves meet, the ridges of both run out into foothills.
vec4 ridges(float angle, float y) {
  float front = ahead(angle), back = behind(angle), side = abs(front);
  float low = max(smoothstep(.95,1.5,side)*step(side,1.5707963),smoothstep(.95,1.5,abs(back))*step(1.5707963,side));
  float crag = low>0. ? .5*low*(texture2D(weather,vec2(angle*1.27323954,.37)).r-.5) : 0.;
  vec4 c = vec4(0.);
  #ifdef VOLCANIC
    // The volcanoes run out into the sea. Beside the rider they are smaller, and meet behind them.
    float inland = 1.-seaward(angle);
    if (side<1.75) c = ridge(frontU(front),y,max(.001,inland*mix(1.,.5,smoothstep(.95,1.5,side))))*(1.-smoothstep(1.4,1.75,side));
    if (side>1.1) c += ridge(rearU(back),y,max(.001,inland*mix(.86,.5,smoothstep(.95,1.5,abs(back)))))*smoothstep(1.1,1.4,side)*(1.-c.a);
    return c*smoothstep(.01,.06,inland);
  #endif
  if (side<1.75) c = ridge(frontU(front),y,mix(1.,.28,smoothstep(.95,1.5,side))+crag)*(1.-smoothstep(1.4,1.75,side));
  if (side>1.1) c += ridge(rearU(back),y,mix(.86,.28,smoothstep(.95,1.5,abs(back)))+crag)*smoothstep(1.1,1.4,side)*(1.-c.a);
  return c;
}
float hash(vec2 p) {
  vec2 q = fract(p * vec2(.317897,.768319) + p.yx * vec2(.11349,.22411));
  float seed = dot(q*19.+q.yx,q+vec2(.152,1.671));
  return fract((seed*3.193+7.07)*fract(seed));
}
#ifdef NIGHT
float stars(vec2 sky, float scale, float threshold) {
  vec2 p = sky*scale;
  vec2 k = floor(p);
  float brightness = hash(k);
  vec2 delta = fract(p)-.17-vec2(hash(k+19.73),hash(k+8.1))*.66;
  float size = mix(.047,.16,hash(k+5.8));
  return smoothstep(threshold, 1., brightness) * exp(-dot(delta,delta)/(size*size));
}
vec3 aurora(vec2 sky, float f, float phase, float h) {
  float t = clockTime*.054;
  float x = sky.x * f + phase - sky.y * .24;
  float fold = sin(x*3.+t + .34*sin(x*9.1-t*.45));
  float base = h + .072*fold + .028*sin(7.4*x+t*.61) + .012*sin(x*13.7+phase+t);
  float offset = sky.y - base;
  float n = texture2D(weather,vec2(.253*x+.06*t,.43+phase-.021*t)).r;
  float rays = texture2D(weather,vec2(.83*x+.055*n-.04*t,.54+sky.y*.031)).g;
  float curtain = smoothstep(-.032,.014,offset+n*.025) * exp(-max(0.,offset)*(6.8-2.3*n));
  float light = curtain * (.32+.68*n) * (.49+.83*rays) * (.72+.28*fold);
  vec3 gradient = mix(vec3(.045,1.,.65),vec3(.1,.77,.92),smoothstep(.024,.121,offset));
  gradient = mix(gradient, vec3(.58,.24,1.), smoothstep(.126,.237,offset));
  return gradient*light + vec3(.21,.076,.43)*exp(-square((offset-.21)*6.7))*.32;
}
vec3 curtains(vec2 sky) { return aurora(sky,1.35,.11,.225)*.95 + aurora(sky,1.72,1.7,.368)*.63; }
#endif
vec3 horizon(vec2 a, float reflection) {
  float e = max(0.,a.y);
  #ifdef HILLS
    // Compress the lower wooded slopes into the valley floor.
    float valley = .123;
    e = a.y > valley ? a.y : valley * exp((a.y-valley)/valley);
    // Patterns repeat a whole number of times all the way round, or they would not meet straight behind.
    float contour = texture2D(weather,vec2(a.x*.31830989,a.y*.51)).r;
    e += (contour-.5)*.036*(1.-smoothstep(-.18,.017,a.y));
  #endif
  float diskR = length((screenPoint - disk.xy) * vec2(disk.z, 1.))*.5;
  float r = length((a-sun)*vec2(.98,1.));
  vec4 range = ridges(a.x+ridgeYaw,e>0. ? e : a.y);
  #ifdef NIGHT
    vec3 sky = mix(vec3(.132,.245,.39),vec3(.016,.032,.117),smoothstep(.03,.58,e));
    float dust = texture2D(weather, a*vec2(.47746483,.91)).r;
    sky += vec3(.07,.064,.12)*dust*exp(-square((e+.22*sin(a.x)-.4)*7.4));
    sky += min(1.,stars(a,97.,.929)*1.45+stars(a,232.,.976)) * vec3(.93,.95,1.);
    // The curtains never repeat, so straight behind their two ends fade into each other.
    vec3 glow = curtains(a);
    float end = smoothstep(2.64159265,3.64159265,abs(a.x));
    if (end>0.) glow = mix(glow,curtains(vec2(a.x-sign(a.x)*6.2831853,a.y)),end);
    sky += glow;
    sky += vec3(.41,.62,.92)*(.34*exp(-r*21.)+.115*exp(-r*5.2));
    sky = mix(sky, vec3(.98,.995,1.), 1.-smoothstep(.017,.0185,diskR));
    float lum = dot(range.rgb,vec3(.25,.55,.2));
    range.rgb = range.a*vec3(.012,.039,.112)+lum*lum*vec3(.33,.51,.67);
  #else
    #if defined(ALPINE) || defined(VOLCANIC)
      vec3 sky = mix(vec3(.95,.897,.778),vec3(.105,.452,.722),smoothstep(.04,.61,e));
    #else
      vec3 sky = mix(vec3(1.,.807,.619),vec3(.119,.472,.706),smoothstep(.057,.55,e));
    #endif
    float drift = .036*sin(clockTime*.0022)+.011*sin(clockTime*.0051);
    float rear = smoothstep(1.2,1.9,abs(ahead(a.x))), row = clamp(e*1.31,.002,.999);
    vec3 cloud = mix(
      texture2D(clouds,vec2(.05+.90*frontU(ahead(a.x))+drift,row)).rgb,
      texture2D(clouds,vec2(.05+.90*rearU(behind(a.x))+drift,row)).rgb,rear);
    vec3 pale = mix(vec3(.545,.627,.731),vec3(1.,.973,.897),cloud.g);
    pale += vec3(.15,.046,-.034)*exp(-r*3.8);
    sky = mix(sky,pale,cloud.r*.89);
    sky = mix(sky,vec3(1.,.691,.381),.61*exp(-r*4.6));
    sky += vec3(.19,.10,.056)*exp(-r*8.);
    sky = mix(sky,vec3(1.,.988,.828),1.-smoothstep(.022,.0235,diskR));
  #endif
  vec3 c = sky*(1.-range.a)+range.rgb;
  #ifdef HILLS
    vec2 q = vec2(a.x*1.11408460,a.y*2.26);
    vec3 noise = texture2D(weather,q).rgb;
    float ridge = -.035+.028*sin(9.*a.x)+.058*(contour-.5)+.007*noise.b;
    vec3 forest = mix(vec3(.099,.268,.259),vec3(.397,.512,.288),noise.g);
    forest *= .84+.21*contour+.18*noise.b;
    forest = mix(forest, vec3(.66,.77,.815), .46+.1*sin(7.*a.x));
    c = mix(c, vec3(.661,.76,.797),.57*(1.-smoothstep(-.086,.043,a.y)));
    c = mix(c,forest,1.-smoothstep(ridge-.003,ridge+.001,a.y));
    vec3 valleyColor = mix(vec3(.406,.587,.305),vec3(.763,.698,.406),noise.r);
    float stream = .009 + .023*sin(17.*a.x) + .018*sin(7.*a.x);
    float river = 1.-smoothstep(.002,.005,abs(a.y+.132+stream));
    valleyColor = mix(valleyColor,vec3(.291,.703,.707),river);
    c = mix(c,mix(valleyColor,vec3(.717,.805,.86),.48),1.-smoothstep(-.146,-.086,a.y));
  #endif
  #ifdef CITY
    // The old town lies ahead. Behind the rider only villages line the shore.
    float shore = a.x+townYaw, past = smoothstep(1.35,1.7,abs(ahead(shore))), roof = clamp(e*6.55,.004,.997);
    vec4 port = mix(texture2D(city,vec2(frontU(ahead(shore)),roof)),texture2D(city,vec2(shoreU(behind(shore)),roof)),past);
    port.rgb = mix(port.rgb, vec3(.89,.817,.696)*port.a, .27+.14*reflection);
    c = c*(1.-port.a)+port.rgb;
  #endif
  #ifndef NIGHT
    c += vec3(.165,.067,.021)*exp(-r*4.5) + vec3(.175,.126,.087)*exp(-r*21.);
    c += vec3(.025,.013,.004)*exp(-abs(a.x-sun.x)*22.);
  #endif
  return c;
}
void main() {
  vec3 ray = normalize(viewRay);
  float elevation = ray.y/length(ray.xz);
  // Measured from where the camera looks, so that the angle never jumps inside the picture.
  vec2 look = vec2(-viewMatrix[0][2],viewMatrix[2][2]), way = vec2(ray.x,-ray.z);
  float azimuth = atan(look.x,look.y)+atan(way.x*look.y-way.y*look.x,dot(way,look));
  vec2 a = vec2(azimuth,elevation);
  #if defined(LAKE) || defined(VOLCANIC)
    float waterline = -waterDepth/612.;
    a.y -= waterline;
    // Sample a few pixels beyond the shore. The skyline and its reflection
    // share one mip lookup, keeping derivatives defined across the waterline.
    float n = 0., ripple = .5, spec = .5;
    if (a.y < .012) {
      vec2 world = ray.xz * (waterDepth/max(-ray.y,.001)) + vec2(cameraPosition.x,-rideZ);
      vec2 w = vec2(world.x*.097+world.y*.015625,world.y*.078125+world.x*.006);
      float t = clockTime*.022;
      float swell = texture2D(weather,w*.25-vec2(t*.61,t*.23)).r;
      ripple = texture2D(weather,w+vec2(t*.12,t*.55)).g;
      float froth = texture2D(weather,w*vec2(1.5,1.875)-vec2(.18*t,t*.35)).b;
      n = (swell*.71+ripple*.69+froth*.28)-.84;
      spec = texture2D(weather,w*vec2(2./3.,.625)+swell*.031+t*.11).g;
    }
    float amp = mix(.038,.175,smoothstep(.0,.19,-a.y))*smoothstep(0.,.009,-a.y);
    vec2 reflected = vec2(a.x+amp*(ripple-.5)*.5,abs(a.y-n*amp));
    vec3 lake = horizon(reflected,1.-step(0.,a.y));
    if (a.y < 0.) {
      float angle = a.x-sun.x;
      float beam = exp(-square(angle*9.8));
      float glitter = smoothstep(.18,.46,n+.48*(spec-.5)+.075*beam)*beam;
      #ifdef NIGHT
        vec3 water = mix(vec3(.019,.086,.169),lake,.53);
        water += vec3(0.,.17,.167)*(.18+n) + vec3(.42,.66,.84)*glitter;
      #else
        #ifdef VOLCANIC
          // The Atlantic, turquoise only in the shallows.
          vec3 water = mix(vec3(.0,.235,.44),vec3(.03,.51,.60),smoothstep(.07,.42,-a.y));
        #else
          vec3 water = mix(vec3(.0,.435,.5),vec3(.005,.668,.62),smoothstep(.032,.36,-a.y));
        #endif
        water = mix(water,lake,.23+.53*exp(a.y*21.));
        water += n*vec3(.12,.24,.21);
        water = mix(water,vec3(1.,.822,.49),.49*beam*(.96+1.72*n));
        water += vec3(1.,.879,.659)*glitter*.94;
      #endif
      lake = water;
      #ifdef VOLCANIC
        // Inland the same plane is dry, and runs to the foot of the volcanoes.
        vec3 p = cameraPosition+ray*(waterDepth/max(-ray.y,.001));
        float patches = (texture2D(weather,vec2(p.x,p.z-rideZ)*.004).r-.5)*exp(-length(p.xz)*.004);
        lake = mix(aerial(plain*(1.+.5*patches),p),lake,flooded(p,a.x));
      #endif
    }
    gl_FragColor = vec4(lake,1.);
  #else
    gl_FragColor = vec4(horizon(a,0.),1.);
  #endif
}
`;

// Settle the most distant mesh into the haze before a section is retired.
const farTerrain = `
float farY(vec3 p,float limit) {
  float f=smoothstep(limit*.62,limit*.96,length(p-cameraPosition));
  return p.y-max(0.,p.y+3.)*f;
}
`;
const groundVertex = farTerrain + `
uniform float maxRange;
varying vec2 track;
varying vec3 world;
varying vec3 tint;
attribute vec3 pigment;
#ifdef COBBLES
  attribute vec2 offset;
  varying float cobbles;
#endif
#ifdef VOLCANIC
  attribute vec2 offset;
  varying float lava;
#endif
void main() {
  vec4 p = modelMatrix * vec4(position,1.);
  p.y = farY(p.xyz,maxRange);
  world = p.xyz;
  tint = pigment;
  #ifdef COBBLES
    cobbles = offset.x;
  #endif
  #ifdef VOLCANIC
    lava = offset.x;
  #endif
  track = uv;
  gl_Position = projectionMatrix * viewMatrix * p;
}
`;

const groundFragment = atmosphere + `
varying vec3 tint, world;
uniform vec3 rider;
varying vec2 track;
const float verge = ${roadRadius};
#ifdef VOLCANIC
  varying float lava;
#endif
#ifdef COBBLES
  varying float cobbles;
  // Granite cubes laid in arcs. Beyond a few metres they blur into one grey.
  vec3 setts(float x, float z) {
    float arc = fract(x*.8+.5)-.5;
    vec2 q = vec2(x,z-1.5*arc*arc)/.115;
    q.x += .5*mod(floor(q.y),2.);
    vec2 e = abs(fract(q)-.5);
    float blur = max(fwidth(x),fwidth(z))/.115;
    float shade = fract(sin(dot(floor(q),vec2(12.9898,78.233)))*43758.5453);
    float joint = smoothstep(.39,.39+max(.1,blur),max(e.x,e.y)+.35*e.x*e.y);
    return vec3(.49,.483,.466)*mix(mix(.82+.36*shade,.42,joint),.88,smoothstep(.3,.95,blur));
  }
#endif
#if defined(HILLS)
${dappleLookup(true)}
#elif defined(VOLCANIC)
${dappleLookup(false,true)}
#else
${dappleLookup(false)}
#endif
float strip(float delta, float width) {
  float aa = clamp(fwidth(delta)*.55,.001,.37);
  return 1.-smoothstep(width-aa,width+aa,abs(delta));
}
float shadowAt(float x, float z) {
  // Project the lakeside railing and reflectors down-sun onto the shoulder.
  float beam = x+3.29;
  #ifdef LAKE
    float s = mod(z+beam*1.51+2.,4.)-2.;
    float post = strip(s,.062)*smoothstep(-.04,.015,beam)*(1.-smoothstep(1.38,1.48,beam));
    return max(post,max(strip(beam-1.26,.049),strip(beam-.75,.017))*.94);
  #elif defined(HILLS)
    beam = x+3.58;
    float s = mod(z+beam*1.56+2.,4.)-2.;
    float post = strip(s,.073)*smoothstep(-.05,.03,beam)*(1.-smoothstep(1.49,1.62,beam));
    return .58*max(post,max(strip(beam-1.32,.071),strip(beam-.66,.064)));
  #else
    return 0.;
  #endif
}
void main() {
  float x = track.x, z = track.y;
  float r = abs(x);
  float d = length(world - cameraPosition);
  vec2 p = track;
  vec2 fieldUV = vec2(x*.031, z*.02083333);
  vec3 grain = texture2D(weather,fieldUV).rgb;
  vec3 blades = texture2D(surface, p*vec2(.1875,.16666667)).rgb;
  vec3 fleck = texture2D(surface, p*vec2(-.459,.41666667)+.257).rgb;
  vec3 c;
  #ifdef NIGHT
    float lamp = exp(-square((mod(z,32.)-16.)*.19)-square((x-3.)*.32));
  #endif
  #ifdef CAST_SHADOWS
    float shadow = underTree(world);
  #else
    float shadow = shadowAt(x,z);
  #endif
  #if defined(LAKE) || defined(VOLCANIC)
    if (world.y < -3.25) discard;
  #endif
  float bits = fleck.r-.5;
  // Solid road edges and worn Swiss broken centre line. Integrate over
  // the pixel footprint to keep distant markings from shimmering.
  float wear = (grain.b-.5)*.014 + .024*bits;
  float line = strip(r-(verge-.205)+wear,.052);
  float phase = mod(z+2.4,8.)-4.;
  float dash = 1.-smoothstep(1.46,1.55+min(fwidth(z),1.),abs(phase));
  dash = mix(dash,.37,smoothstep(.43,2.5,fwidth(z)));
  line = max(line,strip(x+wear,.052)*dash);
  #ifdef COBBLES
    line *= step(cobbles,.5);
  #endif
  if (r < verge+.60) {
    float asphalt = blades.r-.5;
    float rough = asphalt*.64+bits*.47+(grain.g-.5)*.117;
    float trackWear = (1.-smoothstep(.05,.51,abs(abs(r-1.32)-.68)));
    float seam = exp(-abs(r-2.53+grain.b*.024)*16.);
    float edge = smoothstep(verge-.39,verge+.012,r);
    float head = facingSun(world-cameraPosition);
    float scatter = max(0., dot(normalize(world-cameraPosition),vec3(0.,0.,-1.)));
    #ifdef NIGHT
      c = vec3(.072,.107,.159)+vec3(.09,.126,.176)*rough;
      c += vec3(.07,.153,.187)*pow(scatter,9.)*(.38+grain.r*.56);
      c += vec3(.207,.125,.065)*lamp + vec3(.33,.205,.097)*lamp*rough;
      float headlight = exp(-square((length(world-rider)-5.8)*.158) - square((x-.54)*.55));
      c += vec3(.121,.154,.19)*headlight*(.88+rough);
    #else
      c = vec3(.283,.293,.314)+vec3(.24,.244,.249)*rough;
      #ifdef COBBLES
        if (cobbles>.5) c = setts(x,z)*(1.+.3*bits+.4*(grain.g-.5));
      #endif
      c += vec3(.17,.144,.102)*pow(head,5.) * (.76+rough);
      c += vec3(.063,.077,.093)*smoothstep(3.,24.,d);
      c -= vec3(.022,.02,.016)*trackWear;
      c -= .027*seam;
    #endif
    c -= .043*edge;
    #ifdef NIGHT
      vec3 paint = vec3(.57,.695,.766) + lamp*vec3(.22,.1,.035);
    #else
      vec3 paint = vec3(.963,.932,.837);
    #endif
    c = mix(c,paint, line*clamp(.88+asphalt*.88+bits*.32,.25,1.));
    float chips = blades.g*.46 + fleck.b*.54;
    #ifdef NIGHT
      vec3 sand = mix(vec3(.129,.167,.206),vec3(.47,.604,.712),chips);
    #else
      vec3 sand = mix(vec3(.263,.237,.2),vec3(.778,.733,.629),chips);
    #endif
    float gravel = smoothstep(verge-.064,verge+.034,r+(grain.g-.48)*.12+bits*.172);
    c = mix(c,sand,gravel);
  }
  if (r > verge+.07) {
    float grass = (blades.g-.5)*.83 + (fleck.g-.5)*.84 + (grain.r-.5)*.54;
    vec3 turf = tint * (1.+grass*.57);
    #ifdef ALPINE
      float stones = smoothstep(.57,.74,grain.g*.57+blades.b*.41+.08*smoothstep(4.,8.,r));
      turf = mix(turf,vec3(.51,.48,.429)*(.54+blades.b),stones);
      float crest = smoothstep(.47,.78,grain.r*.75+grain.g*.21+.11*blades.b+.18*snowLine);
      vec3 scree = vec3(.54,.509,.469)*(.54+.85*blades.b);
      turf = mix(turf,scree,.57*snowLine);
      turf = mix(turf,vec3(.865,.912,.925)*(.95+.086*blades.r),snowLine*crest);
    #endif
    #ifdef NIGHT
      turf = vec3(.393,.545,.699)*(.91+grass*.28)+lamp*vec3(.527,.19,.024);
    #endif
    #ifdef VOLCANIC
      // Bare earth and gravel, or slabs of black lava with grey lichen. Each slab catches the light its own way.
      float stone = blades.b*.55+fleck.b*.45;
      turf = tint*(.66+.46*stone+.42*(grain.r-.5)+.16*bits);
      vec3 slab = normalize(cross(dFdx(world),dFdy(world)));
      float lit = .62+.75*abs(dot(slab,normalize(vec3(sin(sun.x),sun.y+.55,-cos(sun.x)))));
      vec3 rubble = mix(vec3(.105,.098,.103),vec3(.415,.375,.352),stone*stone*1.35)*lit;
      rubble = mix(rubble,vec3(.53,.535,.43)*lit,.45*smoothstep(.52,.8,grain.g*.62+fleck.b*.46));
      turf = mix(turf,rubble,lava);
    #endif
    #ifdef LAKE
      vec3 quay = vec3(.411,.403,.375) * (.61+.74*blades.b);
      #ifdef NIGHT
        quay *= vec3(.27,.4,.62);
      #endif
      if (x < -3.44) turf = quay;
    #endif
    float edge = smoothstep(verge+.083,verge+.445,r+(grain.g-.5)*.29+(blades.g-.5)*.48);
    if (r >= verge+.56) c = turf;
    else c = mix(c,turf,edge);
  }
  #ifdef VOLCANIC
    // The swell breaks in a line of foam.
    float swash = .11*sin(clockTime*.8+z*.21+x*.3)+.42*(grain.r-.5)+.3*(fleck.g-.5);
    c = mix(c,vec3(.93,.955,.94),smoothstep(-2.72,-3.02,world.y-swash));
  #endif
  #ifndef NIGHT
    c = mix(c, c*vec3(${shadeTint})+vec3(.009,.014,.02), max(dappled(x,z),shadow*${treeWeight}));
  #endif
  gl_FragColor = vec4(aerial(c,world),1.);
}
`;

const objectVertex = farTerrain + `
uniform float maxRange;
attribute vec3 pigment;
varying vec3 tint, world;
void main() {
  vec4 p = modelMatrix * vec4(position,1.);
  p.y = farY(p.xyz,maxRange);
  tint = pigment;
  world = p.xyz;
  gl_Position = projectionMatrix*viewMatrix*p;
}
`;
const objectFragment = atmosphere + `
varying vec3 tint, world;
void main() {
  vec3 c = tint;
  vec2 q = vec2(world.x-world.z+rideZ,world.y);
  vec3 f = texture2D(surface,q*.28125).rgb;
  if (c.r<0.) {
    vec3 n = abs(normalize(cross(dFdx(world),dFdy(world))));
    vec2 p = n.x>max(n.y,n.z) ? vec2(world.z-rideZ,world.y) :
      n.y>n.z ? vec2(world.x,world.z-rideZ) : world.xy;
    float stone = texture2D(surface,p*.25).b;
    c = abs(c)*(.52+.74*stone+.22*f.b);
  } else {
    c *= .919+.162*f.b;
    float wood = smoothstep(.085,.26,c.r-c.b);
    float grain = texture2D(weather,q*vec2(.05208333,.623)).g;
    c *= 1.+.24*wood*(grain-.5);
  }
  #ifdef NIGHT
    if (tint.r > 1.1) c = min(tint,vec3(1.));
    else {
      float l = dot(c,vec3(.28,.59,.13));
      c = vec3(.047,.094,.171)*.46 + c*vec3(.26,.365,.593)+l*vec3(.062,.134,.161);
    }
  #endif
  gl_FragColor = vec4(aerial(c,world),1.);
}
`;

const foliageVertex = farTerrain + `
attribute vec3 pigment;
attribute vec2 offset;
uniform float clockTime, maxRange, wind, snowLine;
varying vec3 tint, world;
varying vec2 atlas;
varying float canopy;
void main() {
  vec3 p = (modelMatrix*vec4(position,1.)).xyz;
  vec2 dir = p.xz-cameraPosition.xz;
  float distanceTo = length(dir);
  vec2 across = vec2(-dir.y,dir.x)/max(.01,distanceTo);
  float fade = 1.-smoothstep(maxRange*.68,maxRange*.92,distanceTo);
  #ifdef DEPTH_CAPTURE
    across=normalize(vec2(viewMatrix[0][0],viewMatrix[2][0]));
    fade=1.;
  #else
    p.y=farY(p,maxRange);
  #endif
  #ifdef GRASS
    fade = 1.-smoothstep(38.,68.,distanceTo);
    p.x += wind*.042*offset.y*sin(clockTime*1.45+p.x*.42+pigment.g*7.);
  #endif
  #ifdef ALPINE
    #ifdef GRASS
      fade *= 1.-smoothstep(.075,.714+.158*pigment.b,snowLine);
    #else
      fade *= 1.-smoothstep(.01+.12*pigment.b,.74+.25*pigment.r,snowLine);
    #endif
  #endif
  p.xz += offset.x*across*fade;
  p.y += offset.y*fade;
  world = p;
  tint = pigment;
  atlas = uv;
  canopy = offset.y;
  gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);
}
`;
const foliageFragment = atmosphere + `
uniform sampler2D sprite;
varying vec3 tint,world;
varying vec2 atlas;
varying float canopy;
void main() {
  vec4 pixel=texture2D(sprite,atlas);
  if (pixel.a<.39) discard;
  vec3 c = pixel.rgb/max(.001,pixel.a)*tint;
  #ifdef GRASS
    #ifdef VOLCANIC
      vec3 foot = vec3(.45,.36,.25);
    #else
      vec3 foot = vec3(.505,.559,.255);
    #endif
    c = mix(foot,c,.3+.68*smoothstep(.075,.208,canopy));
    #ifdef CAST_SHADOWS
      c *= 1.-underTree(world)*vec3(.46,.37,.26);
    #endif
  #endif
  #ifdef NIGHT
    float l=dot(c,vec3(.24,.68,.08));
    float snow = smoothstep(.27,.61,l);
    c = vec3(.009,.024,.07) + vec3(.093,.217,.31)*l + vec3(.416,.554,.669)*snow;
  #endif
  gl_FragColor=vec4(aerial(c,world),1.);
}
`;

// Static indexed batches per section keep the number of draw calls independent
// of the number of plant, architecture and road furniture details.
class Batch {
  constructor() {
    this.xyz = [];
    this.tint = [];
    this.st = [];
    this.off = [];
    this.faces = [];
  }
  vertex(x, y, z, c, light = 1) {
    this.xyz.push(x, y, z);
    this.tint.push(c[0]*light,c[1]*light,c[2]*light);
  }
  quad(a, b, c, d, paint, scale = 1) {
    const i = this.xyz.length / 3;
    this.vertex(...a, paint, scale);
    this.vertex(...b, paint, scale);
    this.vertex(...c, paint, scale);
    this.vertex(...d, paint, scale);
    this.faces.push(i,i+1,i+2,i,i+2,i+3);
  }
  tri(a, b, c, paint, scale = 1) {
    const i = this.xyz.length / 3;
    this.vertex(...a, paint, scale);
    this.vertex(...b, paint, scale);
    this.vertex(...c, paint, scale);
    this.faces.push(i,i+1,i+2);
  }
  card(x, y, z, w, h, tint, u, v, du, dv) {
    const i = this.xyz.length/3, ux = .001 * Math.sign(du);
    for (let n=0;n<4;n++) this.vertex(x,y,z,tint);
    this.off.push(-w*.5,0,w*.5,0,w*.5,h,-w*.5,h);
    this.st.push(u+ux,v+.001,u+du-ux,v+.001,u+du-ux,v+dv-.001,u+ux,v+dv-.001);
    this.faces.push(i,i+1,i+2,i,i+2,i+3);
  }
  addTo(group, material, order, cull = false) {
    if (!this.faces.length) return;
    const g = new THREE.BufferGeometry();
    const add = (key, values, size) => g.setAttribute(key,new THREE.Float32BufferAttribute(values,size));
    add('position',this.xyz,3);
    add('pigment',this.tint,3);
    if (this.st.length) add('uv',this.st,2);
    if (this.off.length) add('offset',this.off,2);
    g.setIndex(this.faces);
    const mesh = new THREE.Mesh(g,material);
    mesh.frustumCulled = cull;
    mesh.renderOrder = order;
    group.add(mesh);
  }
}

const rgb = hex => [(hex >> 16) / 255, ((hex >> 8) & 255) / 255, (hex & 255) / 255];
const mul = (c, k) => [c[0]*k,c[1]*k,c[2]*k];

// Lanzarote, by what the ground is made of.
const earth = rgb(0xa67d55), dunes = rgb(0xd8bb8c), ash = rgb(0x4b4341), basalt = rgb(0x4a4341);
const dryColumns = [2.75,3.05,3.26,3.53,4.2,5,6,7.2,8.6,10,11.4,12.8,14.2,15.8,17.4,19.2,21.2,23.5,26.5,30,35,42,57,76,96];
function soil(land, s) {
  let c = earth;
  for (const [kind,colour] of [['sand',dunes],['vines',ash],['lava',basalt]]) {
    const k = land(kind,s);
    if (k) c = c.map((v,i) => v+(colour[i]-v)*k);
  }
  return c;
}

function terrain(b, route, origin, low) {
  const {ground,x,span,lake,alpine,hills,volcanic,land} = route;
  const cols = [
    ...(lake ? [-9.3,-5.7] : [-90,-64,-46,-33,-24,-18,-12,-8,-6]),
    -4.4,-3.53,-3.26,-3.05,-2.75,0,2.75,3.05,3.26,3.53,4.4,5.6,7,9,12,16,20,26,33,43,57,76,96
  ];
  // Lava and the shore need a finer mesh.
  if (volcanic) cols.splice(0,cols.length,...dryColumns.map(r => -r).reverse(),0,...dryColumns);
  // The same columns in every section, or cracks would open where a vineyard begins.
  else if (land) cols.push(...vineWalls.flatMap(([at]) => [at-.1,at+.1])), cols.sort((a,b) => a-b);
  const count = low ? 20 : 32, stride = cols.length;
  const meadow = rgb(alpine ? 0x827f44 : hills ? 0x85903c : 0x828e40);
  const verge = rgb(0x898f41);
  for (let i = 0; i <= count; i++) {
    const z = sectionLength*i/count, s = z+origin;
    const center = x(s), width = span(s), bare = volcanic && soil(land,s);
    for (let j=0; j<stride; j++) {
      const r = cols[j], side = abs(r), height = ground(s,r);
      const shade = clamp(1 - .24*sin(.21*r+.064*s) * sin(.046*s-.131*r)
        - .3*max(0,(side-7)/82) - .22*max(0,(ground(s+1,r)-height)),.50,1.34);
      b.vertex(center+r*width,height,-z,bare || (side<3.6 ? verge : meadow),shade);
      b.st.push(r,mod(origin,1536)+z);
      if (land) b.off.push(land(volcanic ? 'lava' : 'cobbles',s),0);
      if (i && j) {
        const k = i*stride+j;
        b.faces.push(k-stride-1,k-stride,k,k,k-1,k-stride-1);
      }
    }
  }
}

// Sides and lid of a roadside object. Nobody sees the underside. The far face
// catches the sun, and shows when the camera looks back at the rider.
function box(b, x,y,z, w,h,d, c, roof = c) {
  const left=x-w*.5, right=x+w*.5, front=z+d*.5, back=z-d*.5, top=y+h;
  const a=[left,y,front], A=[left,top,front], B=[right,top,front], C=[right,top,back], D=[left,top,back];
  const v=[right,y,front], e=[left,y,back], f=[right,y,back];
  b.quad(a,v,B,A,c,.83);
  b.quad(a,A,D,e,c,1.06);
  b.quad(v,f,C,B,c,.68);
  b.quad(f,e,D,C,c,.96);
  b.quad(A,B,C,D,roof,1.14);
}

function rail(b, a, e, w, h, c) {
  const [x,y,z]=a, [u,v,t]=e, r=w*.5;
  const A=[x-r,y+h,z], B=[x+r,y+h,z], C=[u+r,v+h,t], D=[u-r,v+h,t];
  b.quad(A,B,C,D,c,1.23);
  b.quad(A,D,[u-r,v,t],[x-r,y,z],c,.95);
  b.quad(B,[x+r,y,z],[u+r,v,t],C,c,.70);
}

const granite = rgb(0xb6b09b), timber = rgb(0x956d43), iron = rgb(0x364641);
const white = rgb(0xf7efde), dark = rgb(0x242d32), red = rgb(0xe54026);
function furniture(b, route, origin, rng) {
  const {lake,night,alpine,hills,volcanic,land,x,span,ground} = route;
  function at(s,r,h) {
    return [x(s)+r*span(s),ground(s,r)+h,origin-s];
  }
  if (lake) {
    for (let i=0;i<sectionLength;i+=2) {
      const s=origin+i;
      const low = at(s,-3.32,-.053), high=at(s+2,-3.32,-.053);
      rail(b,low,high,.355,.19,mul(granite,.89+.15*rng()));
      rail(b,at(s,-3.32,.131),at(s+2,-3.32,.131),.37,.042,granite);
      if (i%4!==0) continue;
      const a=at(s,-3.29,.158);
      box(b,...a,.11,.534,.11,iron);
      box(b,a[0],a[1]+.5,a[2],.147,.063,.147,iron);
      box(b,...a,.178,.09,.178,iron);
      for (const elevation of [.428,.696]) {
        const w=elevation<.5 ? .024 : .059;
        rail(b,at(s,-3.29,elevation),at(s+4,-3.29,elevation),w,w,iron);
      }
    }
  }
  if (volcanic) for (const k of [-1,1]) for (let i=1;i<sectionLength;i+=4) {
    // Whitewashed blocks keep cars on the coast road.
    if (land(k<0 ? 'seaLeft' : 'seaRight',origin+i)>.6) box(b,...at(origin+i,3.72*k,-.12),.3,.47,.85,white);
  }
  if (hills || alpine) {
    const posts = hills || sin(origin*.018)>.18;
    if (posts) {
      for (let i=0;i<sectionLength;i+=4) {
        const s=origin+i;
        box(b,...at(s,-3.58,-.14),.13,1.01,.126,timber);
        for (const e of [.33,.71]) rail(b,at(s,-3.58,e),at(s+4,-3.58,e),.077,.089,timber);
      }
    }
  }
  for (let i=0;i<sectionLength;i+=16) {
    const s=origin+i;
    for (const sign of (alpine ? [-1,1] : [1])) {
      const [u,v,z]=at(s,3.22*sign,-.09);
      box(b,u,v,z,.143,.87,.108,white);
      box(b,u,v+.603,z,.148,.178,.116,dark);
      box(b,u,v+.632,z+.061,.085,.119,.009,sign===1 ? red : white);
      if (alpine && sign===1) {
        box(b,u+.087,v,z,.058,1.86,.06,red);
        box(b,u+.087,v+1.42,z,.062,.226,.064,white);
      }
    }
  }
  if (night) {
    const [u,v,z]=at(origin+16,3.61,-.05);
    box(b,u,v,z,.118,3.52,.117,iron);
    box(b,u,v,z,.272,.39,.238,iron);
    box(b,u,v+3.21,z,.354,.114,.352,dark);
    box(b,u,v+3.32,z,.296,.501,.294,[1.4,.784,.375]);
    box(b,u,v+3.811,z,.428,.097,.428,dark);
    box(b,u,v+3.9,z,.251,.078,.251,dark);
  }
}

// Terraces of vines between dry-stone walls, up the slope beside the road.
function vineyard(props,trees,route,origin,index,low) {
  const {x,span,ground,land}=route;
  const grown=s=>land('vines',s);
  if (!grown(origin) && !grown(origin+sectionLength) && !grown(origin+sectionLength/2)) return;
  const rnd=randomStream(index*6121+977), stone=[-.6,.56,.49];
  const at=(s,r)=>[x(s)+r*span(s),ground(s,r-.2)-.1,origin-s];
  vineWalls.forEach(([r,rise],i) => {
    for (let n=0;n<sectionLength;n+=4) {
      const s=origin+n, share=min(grown(s),grown(s+4));
      if (share>.1) rail(props,at(s,r),at(s+4,r),.42,rise*share+.2,mul(stone,.86+.24*rnd()));
    }
    const top=(vineWalls[i+1]?.[0] ?? 58)-.6, gap=low ? 2.9 : 1.55;
    for (let row=r+.95;row<top;row+=r<24 ? 1.9 : 2.3) for (let n=0;n<sectionLength;n+=gap) {
      const s=origin+n+.3*rnd();
      if (grown(s)<.4) continue;
      const h=1.25+.35*rnd(), tone=.84+.3*rnd();
      trees.card(x(s)+row*span(s),ground(s,row)-.12,origin-s,gap*1.75,h,[tone*1.06,tone*1.02,tone*.6],.029,.246,.429,.248);
    }
  });
}

// What grows on Lanzarote, by its place in canaries.webp: u, v, width and height.
const canaries = {
  palm:[0,.5,.25,.5], slim:[.25,.5,.25,.5], dwarf:[.5,.5,.25,.5], cactus:[.75,.5,.25,.5],
  spurge:[0,.25,.5,.25], thorns:[.5,.25,.5,.25], aloe:[0,0,.5,.25], vine:[.5,0,.5,.25]
};
// Low shrubs with bare earth between them, palms and gardens in the villages, and next to nothing on the lava.
function scrub(trees,grass,route,origin,index,low) {
  const {x,ground,span,land}=route, rnd=randomStream(index*31+9173);
  const plots=[index-1,index].map(i => site(route,i)).flatMap(plot => plot ? [plot,...plot.more] : []);
  const grow=(batch,kind,s,r,w,h,tone=1) => {
    const foot=ground(s,r), [u,v,du,dv]=canaries[kind], light=tone*(.88+.24*rnd());
    if (foot<waterY+.6 || h>.7 && plots.some(p => abs(r-p.r)<6.4 && abs(s-p.s)<6.4)) return;
    batch.card(x(s)+r*span(s),foot-.04*h-.03,origin-s,w,h,[light*(.96+.08*rnd()),light,light*(.9+.14*rnd())],u,v,du,dv);
  };
  const side=() => rnd()<.5 ? -1 : 1;
  for (let i=0;i<(low?22:40);i++) {
    const s=origin+rnd()*32, r=side()*(5+rnd()**1.5*58), pick=rnd(), h=.55+.75*rnd();
    if (rnd()<.86*max(land('lava',s),land('sand',s)*.7) || land('vines',s)>.2) continue;
    const kind=pick<.52 ? 'thorns' : pick<.93 ? 'spurge' : 'aloe';
    grow(trees,kind,s,r,h*(kind==='aloe' ? 2 : 2.3),h);
  }
  // A garden between every house and the road.
  const garden=[['aloe',.8,.4,2],['spurge',.8,.4,2.2],['cactus',1.6,1.5,.5],['dwarf',3,1.6,.62]];
  for (const p of plots) if (floor(p.s/sectionLength)===index) for (let i=0;i<4;i++) {
    const [kind,least,more,wide]=garden[floor(rnd()*4)], h=least+more*rnd();
    grow(trees,kind,p.s-7+rnd()*15,p.r-Math.sign(p.r)*(6.6+1.2*rnd()),h*wide,h);
  }
  for (let i=0;i<4;i++) {
    const s=origin+i*8+3+2*rnd(), k=side(), front=land(k<0 ? 'seaLeft' : 'seaRight',s)>.9;
    if (land('town',s)<.9 || !front && rnd()<.45) continue;
    // Palms line the seafront and stand between the houses.
    const h=7+4.4*rnd();
    grow(trees,rnd()<.55 ? 'palm' : 'slim',s,k*(front ? 5.3 : 5.6+3*rnd()),h*.52,h);
  }
  for (let i=0;i<(low?70:130);i++) {
    const s=origin+rnd()*32, r=side()*(3.2+rnd()**1.4*5.5), h=.16+.3*rnd();
    if (rnd()<.8*max(land('lava',s),land('vines',s))) continue;
    grow(grass,rnd()<.7 ? 'thorns' : 'spurge',s,r,h*2.5,h,.95);
  }
}

// The vineyards of La Geria: each vine stands in the lee of its own half ring of lava stones, in black ash.
function pits(props,trees,route,origin,index,low) {
  const {x,span,ground,land}=route, rnd=randomStream(index*6121+977);
  if (![0,16,32].some(n => land('vines',origin+n))) return;
  const [u,v,du,dv]=canaries.vine, edges=low?5:9, gap=low?6.4:5.4;
  for (const k of [-1,1]) for (let row=0;row<(low?4:7);row++) for (let n=0;n*gap<sectionLength-1;n++) {
    const s=origin+(n+.25+.5*(row%2))*gap+.5*rnd(), r=k*(7.3+row*gap*.92+.5*rnd());
    if (land('vines',s)<.5) continue;
    const R=1.75+.3*rnd(), X=x(s)+r*span(s), Z=origin-s;
    const at=i => {
      const a=-.35+PI*1.12*i/edges, dx=cos(a)*R, dz=-sin(a)*R;
      return [X+dx,ground(s-dz,r+dx)-.12,Z+dz];
    };
    for (let i=0;i<edges;i++) rail(props,at(i),at(i+1),.3,.42+.14*rnd(),[-.27-.05*rnd(),.262,.258]);
    const h=.72+.34*rnd(), tone=.86+.24*rnd();
    trees.card(X,ground(s,r)-.1,Z,h*2.15,h,[tone,tone,tone],u,v,du,dv);
  }
}

function vegetation(trees,grass,route,origin,index,low) {
  const {x,ground,span,lake,night,alpine,hills,land}=route;
  const rnd=randomStream(index*29+23737);
  const range=(a,b)=>a+rnd()*(b-a);
  const here = site(route,index), next = site(route,index+1), prev = site(route,index-1);
  const plots = [here,prev].flatMap(plot => plot ? [plot,...plot.more] : []);
  // Woods are thick. Villages and open meadows keep a few trees, vineyards none.
  const wooded = s => !!land && land('woods',s)>.5;
  const share = s => !land || wooded(s) ? 1 : land('vines',s) ? 0 : alpine ? 1 : .3;
  function tree(s,r,h,kind,brightness) {
    if (land && rnd()>share(s)) return;
    if (plots.some(p => abs(r-p.r)<8.72 && abs(s-p.s)<10.21)) return;
    if (r>0 && r<16) {
      if (here && s<here.s && abs(s-here.s)<23.49) return;
      if (next && s<next.s && abs(s-next.s)<22.42) return;
    }
    const u = kind<4 ? kind*.25 : (kind-4)*.5;
    const v = kind<4 ? .5 : 0;
    const w = kind<4 ? range(.415,.66) : range(.83,1.25);
    const tone = brightness*range(.83,1.16);
    const tint = [tone*range(.86,1.21),tone,tone*range(.76,1.13)];
    const base=ground(s,r);
    trees.card(x(s)+r*span(s),base-h*.045-.035,origin-s,w*h,h,tint,u,v,kind < 4 ? .25 : .5,.5);
  }
  // Distant treeline, scattered middle distance and specimen roadside trees.
  for (let i=0;i<(low?29:51);i++) {
    const s=origin+range(0,32), side=(!lake&&rnd()<.34?-1:1);
    const r=side*range(22,68);
    if (alpine && !wooded(s) && (abs(r)>39 || rnd()<.6)) continue;
    tree(s,r,range(5.5,15.8),floor(rnd()*4),.68);
  }
  for (let i=0;i<12;i++) {
    const s=origin+range(0,32), side=(!lake&&rnd()<.36?-1:1);
    const r=side*range(9,25);
    if (alpine && !wooded(s) && rnd()<.7) continue;
    if (index===0 && r>0 && s<17) continue;
    if (side<0 && (!hills || sin(s*.031)<-.2)) continue;
    const kind = hills && rnd()<.47 ? (rnd()<.48 ? 4 : 5) : floor(rnd()*4);
    tree(s,r,range(5,13),kind,.82);
  }
  for (let i=0;i<(hills?6:3);i++) {
    const s=origin+i*(32/(hills?6:3))+range(3,8);
    const side = hills && i%2===1 ? -1 : 1;
    if (alpine && !wooded(s) && rnd()<.72 || index===0 && s<12 || side<0 && sin(s*.027)<.24) continue;
    const k = hills && rnd()<.84 ? (rnd()<.5?4:5) : floor(rnd()*4);
    tree(s,side*range(5.9,9.4),range(6.25,12.75),k,1);
  }
  if (here) {
    // Shrub borders break the hard junction of masonry and meadow.
    for (let i=0;i<11;i++) {
      const u=here.s-5.02-rnd()*2.08, r=here.r-6.2+i*1.29;
      if (abs(here.r-r)<1.41) continue;
      const h=.73+rnd()*1.11;
      const base=ground(u,r);
      const tint=night?[.67,.79,.88]:[.61,.72,.54];
      trees.card(x(u)+r*span(u),base-h*.3,origin-u,h*1.82,h*1.35,tint,.029,.246,.429,.248);
    }
  }
  if (index===0 && lake) {
    tree(12.6,10.58,12.7,1,.91);
    tree(14.2,9.82,6.93,3,.91);
  }
  if (night) return;
  const plants = randomStream(index*7589+791);
  const count=low?246:443;
  for (let i=0;i<count;i++) {
    const s=origin+plants()*32, left=plants()<(lake ? .165 : .42);
    if (lake && left) continue;
    const d=plants()**1.43*3.97;
    if (d>3.2 && land && land('vines',s)) continue;
    const r=(left?-1:1)*(3.06+d);
    const h=(.164+.375*plants()) * (.82+min(1.19,d)*.54);
    const kind = plants()<.59 ? (plants()<.54 ? 0 : 3) : floor(plants()*8);
    const tone=.72+.275*plants();
    const flip=plants()<.5;
    grass.card(x(s)+r*span(s),ground(s,r)-.054,origin-s,h*(2.04+plants()*.75),h,
      [tone,tone,tone*.93],(kind%2+(flip?1:0))*.5,.75-floor(kind/2)*.25,flip?-.5:.5,.25);
  }
}

// Three dimensional sloops on the open water. Each boat stays at a single
// nautical position as the rider moves past it.
function sailboat(b,u,z,k,color) {
  const v=waterY;
  const loc=(x,y,d=0)=>[u+x*k,v+y*k,z+d*k];
  const mast=rgb(0x78684e), sail=rgb(0xfff4d7), hull=rgb(0xfaf1d2);
  b.quad(loc(-3.3,.15),loc(2.1,.15),loc(3.62,.76),loc(-3.74,.65),hull);
  b.quad(loc(-3.3,.035),loc(2.08,.035),loc(2.46,.27),loc(-3.43,.27),dark);
  box(b,...loc(-.4,.61),2.81*k,.43*k,.48*k,white);
  box(b,...loc(-.3,.72,.268),2.43*k,.215*k,.096*k,iron);
  box(b,...loc(.14,.82),.067*k,8.73*k,.066*k,mast);
  b.tri(loc(-3.41,1.36),loc(.036,1.41),loc(.036,9.22),sail,1.045);
  b.tri(loc(.29,1.56),loc(.28,8.68),loc(1.97,4.49,.46),sail,.94);
  b.tri(loc(.29,1.56),loc(1.97,4.49,.46),loc(3.51,1.1),sail,.87);
  b.tri(loc(-3.41,1.39,.03),loc(-.055,1.41,.03),loc(-3.01,2.21,.03),color);
  b.tri(loc(.09,9.47),loc(-1.29,9.14),loc(.09,8.98),red);
  for (let i=0;i<11;i++) {
    const x=sin(i*2.4)*.35;
    const y=-.16-i*.117;
    const w=2.68*(1-i*.066);
    b.quad(loc(x-w,y),loc(x+w,y),loc(x+w,y+.055),loc(x-w,y+.055),i<3?iron:rgb(0x7fb8b6));
  }
}

// Small, seeded settlements. Tree placement reserves the building footprint
// and a view of its façade from the road.
function site(route,index) {
  const slot = mod(index,19), {land} = route, start = index*sectionLength;
  let kind;
  if (land && (land('vines',start) || land('vines',start+sectionLength))) return null;
  const village = !!land && land('town',start+sectionLength/2)>.5;
  if (route.volcanic) return dwellings(route,index,slot,village);
  if (village) kind = slot===5 ? 'chapel' : route.alpine && slot%2 ? 'chalet' : 'house';
  else if (route.alpine) {
    if (![2,12].includes(slot)) return null;
    kind='hut';
  } else if (route.hills) {
    if (![1,6,10,17].includes(slot)) return null;
    kind=slot===10?'chapel':land?'house':'farm';
  } else if (route.night) {
    if (![0,1,5,9,10,14,16].includes(slot)) return null;
    kind='cabin';
  } else {
    if (![0,3,5,6,9,12,16,17].includes(slot)) return null;
    kind=slot===5?'chapel':land?'house':'chalet';
  }
  const rand=randomStream(index*9757+68521);
  const s=index*sectionLength+(index===0?(route.night?31:36.5):11+rand()*13);
  const r=index===0 ? (route.night?14.2:19.47) : 12.17+(village?2.2:5.62)*rand();
  // Villages are two houses deep, and stand on both sides of a road without a lake.
  const more = [];
  if (village && !land('vines',start+48)) more.push({kind:'house',s:s+15,r:30+3*rand(),seed:7});
  if (village && !route.lake) more.push({kind:'house',s:s+7,r:-13.5-3*rand(),seed:11});
  return {kind,s,r,more};
}

// White villages, denser by the sea, and the odd farm between them. Nobody lives on the lava, the sand or the shore.
function dwellings({land},index,slot,village) {
  const rand=randomStream(index*9757+68521), start=index*sectionLength, middle=start+sectionLength/2;
  if (!village && (![4,13].includes(slot) || ['lava','sand'].some(k => land(k,middle)))) return null;
  const [right,left]=['seaRight','seaLeft'].map(k => land(k,start)+land(k,start+sectionLength)===0);
  const first=right && (!left || rand()<.6) ? 1 : -1, s=start+(index===0 ? 25 : 8+rand()*6), more=[];
  const casa=(s,r,seed) => more.push({kind:'casa',s,r,seed});
  if (village) {
    casa(s+16,first*(13+2.5*rand()),3);
    casa(s+7,first*(29+4*rand()),7);
    if (right && left) casa(s+6,-first*(13+3*rand()),11);
  }
  return {kind:village && slot===5 ? 'ermita' : 'casa',s,r:first*(12.4+2.4*rand()),more};
}

// The houses of Lanzarote: white cubes with flat roofs, green woodwork and a chimney like an onion. The village church
// has a gable for its bell, and edges of dark lava stone.
function casa(b,route,origin,{kind,s,r,seed=0},low) {
  const rnd=randomStream(3391+origin*7+seed*131), church=kind==='ermita', face=r<0 ? 1 : -1;
  const X=route.x(s)+r*route.span(s), Y=route.ground(s,r)+.14, Z=origin-s;
  const wall=rgb([0xfbf8f0,0xf7f2e6,0xf3efe6][floor(rnd()*3)]), roof=rgb(0xe4dac6), stone=rgb(0x5a504c);
  const paint=rgb(rnd()<.78 ? 0x2f6f52 : 0x2d6d95), glass=rgb(0x2f3f49), lava=[-.3,.285,.275];
  const block=(x,y,z,w,h,d,c,top) => box(b,X+x,Y+y,Z+z,w,h,d,c,top);
  // Woodwork on the wall that faces the rider (z), its back, or the side towards the road.
  const opening=(x,y,z,w,h,side,out=1) => {
    const panel=(dx,dy,off,w,h,c) => side ? block(x+face*off,y+dy,z+dx,.07,h,w,c) : block(x+dx,y+dy,z+out*off,w,h,.07,c);
    panel(0,-.07,.02,w+.16,h+.14,paint);
    panel(0,0,.06,w,h,h>1.9 ? paint : glass);
    if (h>1.9) panel(0,.3,.1,.05,h-.5,mul(paint,.6));
    else {
      panel(0,0,.1,.07,h,paint);
      panel(0,h*.5,.1,w,.06,paint);
      if (!low) for (const k of [-1,1]) panel(k*(w*.5+.28),-.02,.08,.42,h+.04,mul(paint,.86));
    }
  };
  const cube=(x,z,W,H,D) => {
    block(x,-3.6,z,2*W,3.6+H,2*D,wall,roof);
    // The parapet, and the roof a little below it.
    for (const k of [-1,1]) {
      block(x+k*(W-.11),H,z,.22,.34,2*D,wall);
      block(x,H,z+k*(D-.11),2*W,.34,.22,wall);
    }
  };
  if (church) {
    const W=3.3, D=5.6, H=4.7;
    block(0,-3.6,0,2*W,3.6+H,2*D,wall,roof);
    const gable=(z,light) => b.tri([X-W,Y+H,Z+z],[X+W,Y+H,Z+z],[X,Y+H+1.9,Z+z],wall,light);
    gable(D,.86);
    gable(-D,.96);
    for (const k of [-1,1]) {
      b.quad([X+k*(W+.25),Y+H-.12,Z+D],[X,Y+H+1.95,Z+D],[X,Y+H+1.95,Z-D],[X+k*(W+.25),Y+H-.12,Z-D],rgb(0xb5694a),k>0 ? .8 : 1.08);
      block(k*(W-.2),-.2,D+.02,.5,H+.1,.12,stone);
      block(k*(W-.2),-.2,-D-.02,.5,H+.1,.12,stone);
    }
    block(0,H+1.35,D-.25,1.9,2.1,.55,wall);
    for (const z of [D+.04,D-.54]) block(0,H+1.85,z,.72,1.15,.05,dark);
    block(0,H+1.95,D-.25,.4,.5,.62,rgb(0x8a6a35));
    block(0,H+3.45,D-.25,2.2,.16,.75,stone);
    block(0,H+3.6,D-.25,.07,.95,.07,iron);
    block(0,H+4.15,D-.25,.5,.07,.07,iron);
    block(0,0,D+.05,1.75,2.9,.1,stone);
    opening(0,0,D+.08,1.3,2.55);
    for (const z of [-2.6,.4]) opening(face*W,2.1,z,.8,1.3,true);
    return;
  }
  const W=3.7+.9*rnd(), D=3.5+.8*rnd(), two=rnd()<.36, H=two ? 6 : 3.15, wing=rnd()<.5 ? 1 : -1;
  cube(0,0,W,H,D);
  cube(-face*(W+1.7),wing*1.1,1.9,two ? 3.1 : 2.7,D-.9);
  opening(face*W,0,wing*D*.42,1.15,2.25,true);
  opening(-face*W*.42,0,D,1.1,2.2);
  for (const y of two ? [.95,3.9] : [.95]) {
    opening(face*W,y,-wing*D*.42,.95,1.25,true);
    opening(face*W*.42,y,D,.95,1.25);
    if (y>1) opening(-face*W*.42,y,D,.95,1.25), opening(face*W,y,wing*D*.42,.95,1.25,true);
    for (const x of [-.42,.42]) opening(x*W,y,-D,.95,1.25,false,-1);
  }
  const cx=-face*W*.45, cz=-wing*D*.4;
  block(cx,H,cz,.5,1.02,.5,wall);
  for (const [w,h,y] of [[.62,.09,1.02],[.4,.13,1.11],[.56,.12,1.24],[.62,.16,1.36],[.5,.11,1.52],[.3,.1,1.63],[.1,.14,1.73]]) block(cx,H+y,cz,w,h,w,wall);
  // A dry wall of lava stone between the garden and the road.
  const wallAt=(m,off) => [route.x(m)+(r+off)*route.span(m),route.ground(m,r+off)-.2,origin-m];
  for (let n=-9;n<9;n+=3) if (n!==0) rail(b,wallAt(s+n,face*8.3),wallAt(s+n+3,face*8.3),.42,.92,mul(lava,.9+.2*rnd()));
}

function chalet(b,glow,route,origin,plot,low) {
  const {kind,s,r,seed=0}=plot;
  const rnd=randomStream(2178+origin+seed);
  const cabin=kind==='cabin', hut=kind==='hut', farm=kind==='farm', chapel=kind==='chapel', plain=kind==='house';
  const timberHome=cabin||hut||farm;
  const k=cabin ? .86 : hut ? .79 : farm ? 1.12 : 1;
  const X=route.x(s)+r*route.span(s), Y=route.ground(s,r-2.8)+.17, Z=origin-s;
  // Plain houses have two to four floors. The side windows face the road.
  const levels=[1.04,3.674,6.308,8.942].slice(0,plain ? 2+(rnd()<.4)+(rnd()<.15) : 2), face=r<0 ? 1 : -1;
  const W=(farm?5.42:chapel?3.59:4.38), D=4.15, H=timberHome?4.64:levels[levels.length-1]+1.876;
  const rise=chapel?4.34:cabin?3.4:2.47;
  const tile=route.night?rgb(0xd5e7f7):chapel?rgb(0x406e61):rgb(rnd()<.72?0xa0432c:0x574741);
  const wood=rgb(cabin?0x9b6546:0x805337);
  const oak=rgb(0x5e3829), trim=rgb(0xffefcb);
  const plaster=rgb(plain ? [0xf6efe2,0xeae5d9,0xf4e8da,0xe3e5dd][floor(rnd()*4)] : rnd()<.66?0xffe7c4:0xffdbaf);
  const shutters=rgb(rnd()<.6?0x2c5854:0xa1392c);
  const glass=route.night?[1.76,.865,.384]:rgb(0x334653);
  const at=(x,y,z)=>[X+k*x,Y+k*y,Z+k*z];
  const block=(x,y,z,w,h,d,c,top)=>box(b,...at(x,y,z),w*k,h*k,d*k,c,top);
  const gable=(x,z,w,h,roofHeight,depth,c)=>{
    const a=at(x-w,h,z), p=at(x,h+roofHeight,z), q=at(x+w,h,z);
    const d=at(x-w,h,z-depth), e=at(x,h+roofHeight,z-depth), f=at(x+w,h,z-depth);
    const thickness = route.night ? .29 : .165;
    b.quad(a,d,e,p,c,1.17);
    b.quad(p,e,f,q,c,.72);
    b.quad(a,p,at(x,h+roofHeight-thickness,z),at(x-w,h-thickness,z),wood,.68);
    b.quad(p,q,at(x+w,h-thickness,z),at(x,h+roofHeight-thickness,z),wood,.61);
    b.quad(a,d,at(x-w,h-thickness,z-depth),at(x-w,h-thickness,z),wood,.56);
    block(x,h+roofHeight-.036,z-depth*.5,.182,.111,depth+.037,c);
    // Copper roof panels and shingle courses.
    if (!low) for (let j=1;j<12;j++) {
      const t=j/12;
      const u=x-w*(1-t);
      block(u,h+roofHeight*t+.004,z-depth*.5,.044,.034,depth,mul(c,.90));
    }
  };
  const window=(x,y,z,side=false,blind=true,out=1)=>{ // out: -1 on the wall at the back
    const panel=(dx,dy,offset,w,h,c)=>side
      ? block(x+face*offset,y+dy,z+dx,.055,h,w,c)
      : block(x+dx,y+dy,z+out*offset,w,h,.055,c);
    panel(0,-.079,.015,1.07,1.47,trim);
    panel(0,.02,.058,.906,1.247,glass);
    panel(0,.02,.101,.059,1.243,trim);
    panel(0,.782,.102,.937,.062,trim);
    if (blind) for (const dir of [-1,1]) {
      panel(dir*.761,0,.061,.407,1.334,shutters);
      if (!low) for (let n=0;n<4;n++) panel(dir*.761,.15+.294*n,.098,.402,.036,mul(shutters,.57));
    }
    panel(0,-.118,.117,1.22,.112,oak);
    if (route.night) {
      const [u,v,t]=at(x-(side ? .17 : 0),y+.666,z+(side?0:out*.17));
      glow.card(u,v-1.35,t,2.7,2.7,[.79,.335,.078],0,0,1,1);
    }
  };

  block(0,-4,0,2*W,4.27,D*2,granite);
  block(0,.23,0,2*W,H-.23,2*D,timberHome?wood:plaster);
  block(0,.18,0,2*W+.094,.143,2*D+.096,oak);
  const attic=chapel||plain?plaster:wood;
  b.tri(at(-W,H,D),at(W,H,D),at(0,H+rise,D),attic,.78);
  b.tri(at(W,H,-D),at(-W,H,-D),at(0,H+rise,-D),attic,.92);
  if (!chapel && !plain) {
    if (!timberHome) block(0,H-2.37,0,2*W+.064,2.382,2*D+.07,wood);
    if (!low) for (let j=0;j<(timberHome?16:9);j++) {
      const y=H-.21-j*.268;
      block(0,y,0,2*W+.11,.028,D*2+.1,mul(oak,.83));
    }
    for (let i=-3;i<=3;i++) {
      const a=i*W/4;
      block(a,H,D+.026,.091,rise*(1-abs(a/W)),.104,oak);
    }
  }
  if (!chapel) {
    block(W*.37,H-.31,1.56,.632,rise+1.46,.68,granite);
    block(W*.37,H+rise+1.07,1.56,.892,.171,.821,oak);
    block(W*.37,H+rise+1.24,1.56,.683,.126,.686,granite);
  }
  block(0,H-.169,0,W*2+.142,.229,D*2+.187,oak);
  gable(0,D+.73,W+.77,H-.21,rise+.39,D*2+1.44,tile);

  for (const a of [-1,1]) {
    window(a*W*.61,1.04,D+.108,false,!chapel);
    if (a===1) for (const z of [-2.48,.035,2.51]) window(face*(W+.092),1.045,z,true,!chapel);
    for (const y of plain ? levels : [chapel?1.04:timberHome?3.21:3.674]) window(a*W*.5,y,-D-.108,false,plain,-1);
  }
  block(0,.292,D+.107,1.357,2.244,.144,trim);
  block(0,.292,D+.193,1.13,2.121,.111,oak);
  block(0,1.61,D+.26,.64,.59,.038,glass);
  block(0,.07,D+.439,1.914,.229,.936,granite);
  if (chapel) {
    const u=W-.38, v=D-.38;
    block(u,-2.5,v,2.58,11.65,2.61,plaster);
    block(u,8.836,v,2.835,.262,2.837,white);
    for (const a of [-.5,.5]) {
      block(u+a,7.018,v+1.34,.425,1.185,.066,dark);
      block(u-1.323,7.018,v+a,.067,1.185,.425,dark);
    }
    const t=at(u,15.73,v);
    const q=[at(u-1.49,9.126,v+1.5),at(u+1.49,9.126,v+1.5),at(u+1.49,9.126,v-1.5),at(u-1.49,9.126,v-1.5)];
    for (let i=0;i<4;i++) b.tri(q[i],q[(i+1)%4],t,tile,[.92,.68,.78,1.26][i]);
    block(u,15.56,v,.081,1.36,.087,timber);
    block(u,16.499,v,.628,.088,.087,timber);
    return;
  }
  if (!timberHome) for (const y of levels.slice(1)) {
    for (const a of [-1,0,1]) window(a*2.53,y,D+.093,false,plain);
    for (const z of [-2.45,.094,2.536]) window(face*(W+.088),y+.006,z,true,plain);
  }
  if (plain) return;
  if (!timberHome) {
    block(0,3.22,D+.568,2*W+.184,.212,1.427,oak);
    block(0,3.044,D+.014,2*W,.178,.061,mul(plaster,.62));
    for (let j=-4;j<=4;j++) block(j*W*.214,2.939,D+.48,.121,.302,.88,oak);
    block(0,4.147,D+1.219,2*W+.184,.118,.144,oak);
    for (let j=-17;j<=17;j++) block(j*W/17,3.391,D+1.219,.137,.77,.073,wood);
    for (let j=-1;j<=1;j++) {
      block(j*2.465,3.825,D+1.399,1.845,.24,.326,oak);
      block(j*2.465,4.058,D+1.399,1.782,.105,.344,rgb(0x55752b));
      for (let i=0;i<7;i++) {
        block(j*2.465+(i-3)*.237,4.113,D+1.433,.189,.079+.102*rnd(),.35,rgb(rnd()<.72?0xea402b:0xfe9f72));
      }
    }
  } else {
    window(0,3.21,D+.108,false,false);
    window(-W-.08,3.206,.094,true,false);
  }
  // A small chalet flag with a white Swiss cross, mounted forward
  // of the gable so it catches the light.
  if (!timberHome) {
    const x=-W-.29, z=D+.79;
    block(x,.29,z,.058,5.784,.058,white);
    block(x-.624,4.54,z,1.258,1.302,.044,red);
    block(x-.624,5.073,z+.037,.827,.226,.021,white);
    block(x-.624,4.782,z+.04,.226,.81,.018,white);
  }
}

function rocks(b,route,origin,index,low) {
  const rnd=randomStream(index*41441+4379);
  const lava=route.volcanic ? route.land('lava',origin+16) : 0;
  const n=route.alpine?(low?23:38):route.night?8:route.volcanic?6+(low?14:30)*lava:5;
  for (let j=0;j<n;j++) {
    const s=origin+rnd()*32;
    if (route.land && max(route.land('town',s),route.land('vines',s))>.3) continue;
    const left=!route.lake && rnd()<(route.volcanic ? .5 : .26);
    const r=(left?-1:1) * (4.03+rnd()*(route.alpine||lava?13:6));
    if (route.volcanic && route.ground(s,r)<waterY+.8) continue;
    const wall=route.alpine && !left && r>7.6 && sin(s*.08)>.23;
    const k=wall?1.28+1.94*rnd():.178+(route.alpine ? .73 : .43)*rnd();
    const h=k*(.69+rnd()*.96), w=k*(1.12+rnd()*.53);
    const x=route.x(s)+r*route.span(s), y=route.ground(s,r)-h*.47,z=origin-s;
    const gray=route.volcanic ? .33-.09*lava+.13*rnd() : .42+.235*rnd();
    const stone=[-gray,gray*.944,gray*(route.volcanic && !lava ? .82 : route.volcanic ? .93 : .864)];
    const cap=route.night?rgb(0xc8ddfb):stone;
    const foot=[],shoulder=[],crown=[];
    const edges=low?5:7;
    for (let i=0;i<edges;i++) {
      const a=PI*2*i/edges+.032*rnd();
      const q=min(w*(.73+.34*rnd()),abs(r)-3.64), dx=cos(a)*q, dz=sin(a)*q*.82;
      const footR=(x+dx-route.x(s-dz))/route.span(s-dz);
      foot.push([x+dx,min(y,route.ground(s-dz,footR)-.24*k),z+dz]);
      shoulder.push([x+dx*.84,y+h*(.56+.24*rnd()),z+dz*.87]);
      crown.push([x+dx*.46+w*.123,y+h*(.89+.16*rnd()),z+dz*.53]);
    }
    for (let i=0;i<edges;i++) {
      const n=(i+1)%edges;
      const light=.55+.43*max(0,-cos((i+.5)*2*PI/edges))+.117*rnd();
      b.quad(foot[i],foot[n],shoulder[n],shoulder[i],stone,light);
      b.quad(shoulder[i],shoulder[n],crown[n],crown[i],cap,light+.17);
      b.tri(crown[i],crown[n],[x+w*.108,y+h*1.06,z],cap,1.13);
    }
  }
}

function populate(index,route,materials,low) {
  const origin=index*sectionLength, group = new THREE.Group();
  const ground=new Batch(), props=new Batch(), trees=new Batch(), grass=new Batch(), glow=new Batch();
  const rnd = randomStream(index*15639 + 8154);
  terrain(ground,route,origin,low);
  furniture(props,route,origin,rnd);
  rocks(props,route,origin,index,low);
  const plot=site(route,index);
  if (plot && route.volcanic) for (const house of [plot,...plot.more]) casa(props,route,origin,house,low);
  else if (plot) {
    chalet(props,glow,route,origin,plot,low);
    for (const house of plot.more) chalet(props,glow,route,origin,house,true);
  }
  if (route.volcanic) pits(props,trees,route,origin,index,low);
  else if (route.land) vineyard(props,trees,route,origin,index,low);
  if (route.night) {
    const s=origin+16, r=3.61;
    glow.card(route.x(s)+r*route.span(s),route.ground(s,r)+1.38,-16,4.2,4.2,[1.3,.548,.127],0,0,1,1);
  }
  if (route.volcanic) scrub(trees,grass,route,origin,index,low);
  else vegetation(trees,grass,route,origin,index,low);
  if (route.volcanic && mod(index,3)===1) {
    // Boats off the coast.
    const s=origin+rnd()*sectionLength;
    const k=route.land('seaRight',s)===1 ? 1 : route.land('seaLeft',s)===1 ? -1 : 0;
    if (k) sailboat(props,route.x(s)+k*(42+rnd()*70),origin-s,.6+.5*rnd(),rgb(rnd()<.5 ? 0x377a93 : 0xe36c2a));
  }
  if (route.lake && !route.night) {
    if (index===1) sailboat(props,-28,-23,.70,rgb(0xe36c2a));
    else if (index===3) sailboat(props,-39,-23,.86,rgb(0x387d91));
    else if (mod(index,3)===2 && index>3) {
      const offset=rnd()*sectionLength;
      const offshore=min(route.x(origin+offset)-19,-36-rnd()*57);
      sailboat(props,offshore,-offset,.66+.54*rnd(),rgb(0x377a93));
    }
  }
  ground.addTo(group,materials.ground,0,true);
  props.addTo(group,materials.props,1,true);
  trees.addTo(group,materials.trees,2);
  grass.addTo(group,materials.grass,3);
  glow.addTo(group,materials.glow,101);
  return group;
}

// A single movable board serves the next roadside landmark, even on repeated laps and on the way back.
// Drawing the text locally keeps place names sharp on phones and avoids extra fonts.
function wayfinding(scene, route, profile) {
  if (!profile) return;
  const legs=[landmarks(profile)];
  if(!legs[0].length)return;
  if(profile.oneWay)legs.push(landmarks(profile,true));
  const panel=document.createElement('canvas');
  panel.width=768;panel.height=300;
  const ctx=panel.getContext('2d');
  if(!ctx)return;
  const texture=new THREE.CanvasTexture(panel);
  texture.colorSpace=THREE.SRGBColorSpace;
  const group=new THREE.Group();
  const sign=new THREE.Mesh(new THREE.PlaneGeometry(2.48,.97),
    new THREE.MeshBasicMaterial({map:texture,transparent:true,alphaTest:.04}));
  sign.position.y=2;
  group.add(sign);
  const posts=new THREE.MeshBasicMaterial({color:route.night?0x5c7480:0x839496});
  const pole=new THREE.CylinderGeometry(.034,.043,2.24,7);
  for(const x of [-.8,.8]){
    const leg=new THREE.Mesh(pole,posts);leg.position.set(x,.63,-.045);group.add(leg);
  }
  let last;
  scene.add(group);
  return {
    update(distance){
      const leg=floor(distance/profile.length), m=distance-leg*profile.length;
      const next=legs[mod(leg,legs.length)].find(s=>s.meters>=m);
      const board=next||legs[mod(leg+1,legs.length)][0];
      const ahead=board.meters-m+(next?0:profile.length);
      group.visible=ahead<116;
      if(!group.visible)return;
      if(board!==last){
        ctx.clearRect(0,0,768,300);
        ctx.beginPath();ctx.roundRect(4,4,760,292,25);
        ctx.fillStyle=route.night?'#17395a':'#1a5082';ctx.fill();
        ctx.lineWidth=9;ctx.strokeStyle='#f3f4e6';ctx.stroke();
        ctx.fillStyle='#fffdef';ctx.textAlign='center';
        ctx.font='700 120px BarlowC, sans-serif';ctx.fillText(board.name,384,147,695);
        ctx.font='600 58px Barlow, sans-serif';ctx.fillText(board.caption,384,238,690);
        texture.needsUpdate=true;last=board;
      }
      const s=distance+ahead;
      group.position.set(route.x(s)+4.56*route.span(s),route.ground(s,4.56),-ahead);
      group.rotation.y=-Math.atan(route.slope(s));
      sign.material.opacity=min(1,(116-ahead)/34);
    },
    dispose(){
      scene.remove(group);sign.material.dispose();sign.geometry.dispose();texture.dispose();posts.dispose();pole.dispose();
    }
  };
}

/**
 * A synchronous scene handle. All material maps are packaged with this module.
 * render() returns false while something in the picture is not there yet. A
 * paused ride then draws another frame. The canvas stays hidden over the
 * course artwork until the first picture is whole.
 */
export function createScenery(canvas, options = {}) {
  const theme = ['zurich','lake','buchenegg','hills','alpine','aurora','volcanic'].includes(options.theme) ? options.theme : 'zurich';
  const route = course(theme,options.profile);
  const low = options.quality === 'low';
  const { alpine, hills, lake, night, volcanic } = route;
  const renderer = new THREE.WebGLRenderer({
    canvas, alpha:true, antialias:!low, powerPreference:low?'low-power':'high-performance'
  });
  const programs = createPrograms(renderer);
  canvas.style.visibility='hidden';
  const scene = new THREE.Scene();
  const boards=wayfinding(scene,route,options.profile);
  const shadows = !night && !low && renderer.capabilities.isWebGL2;
  const shadowSize = 1536;
  const shadeMap = shadows ? new THREE.WebGLRenderTarget(shadowSize,shadowSize,{
    minFilter:THREE.NearestFilter,magFilter:THREE.NearestFilter,
    depthBuffer:true,depthTexture:new THREE.DepthTexture(shadowSize,shadowSize,THREE.UnsignedIntType)
  }) : null;
  let shadedIndex = null;
  const camera = new THREE.PerspectiveCamera(52,1,.11,420);
  const sections = new Map();
  const count = low ? 8 : 10;
  const maxRange = (count-1)*sectionLength-6;
  const textures = new Set();
  const loader = new THREE.TextureLoader();
  const anisotropy = min(low?2:4, renderer.capabilities.getMaxAnisotropy());
  let dead = false, pending = 0, lastWidth = 0, lastHeight = 0, lastScale = 0;
  const defines = {};
  if (night) defines.NIGHT = 1;
  if (shadows) defines.CAST_SHADOWS = 1;
  if (alpine) defines.ALPINE = 1;
  if (hills) defines.HILLS = 1;
  if (lake) defines.LAKE = 1;
  if (volcanic) defines.VOLCANIC = 1;
  if (theme==='zurich') defines.CITY = 1;
  if (options.profile?.land?.cobbles) defines.COBBLES = 1;

  function bitmap(name, repeat = false, alpha = false) {
    const holder = { value: null };
    pending++;
    const url = new URL('./scenery/'+name+'.webp',import.meta.url);
    const tex = loader.load(url.href, loaded => {
      if (!dead) holder.value=loaded;
      pending--;
    },undefined,() => {
      // A missing detail map should not prevent the rest of the ride.
      if (!dead) {
        const pixel = new Uint8Array(alpha ? [0,0,0,0] : [128,128,128,255]);
        const fallback = new THREE.DataTexture(pixel,1,1);
        fallback.needsUpdate=true;
        textures.add(fallback);
        holder.value=fallback;
      }
      pending--;
    });
    tex.premultiplyAlpha=alpha;
    if (repeat) tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    if (name==='surfaces') tex.anisotropy = anisotropy;
    textures.add(tex);
    return holder;
  }

  const shared = {
    sun:{value:new THREE.Vector2(night ? -.393 : alpine ? -.443 : -.383, night ? .281 : alpine ? .292 : .223)},
    clockTime:{value:0}, rideZ:{value:0}, wind:{value:1}, disk:{value:new THREE.Vector3()},
    maxRange:{value:maxRange}, waterDepth:{value:5},
    horizonShift:{value:0}, snowLine:{value:0},
    shadeMap:{value:shadeMap?.depthTexture || null}, lightSpace:{value:new THREE.Matrix4()},
    texel:{value:1/shadowSize}, slideZ:{value:0}, rider:{value:new THREE.Vector3()},
    lane:{value:new THREE.Vector3()}, // the middle of the road at the rider: x, slope and span
    peakHeight:{value:alpine ? .54 : night ? .383 : hills ? .235 : volcanic ? .147 : .339},
    ridgeYaw:{value:0},townYaw:{value:0},coast:{value:new THREE.Vector2()},strand:{value:new THREE.Vector4()},plain:{value:new THREE.Vector3()},
    mountains:bitmap(volcanic?'volcanoes':alpine||night?'silvretta':'oberland',false,true),
    city:theme==='zurich' ? bitmap('limmat',false,true) : {value:null},
    clouds:night?{value:null}:bitmap('clouds'),
    weather:bitmap('weather',true),surface:bitmap('surfaces',true),
  };
  const material = (vertexShader,fragmentShader,extra={}) => new THREE.ShaderMaterial({
    uniforms:shared,defines,vertexShader,fragmentShader,side:THREE.DoubleSide,extensions:{derivatives:true},...extra
  });
  const plants = bitmap(volcanic?'canaries':'forest',false,true);
  const materials = {
    sky:material(skyVertex,skyFragment,{depthWrite:false}),
    glow:material(foliageVertex,`
      varying vec2 atlas;
      varying vec3 tint;
      void main() {
        float r = length(atlas-.5);
        float halo = .73*exp(-r*12.)+.16*exp(-r*6.6);
        gl_FragColor=vec4(tint*halo*(1.-smoothstep(.35,.48,r)),1.);
      }`,{transparent:true,blending:THREE.AdditiveBlending,depthWrite:false}),
    ground:material(groundVertex,groundFragment),
    props:material(objectVertex,objectFragment),
    trees:material(foliageVertex,foliageFragment,{uniforms:{...shared,sprite:plants}}),
    grass:material(foliageVertex,foliageFragment,{
      defines:{...defines,GRASS:1}, uniforms:{...shared,sprite:night?{value:null}:volcanic?plants:bitmap('meadow',false,true)}
    })
  };
  // Bake a small sun-depth atlas on each section change. Roads and grass
  // sample it in the previous section's coordinate frame as the rider moves.
  // No second scene render is needed on ordinary animation frames.
  const lampCamera = new THREE.OrthographicCamera(-42,42,42,-42,1,195);
  const masks = {
    trunk:material(foliageVertex,`
      varying vec2 atlas;
      uniform sampler2D sprite;
      void main() {
        if(texture2D(sprite,atlas).a < .48) discard;
        gl_FragColor = vec4(1.);
      }`,{uniforms:materials.trees.uniforms,defines:{...defines,DEPTH_CAPTURE:1}}),
    solid:new THREE.MeshBasicMaterial({side:THREE.DoubleSide,colorWrite:false})
  };
  let shadowOrigin = 0, shadowSnow = 0;
  function drawShadowMap(index, distance) {
    const base=index*sectionLength;
    const ahead=29, x=route.x(base+ahead), z=distance-base-ahead;
    const angle = shared.sun.value.x;
    lampCamera.position.set(x+sin(angle)*83,29,z-83*cos(angle));
    lampCamera.lookAt(x,0,z);
    lampCamera.updateMatrixWorld();
    // Quantise the orthographic light grid in global coordinates, so its
    // texels stay put when the local section origin changes underneath them.
    const axis = new THREE.Vector3();
    const texelWorld=84/shadowSize;
    for (const column of [0,1]) {
      axis.setFromMatrixColumn(lampCamera.matrixWorld,column);
      const coordinate=axis.dot(lampCamera.position)-distance*axis.z;
      lampCamera.position.addScaledVector(axis,Math.round(coordinate/texelWorld)*texelWorld-coordinate);
    }
    lampCamera.updateMatrixWorld();
    shared.lightSpace.value.multiplyMatrices(lampCamera.projectionMatrix,lampCamera.matrixWorldInverse);
    for (const group of sections.values()) {
      const offset = group.position.z-distance+base;
      const nearby = offset>=-128 && offset<34;
      for (const mesh of group.children) {
        mesh.userData.restoreMaterial=mesh.material;
        mesh.userData.restoreVisibility=mesh.visible;
        mesh.visible=nearby && (mesh.material===materials.props || mesh.material===materials.trees);
        if (mesh.visible) mesh.material=mesh.material===materials.trees ? masks.trunk : masks.solid;
      }
    }
    sky.visible=false;
    const avatars=riders.objects, shown=avatars.map(o=>o.visible);
    for (const o of avatars) o.visible=false;
    renderer.setRenderTarget(shadeMap);
    const whole=programs.draw(scene,lampCamera);
    renderer.setRenderTarget(null);
    sky.visible=true;
    avatars.forEach((o,i)=>{o.visible=shown[i];});
    for (const group of sections.values()) for (const mesh of group.children) {
      mesh.material=mesh.userData.restoreMaterial;
      mesh.visible=mesh.userData.restoreVisibility;
    }
    shadedIndex=whole?index:null;
    shadowOrigin=distance;
    shadowSnow=shared.snowLine.value;
  }
  // The rider is lit by its own sun and sky, matched to the painted palette,
  // and reads the same tree-shadow atlas as the road it rides on.
  const sunward = new THREE.Vector3(sin(shared.sun.value.x),shared.sun.value.y,-cos(shared.sun.value.x)).normalize();
  const sunLight = new THREE.DirectionalLight(night?0x9db7e8:0xfff0da, night?.55:2.15);
  sunLight.position.copy(sunward);
  const skyLight = new THREE.HemisphereLight(night?0x5a7cb0:0xe3efff, night?0x141c2a:0x8f9670, night?.85:1.75);
  scene.add(sunLight,skyLight);
  const atlas = {shadeMap:shared.shadeMap,lightSpace:shared.lightSpace,slideZ:shared.slideZ,texel:shared.texel};
  const riders = createRiders(scene,{low,shadow:night?[.72,.77,.84]:[.53,.64,.76],
    shade:shadows?{uniforms:atlas,tint:shadeTint,glsl:shadeLookup('sceneShade',.0009)}:null,
    // By day the road under the rider is dappled, and under the trees it is shaded too.
    ground:night?null:{
      uniforms:{...(shadows?atlas:{}),weather:shared.weather,rideZ:shared.rideZ,lane:shared.lane},
      tint:shadeTint,
      glsl:`uniform sampler2D weather;
uniform float rideZ;
uniform vec3 lane;
${dappleLookup(hills,volcanic)}${shadows ? shadeLookup('treeShade') : ''}
float groundShade(vec3 world) {
  float dapple = dappled((world.x-lane.x+lane.y*world.z)/lane.z, rideZ-world.z);
  return ${shadows ? `max(dapple,treeShade(world)*${treeWeight})` : 'dapple'};
}`}});
  const rider = riders.spawn({color:0xd52b1e}), ghost = riders.spawn({ghost:true});
  const rig = createRig();
  const contact = new THREE.Vector3(), travel = new THREE.Vector3();
  let clock = 0;
  const marker = new THREE.Vector3();
  const sky = new THREE.Mesh(new THREE.PlaneGeometry(2,2),materials.sky);
  sky.frustumCulled=false;
  sky.renderOrder=99;
  scene.add(sky);

  function release(group) {
    group.children.forEach(mesh => mesh.geometry.dispose());
    scene.remove(group);
  }

  function draw(frame) {
    if (dead) return;
    const w = canvas.clientWidth || 1, h = canvas.clientHeight || 1;
    const ratio = w/h;
    const scale = min(globalThis.devicePixelRatio || 1,low?1.35:1.65,
      sqrt((low?950000:2450000)/(w*h)));
    if (w!==lastWidth || h!==lastHeight || scale!==lastScale) {
      lastWidth=w; lastHeight=h; lastScale=scale;
      renderer.setSize(max(1,floor(w*scale)),max(1,floor(h*scale)),false);
      camera.aspect=ratio;
      camera.fov=clamp(52+max(0,1.38-ratio)*23,40,77);
      if (ratio>2.22) camera.fov = max(31,2*Math.atan(1.14/ratio)*180/PI);
      camera.updateProjectionMatrix();
    }
    const d = Number.isFinite(frame.distance) ? frame.distance : 0;
    boards?.update(d);
    const quiet = !!frame.reducedMotion, t = quiet ? 0 : (frame.time || 0);
    const effort = clamp((frame.speed || 0)*.14,0,1);
    const grade = clamp((frame.grade||0)*.01,-.167,.167);
    // By a lake or the sea the horizon stays level, or boats and shore would lift off the water on a climb.
    const level = lake ? 1 : volcanic ? min(1,1.7*max(route.land('seaLeft',d,900),route.land('seaRight',d,900))) : 0;
    const tilt = grade*(.08*level-.29*(1-level));
    const riseAngle = grade*.93*(1-level);
    const altitude = Number.isFinite(frame.altitude) ? frame.altitude : 1538+900*(frame.progress||0);
    const snow = alpine ? clamp((altitude-1800)/570,0,1) : 0;
    const sway = quiet?0:effort*.018*sin(d*1.25);
    const cx = route.x(d)+.49+sway;
    const cy = route.y(d)+1.62+(quiet?0:.005*effort*sin(d*2.52));
    // Keep the road in sight on a tall phone by looking farther into bends.
    const lead = .805 * clamp((1.24-ratio)/.818,0,1);
    const heading = (1-lead)*route.slope(d+4)+lead*(route.x(d+36)-route.x(d))/36;
    const rise = (route.y(d+9)-route.y(d)) / 9;
    const now = performance.now(), dt = clock ? min(.1,(now-clock)/1000) : 0;
    clock = now;
    // The world scrolls past z = 0, so the rider always sits there.
    const along = s => ({x:route.x(s)+riderLine, z:d-s});
    const bx = route.x(d)+riderLine, by = route.ground(d,riderLine/route.span(d));
    const pitch = (route.y(d+1.5)-route.y(d-1.5))/(3*route.span(d));
    const hx = route.slope(d)/route.span(d), hz = -1/route.span(d);
    const bike = {x:bx,y:by,z:0,heading:{x:hx,z:hz},turn:turnRate(along(d-4),along(d),along(d+4))};
    const view = frame.view || 'first';
    const eye = {position:{x:cx,y:cy,z:0},target:{x:cx+heading,y:cy+rise+.011+tilt,z:-1},roll:0};
    const terrainAt = (x,z) => {
      const s=d-z, r=(x-route.x(s))/route.span(s);
      return max(route.ground(s,r), lake||volcanic ? waterY : -1e9);
    };
    const shot = rig.place(view,bike,eye,{dt,reduced:quiet||frame.still,floor:terrainAt,aspect:ratio,fov:camera.fov,
      road:m=>along(d+m),speed:frame.speed});
    camera.position.set(shot.position.x,shot.position.y,shot.position.z);
    camera.lookAt(shot.target.x,shot.target.y,shot.target.z);
    camera.updateMatrixWorld();
    contact.set(bx,by,0);
    travel.set(hx,pitch,hz).normalize();
    const headX=bx+hx*.35-camera.position.x, headY=by+1.45-camera.position.y, headZ=hz*.35-camera.position.z;
    rider.setVisible(headX*headX+headY*headY+headZ*headZ>.55);
    rider.update({position:contact,forward:travel,turn:bike.turn,speed:frame.speed,
      cadence:frame.cadence,coasting:frame.coasting,dt,sun:sunward});
    const other = frame.ghost, ahead = other ? other.distance-d : 0;
    // Only where the road is built, behind the rider and ahead.
    ghost.setVisible(!!other && ahead>(rig.looksBack(view)?-96:-28) && ahead<(count-1)*sectionLength);
    if (ghost.root.visible) {
      const s = other.distance, line = riderLine-PASSING, at = along(s);
      at.x -= PASSING;
      at.y = route.ground(s,line/route.span(s));
      travel.set(route.slope(s),(route.y(s+1.5)-route.y(s-1.5))/3,-1).normalize();
      ghost.update({...other,position:at,forward:travel,turn:turnRate(along(s-4),along(s),along(s+4)),
        dt,sun:sunward,camera:camera.position});
    }
    shared.rider.value.set(bx,by+1.62,0);
    shared.lane.value.set(route.x(d),route.slope(d),route.span(d));
    const sun = shared.sun.value;
    marker.set(sin(sun.x),sun.y-riseAngle,-cos(sun.x)).add(camera.position).applyMatrix4(camera.matrixWorldInverse);
    // Behind the camera it would come out as a second sun, on the other side of the sky.
    const seen = marker.z<0;
    marker.applyMatrix4(camera.projectionMatrix);
    shared.disk.value.set(seen?marker.x:9,marker.y,ratio);
    shared.clockTime.value=t;
    shared.horizonShift.value=riseAngle;
    shared.snowLine.value=snow;
    if (alpine) shared.peakHeight.value=.539-.069*snow;
    shared.wind.value=quiet?0:1;
    shared.rideZ.value=mod(d,1536);
    shared.waterDepth.value=camera.position.y-waterY;
    shared.ridgeYaw.value=.067*sin(d*.00062);
    shared.townYaw.value=.23*sin(d*.00106);
    if (volcanic) {
      // In the lava fields the volcanoes stand closer.
      shared.peakHeight.value=.13+.075*route.land('lava',d,1500);
      const [left,right]=['seaLeft','seaRight'].map(kind => {
        const near=route.land(kind,d,900), away=(1-near)*900, ahead=route.land(kind,d+1,900)>near;
        return {near,shore:near===1 ? [-1e5,1e5] : near===0 ? [1e5,1e5] : ahead ? [away,1e5] : [-1e5,-away]};
      });
      shared.coast.value.set(left.near,right.near);
      shared.strand.value.set(...left.shore,...right.shore);
      shared.plain.value.set(...soil(route.land,d+60));
    }
    const current=floor(d/sectionLength);
    // A camera looking back down the road needs more terrain behind it.
    const behind = rig.looksBack(view) ? 4 : 1;
    for (const [i,group] of sections) {
      if (i<current-behind || i>=current+count) {
        release(group);
        sections.delete(i);
      }
    }
    for (let i=current-behind; i<current+count; i++) {
      let group = sections.get(i);
      if (!group) {
        group=populate(i,route,materials,low);
        sections.set(i,group);
        scene.add(group);
      }
      group.position.z=d-i*sectionLength;
      for (const mesh of group.children) {
        mesh.visible = mesh.material!==materials.grass || group.position.z > -69;
      }
    }
    if (pending) return;
    if (shadows) {
      if (current!==shadedIndex || abs(snow-shadowSnow)>.061) drawShadowMap(current,d);
      shared.slideZ.value=d-shadowOrigin;
    }
    programs.draw(scene,camera);
  }

  function render(frame = {}) {
    const whole=programs.whole(()=>draw(frame)) && !pending;
    if (whole) canvas.style.visibility='';
    return whole;
  }

  function dispose() {
    if (dead) return;
    dead=true;
    canvas.style.visibility='';
    for (const group of sections.values()) release(group);
    riders.dispose();
    boards?.dispose();
    sections.clear();
    sky.geometry.dispose();
    shadeMap?.dispose();
    masks.solid.dispose();
    masks.trunk.dispose();
    scene.clear();
    for (const value of Object.values(materials)) value.dispose();
    for (const map of textures) map.dispose();
    textures.clear();
    // Three r160 leaves pixel unpack flags set after a texture upload. Its
    // next renderer on this same canvas creates empty 3D textures first.
    const gl = renderer.getContext();
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);
    renderer.resetState();
    renderer.dispose();
  }
  return {render,dispose};
}
