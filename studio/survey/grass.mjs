/**
 * Grass, flowers and weeds beside the road. The ground round the rider is drawn once from straight above, with its
 * height, colour and kind. Every blade reads there where it stands, so none grows on asphalt or rock.
 */
import * as THREE from '../vendor/three.module.js';
import { casting, common, verdure } from './light.mjs';
import { STEPS } from './squares.mjs';
import { KINDS } from './ground.mjs';

const DEEP = 400; // metres of height the picture from above covers

function random(seed) {
  let s = seed >>> 0;
  return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0), s / 4294967296);
}

/** The ground from above: colour from the aerial photo, and what kind of ground it is. */
const planVertex = `
uniform float side;
out vec2 spot;
void main(){
  spot=position.xz*(side/${STEPS}.);
  gl_Position=projectionMatrix*(modelViewMatrix*vec4(position,1.));
}`;
const planFragment = `
precision highp float;${verdure}
uniform sampler2D photo;
uniform highp usampler2D kinds;
uniform float side;
in vec2 spot;
out vec4 colour;
void main(){
  uint kind=texelFetch(kinds,ivec2(spot*2.),0).r&31u; // the bits above it are about water
  colour=vec4(sqrt(verdure(texture(photo,spot/side).rgb)),(float(kind)+.5)/32.);
}`;
// The ribbon of the road reaches a little under the grass.
const roadVertex = `
in vec4 make;
out float inside;
void main(){inside=make.z;gl_Position=projectionMatrix*(modelViewMatrix*vec4(position,1.));}`;
const roadFragment = `
precision highp float;
in float inside;
out vec4 colour;
void main(){if(inside<-.03)discard;colour=vec4(.2,.2,.2,${((KINDS.paved + 0.5) / 32).toFixed(5)});}`;

/** Two pictures of it: a sharp one of the ground round the camera, and a wide one for the tufts farther out. */
export function createPlan({ renderer, low }) {
  const scene = new THREE.Scene();
  scene.matrixWorldAutoUpdate = false;
  const sheet = (size, half, ahead) => {
    const target = new THREE.WebGLRenderTarget(size, size, { generateMipmaps: false, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
    target.depthTexture = new THREE.DepthTexture(size, size, THREE.UnsignedIntType);
    const eye = new THREE.OrthographicCamera(-half, half, half, -half, 0, DEEP);
    eye.up.set(0, 0, -1);
    const uniforms = { plan: { value: target.texture }, planDepth: { value: target.depthTexture }, planAt: { value: new THREE.Vector4(0, 0, 0, half) } };
    return { size, half, ahead, target, eye, uniforms, last: null, stale: true };
  };
  const near = low ? sheet(256, 16, 6) : sheet(512, 32, 14), wide = low ? sheet(256, 48, 30) : sheet(512, 100, 60);
  const sheets = [near, wide];
  const road = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, side: THREE.DoubleSide, vertexShader: roadVertex, fragmentShader: roadFragment });
  return {
    scene, near: near.uniforms, wide: wide.uniforms, road,
    material: (photo, kinds, side) => new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3, side: THREE.DoubleSide, vertexShader: planVertex, fragmentShader: planFragment,
      uniforms: { photo: { value: photo }, kinds: { value: kinds }, side: { value: side } },
    }),
    touch() {
      for (const s of sheets) s.stale = true;
    },
    /** The camera's place and which way it looks. Takes at most one picture a frame, unless both are new. */
    update(x, y, z, way) {
      for (const s of sheets) {
        const cx = x + way.x * s.ahead, cz = z + way.z * s.ahead;
        if (!s.stale && s.last && Math.hypot(cx - s.last[0], cz - s.last[1]) < s.half * 0.12) continue;
        const first = !s.last, texel = (2 * s.half) / s.size;
        const px = Math.round(cx / texel) * texel, pz = Math.round(cz / texel) * texel;
        s.stale = false;
        s.last = [cx, cz];
        s.eye.position.set(px, y + DEEP / 2, pz);
        s.eye.lookAt(px, y, pz);
        s.eye.updateMatrixWorld(true);
        const before = renderer.getRenderTarget();
        renderer.setRenderTarget(s.target);
        renderer.clear();
        renderer.render(scene, s.eye);
        renderer.setRenderTarget(before);
        s.uniforms.planAt.value.set(px, y + DEEP / 2, pz, s.half);
        if (!first) break;
      }
    },
    dispose() {
      for (const { target } of sheets) {
        target.dispose();
        target.depthTexture.dispose();
      }
      road.dispose();
      scene.clear();
    },
  };
}

/** What blades and flowers share: where a tuft stands, how high the ground is there and what grows on it. dry: hardly any rain falls there. */
const rooted = (tile, dry) => `
precision highp float;
${casting}
in vec4 blade; // where it stands in the tile, which way it turns, how much it leans
in vec4 make;  // height along the blade, side, chance, what it is
in vec2 tile;  // the tile's number
uniform sampler2D plan;
uniform highp sampler2D planDepth;
uniform vec4 planAt;
uniform float seconds,edge,first;
uniform vec3 rider;
float hash(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
struct Spot{vec2 root;float away,fade,ground,tall,wide,green;int kind;vec3 photo;mat2 spin;bool any;};
// Between the four depths around, so that the blades follow the slope.
Spot rootOf(){
  Spot t;
  t.any=false;
  vec2 number=floor(rider.xz/${tile.toFixed(1)})+tile;
  float turn=floor(hash(mod(number,97.))*4.)*1.5707963;
  t.spin=mat2(cos(turn),sin(turn),-sin(turn),cos(turn));
  t.root=number*${tile.toFixed(1)}+t.spin*(blade.xy-${(tile / 2).toFixed(1)})+${(tile / 2).toFixed(1)};
  t.away=distance(t.root,cameraPosition.xz);
  float loss=make.z*edge*.12;
  t.fade=(1.-smoothstep(edge*.72,edge,t.away+loss))*(first>0.?smoothstep(first*.80,first,t.away-loss*.3):1.);
  if(t.fade<=0.)return t;
  vec2 at=(t.root-planAt.xz)/planAt.w;
  if(max(abs(at.x),abs(at.y))>.985)return t;
  vec2 uv=at*vec2(.5,-.5)+.5;
  vec4 here=texelFetch(plan,ivec2(uv*vec2(textureSize(plan,0))),0);
  t.kind=int(here.a*32.);
  t.photo=here.rgb*here.rgb;
  t.wide=hash(floor(t.root*.31)+9.);
  float thick=0.;
  t.tall=0.;
  t.green=(t.photo.g-.5*(t.photo.r+t.photo.b))/(dot(t.photo,vec3(.3,.6,.1))+.002);
  // How tall and how thick grass grows on each kind of ground.
  ${dry ? `if(${WEEDS.map((k) => `t.kind==${k}`).join('||')}){ // weeds grow where the photo is green or olive, next to nothing elsewhere
    float grown=smoothstep(.08,.42,t.green),clump=hash(floor(t.root*1.7)+4.);
    t.tall=.05+.05*t.wide+(.05+.15*clump)*grown;
    thick=mix(t.kind==${KINDS.lava}?0.:.05*step(.72,t.wide),1.,grown*(.55+.45*clump));
  }
  else ` : ''}if(t.kind==${KINDS.meadow}){t.tall=.15+.15*t.wide;thick=1.;}
  else if(t.kind==${KINDS.pasture}){t.tall=.07+.10*t.wide;thick=.96;}
  else if(t.kind==${KINDS.lawn}){t.tall=.042+.02*t.wide;thick=1.;}
  else if(t.kind==${KINDS.marsh}){t.tall=.34;thick=1.;}
  else if(t.kind==${KINDS.vines}){t.tall=.09;thick=.7;}
  else if(t.kind==${KINDS.wood}){t.tall=.10+.12*t.wide;thick=.06+.50*t.wide*t.wide;t.photo=mix(t.photo,vec3(.078,.100,.034),.5);}
  else if(t.kind==${KINDS.scree}){t.tall=.09;thick=.18;}
  else if(t.kind==${KINDS.soil}){t.tall=.10;thick=.14;}
  else if(t.kind==${KINDS.gravel}){t.tall=.05;thick=.05;}
${dry ? '' : `  // Pale stones and dust are white in the photo. What grows among them is thin, but as green as elsewhere.
  float light=dot(t.photo,vec3(.3,.6,.1)),stony=smoothstep(.13,.24,light)*smoothstep(.58,.80,t.photo.b/max(t.photo.r,t.photo.g));
  thick*=1.-.72*stony;
  t.photo=mix(t.photo,vec3(.92,1.02,.42)*min(light*.62,.17),stony);
`}  if(make.z>thick||t.tall<=0.)return t;
  vec2 s=uv*vec2(textureSize(planDepth,0))-.5,f=fract(s);
  ivec2 i=ivec2(floor(s));
  float a=texelFetch(planDepth,i,0).r,b=texelFetch(planDepth,i+ivec2(1,0),0).r,c=texelFetch(planDepth,i+ivec2(0,1),0).r,e=texelFetch(planDepth,i+1,0).r;
  t.ground=planAt.y-mix(mix(a,b,f.x),mix(c,e,f.x),f.y)*${DEEP}.;
  float slope=max(abs(a-b),abs(a-c))*${DEEP}./(planAt.w*2./float(textureSize(plan,0).x));
  t.any=slope<2.3;
  return t;
}
vec2 windAt(vec2 root){
  float gust=sin(seconds*1.7+root.x*.55+root.y*.31)+.5*sin(seconds*3.1+root.x*1.9);
  return vec2(.8,.6)*gust*.05+vec2(-.6,.8)*sin(seconds*2.3+root.y*2.7)*.02;
}
`;

const vertex = (tile, dry) => `${rooted(tile, dry)}
uniform float broad,high;
out vec3 path,hue,lights,flank;
void main(){
  gl_Position=vec4(2.,2.,2.,1.);
  Spot t=rootOf();
  if(!t.any)return;
  float r=hash(t.root*13.7),up=make.x;
  // Most blades are short. A few stand high above the rest.
  float size=t.tall*high*(.50+.62*r+.7*step(.93,r))*t.fade;
  vec2 way=t.spin*vec2(cos(blade.z),sin(blade.z));
  float lean=blade.w;
  vec3 p=vec3(t.root.x,t.ground-.012,t.root.y);
  p.xz+=way*lean*up*up*size+windAt(t.root)*size*up*up;
  p.y+=size*up*(1.-.28*lean*up);
  // A blade is some millimetres wide, turned any way, and never thinner than most of a pixel.
  vec3 to=normalize(vec3(cameraPosition.x-p.x,0.,cameraPosition.z-p.z));
  vec2 across=normalize(mix(vec2(to.z,-to.x),vec2(-way.y,way.x),.45));
  float narrow=max(mix(.0030,.0010,up)*(1.+r)*broad,t.away*.00050*mix(1.2,.4,up));
  p.xz+=across*make.y*narrow;
  float dry=smoothstep(${dry ? '.25,.85' : '.70,.97'},hash(t.root*3.1+blade.z)),tone=hash(t.root*7.7+blade.w);
  // Bright in the photo means grass in the sun. The blades keep its colour, with dry ones in between.
  hue=t.photo*mix(vec3(.94,1.05,.80),vec3(1.50,1.32,1.00),dry)*(.80+.55*tone);
  path=p-cameraPosition;
  vec2 free=past(path,vec3(0.,1.,0.));
  // Down between the blades it is dark.
  float deep=mix(.34,1.10,pow(up,.8));
  lights=vec3(mix(1.,free.x,free.y)*deep,deep,up);
  flank=normalize(vec3(way.x,.35+lean*up,way.y));
  gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);
}`;

const fragment = `${common}
in vec3 path,hue,lights,flank;
out vec4 colour;
void main(){
  // Both sides of a blade catch light, and sun from behind shines through it.
  vec3 n=normalize(flank),view=normalize(path);
  float side=dot(n,sun),shine=pow(max(0.,dot(view,sun)),3.)*.6;
  float lit_=.62+.62*abs(side);
  vec3 light=direct*lights.x*(lit_+shine)+shaded(lights.y)*.95;
  float gloss=pow(max(0.,dot(reflect(view,side>0.?n:-n),sun)),18.)*.05*lights.x;
  colour=vec4(show(through(hue*light+gloss*direct,path)),1.);
}`;

// Stems with something at their end: 1 stem, 2 a flower, 3 a spike of flowers, 4 the head of a tall grass.
const headVertex = (tile, dry) => `${rooted(tile, dry)}
out vec3 path,hue,lights;
out vec4 leaf;
void main(){
  gl_Position=vec4(2.,2.,2.,1.);
  Spot t=rootOf();
  if(!t.any)return;
  float part=mod(make.w,10.),sort=floor(make.w/10.),r=hash(t.root*13.7);
  float patch_=hash(floor(t.root*.23)+3.),dots=hash(floor(t.root*.9)+5.);
  bool grass_=${dry ? 't.green>.16' : `t.kind==${KINDS.meadow}||t.kind==${KINDS.pasture}`};
  float size;
  if(sort<.5){ // flowers in the grass
    if(!grass_||dots<.42||t.wide<.25)return;
    size=t.tall*(.75+.65*r);
  }else if(sort<1.5){ // fireweed and its like, on rough ground and here and there in a meadow
    if(${dry ? 'true||' : ''}patch_<(grass_?.94:t.kind==${KINDS.scree}||t.kind==${KINDS.soil}?.62:2.)||dots<.62||r<.3)return;
    size=.45+.45*r;
  }else{ // tall grasses
    if(!grass_||hash(floor(t.root*.41)+1.)<${dry ? '.35' : '.62'})return;
    size=${dry ? '.16+.24*r' : '.30+.32*r'};
  }
  size*=t.fade;
  vec2 way=t.spin*vec2(cos(blade.z),sin(blade.z));
  float up=make.x,lean=.10+.22*fract(blade.z*7.);
  vec3 p=vec3(t.root.x,t.ground,t.root.y);
  p.xz+=way*lean*up*up*size+windAt(t.root)*size*up*up*1.6;
  p.y+=size*up;
  vec3 to=normalize(cameraPosition-p);
  vec2 across=normalize(vec2(to.z,-to.x));
  float wide_=max(.0010,t.away*.00036);
  leaf=vec4(make.y,blade.w,part,r);
  hue=t.photo*vec3(.9,1.05,.7);
  if(part>1.5&&part<2.5){
    float big=max(.008+.007*r,t.away*.0009);
    vec3 side=vec3(across.x,0.,across.y),high=normalize(mix(vec3(0.,1.,0.),cross(side,to)*vec3(-1.),.6));
    if(high.y<0.)high=-high;
    p+=side*make.y*big+high*blade.w*big*.8;
    hue=${dry ? 'patch_<.24?vec3(.82,.80,.70):vec3(.84,.55,.02)' : 'patch_<.36?vec3(.86,.86,.80):patch_<.70?vec3(.86,.58,.02):patch_<.85?vec3(.27,.14,.52):vec3(.62,.13,.30)'};
    leaf.z=patch_<${dry ? '.24' : '.36'}?2.:2.2;
  }else if(part>2.5){
    wide_=part>3.5?.011+.007*r:.020+.010*r;
    wide_=max(wide_,t.away*.0008);
    p.xz+=across*make.y*wide_;
    hue=part>3.5?mix(vec3(.50,.40,.22),vec3(.42,.27,.22),r):mix(vec3(.40,.085,.30),vec3(.50,.15,.36),r);
  }else{
    if(sort>.5&&sort<1.5){
      // Narrow leaves all the way up a reddish stem.
      wide_=.052+.02*r;
      leaf=vec4(make.y,make.x*size*30.+r*7.,5.,make.x);
      hue=mix(t.photo,vec3(.085,.145,.040),.6);
    }else if(sort>1.5)hue=mix(hue*1.3,vec3(.40,.34,.18),.55);
    p.xz+=across*make.y*wide_;
  }
  path=p-cameraPosition;
  vec2 free=past(path,vec3(0.,1.,0.));
  float deep=mix(.4,1.05,up);
  lights=vec3(mix(1.,free.x,free.y)*deep,deep,up);
  gl_Position=projectionMatrix*viewMatrix*vec4(p,1.);
}`;

const headFragment = `${common}
in vec3 path,hue,lights;
in vec4 leaf;
out vec4 colour;
float dots(vec2 p){return fract(sin(dot(floor(p),vec2(12.9898,78.233)))*43758.547);}
void main(){
  vec3 c=hue;
  if(leaf.z>4.5){
    float side=abs(leaf.x),right=step(0.,leaf.x),k=leaf.y*.62-side*1.5+right*.5+leaf.w*3.;
    float n=floor(k),long_=(.55+.45*dots(vec2(n,right*7.+3.)))*(1.05-.45*leaf.w),blade_=1.-abs(fract(k)-.5)*2.;
    if(side>.05&&(side>long_||blade_<.42+.55*side/long_))discard;
    c=side<.05?vec3(.13,.085,.045):c*(.65+.6*dots(vec2(n*3.,right+1.)));
  }else if(leaf.z>3.5){
    // Loose seeds round the stem.
    float v=leaf.y*.5+.5,wide_=.95*sin(3.1*pow(v,.7))+.08;
    if(abs(leaf.x)>wide_||dots(vec2(leaf.x*5.+leaf.w*31.,v*26.))<.32+.35*abs(leaf.x))discard;
    c*=.75+.5*dots(vec2(leaf.x*9.,v*40.+3.));
  }else if(leaf.z>2.5){
    float v=leaf.y*.5+.5;
    if(abs(leaf.x)>1.05-.85*v||dots(vec2(leaf.x*3.+leaf.w*17.,v*17.))<.22)discard;
    c*=.6+.8*dots(vec2(leaf.x*4.,v*17.+7.));
  }else if(leaf.z>1.5){
    float r=length(leaf.xy),a=atan(leaf.y,leaf.x);
    if(r>.80+.20*cos(a*(leaf.z<2.1?11.:6.)+leaf.w*6.))discard;
    c=leaf.z<2.1&&r<.34?vec3(.80,.50,.02):c*(.72+.38*r);
  }
  vec3 light=direct*lights.x*(.9+.5*pow(max(0.,dot(normalize(path),sun)),3.))+shaded(lights.y);
  colour=vec4(show(through(c*light,path)),1.);
}`;

/** Where weeds can stand on an island without rain. */
const WEEDS = [KINDS.meadow, KINDS.pasture, KINDS.scree, KINDS.soil, KINDS.sand, KINDS.lava, KINDS.ash];

/** One tile of meadow, sorted so that the first tufts already cover it evenly. */
function meadow(side, count, steps, seed) {
  const rand = random(seed), blade = [], make = [], index = [];
  const grid = Math.ceil(Math.sqrt(count)), spots = [];
  for (let i = 0; i < grid; i++) for (let j = 0; j < grid; j++) spots.push([((i + rand()) / grid) * side, ((j + rand()) / grid) * side]);
  for (const [x, z] of spots) {
    const o = blade.length / 4, turn = rand() * 6.283, lean = 0.2 + 1.05 * rand() ** 1.4, chance = rand();
    for (let k = 0; k <= steps; k++)
      for (const edge of k === steps ? [0] : [-1, 1]) {
        blade.push(x, z, turn, lean);
        make.push(k / steps, edge, chance, 0);
      }
    for (let k = 0; k < steps; k++) {
      const a = o + 2 * k;
      if (k === steps - 1) index.push(a, a + 1, a + 2);
      else index.push(a, a + 1, a + 2, a + 2, a + 1, a + 3);
    }
  }
  return { blade, make, index };
}

/** Flowers and tall grasses of a tile. */
function heads(side, flowers, spikes, tall) {
  const rand = random(23), blade = [], make = [], index = [];
  const quad = (x, z, turn, chance, from, to, kind) => {
    const o = blade.length / 4;
    for (const [edge, k] of [[-1, 0], [1, 0], [-1, 1], [1, 1]]) {
      blade.push(x, z, turn, k * 2 - 1);
      make.push(k ? to : from, edge, chance, kind);
    }
    index.push(o, o + 1, o + 2, o + 2, o + 1, o + 3);
  };
  for (const [count, sort, part, from] of [[flowers, 0, 2, 1], [spikes, 1, 3, 0.55], [tall, 2, 4, 0.66]])
    for (let i = 0; i < count; i++) {
      const x = rand() * side, z = rand() * side, turn = rand() * 6.283, chance = rand() * (sort === 1 ? 0.14 : 0.6);
      quad(x, z, turn, chance, 0, 0.5, 10 * sort + 1);
      quad(x, z, turn, chance, 0.5, 1, 10 * sort + 1);
      quad(x, z, turn, chance, from, 1, 10 * sort + part);
    }
  return { blade, make, index };
}

/** dry: the course lies where it hardly ever rains, and only weeds grow beside the road. */
export function createGrass({ scene, uniforms, plan, low, dry = false }) {
  const rider = { value: new THREE.Vector3() };
  const root = new THREE.Group(), parts = [];
  // Rings round the camera: many fine blades close by, fewer and broader ones farther out.
  const rings = low
    ? [{ tile: 1.6, from: 0, to: 6, much: 420, steps: 2, broad: 1.5 }, { tile: 3.2, from: 5, to: 17, much: 130, steps: 1, broad: 2.1 }, { tile: 6.4, from: 14, to: 60, much: 14, steps: 1, broad: 6, high: 1.35 }]
    : [{ tile: 1.6, from: 0, to: 6.5, much: 1300, steps: 2, broad: 1.1 }, { tile: 3.2, from: 5.5, to: 17, much: 480, steps: 1, broad: 1.55 }, { tile: 6.4, from: 15, to: 45, much: 115, steps: 1, broad: 2.5 }, { tile: 12.8, from: 38, to: 130, much: 20, steps: 1, broad: 9, high: 1.4 }];
  const add = (tile, from, to, broad, high, { blade, make, index }, material) => {
    const g = new THREE.InstancedBufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(blade, 4)); // Three.js wants one of this name
    g.setAttribute('blade', g.getAttribute('position'));
    g.setAttribute('make', new THREE.Float32BufferAttribute(make, 4));
    g.setIndex(index);
    const spots = [], n = Math.ceil(to / tile) + 1;
    for (let i = -n; i <= n; i++)
      for (let j = -n; j <= n; j++) {
        const near = Math.hypot(Math.max(0, Math.abs(i) - 1), Math.max(0, Math.abs(j) - 1)) * tile, far = Math.hypot(Math.abs(i) + 1, Math.abs(j) + 1) * tile;
        if (near < to && far > from * 0.8) spots.push([i, j]);
      }
    const tiles = new THREE.InstancedBufferAttribute(new Float32Array(2 * spots.length), 2);
    tiles.setUsage(THREE.DynamicDrawUsage);
    g.setAttribute('tile', tiles);
    g.instanceCount = 0;
    const m = new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3, side: THREE.DoubleSide, ...material(tile),
      uniforms: { ...uniforms, ...(high > 1 ? plan.wide : plan.near), rider, edge: { value: to }, first: { value: from }, broad: { value: broad }, high: { value: high } },
    });
    const mesh = new THREE.Mesh(g, m);
    mesh.frustumCulled = false;
    mesh.name = 'grass';
    root.add(mesh);
    parts.push({ mesh, tile, spots, tiles });
  };
  rings.forEach((r, k) => add(r.tile, r.from, r.to, r.broad, r.high || 1, meadow(r.tile, r.much * r.tile * r.tile, r.steps, 7 + k), (tile) => ({ vertexShader: vertex(tile, dry), fragmentShader: fragment })));
  const wide = low ? 14 : 30;
  add(3.2, 0, wide, 1, 1, low ? heads(3.2, 60, 30, 60) : heads(3.2, 260, 110, 260), (tile) => ({ vertexShader: headVertex(tile, dry), fragmentShader: headFragment }));
  scene.add(root);
  const frustum = new THREE.Frustum(), both = new THREE.Matrix4(), box = new THREE.Box3();
  return {
    root,
    /** Take the tiles that the camera sees. y: height of the road there. */
    update(camera, y) {
      const { x, z } = camera.position;
      rider.value.set(x, y, z);
      frustum.setFromProjectionMatrix(both.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
      for (const { mesh, tile, spots, tiles } of parts) {
        const left = Math.floor(x / tile), top = Math.floor(z / tile);
        let n = 0;
        for (const [i, j] of spots) {
          box.min.set((left + i) * tile - 0.6, y - 60, (top + j) * tile - 0.6);
          box.max.set((left + i + 1) * tile + 0.6, y + 60, (top + j + 1) * tile + 0.6);
          if (!frustum.intersectsBox(box)) continue;
          tiles.array[2 * n] = i;
          tiles.array[2 * n++ + 1] = j;
        }
        mesh.geometry.instanceCount = n;
        tiles.clearUpdateRanges();
        tiles.addUpdateRange(0, 2 * n);
        tiles.needsUpdate = true;
      }
    },
    dispose() {
      for (const { mesh } of parts) {
        mesh.geometry.dispose();
        mesh.material.dispose();
      }
      root.removeFromParent();
    },
  };
}
