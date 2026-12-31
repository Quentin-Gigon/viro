/**
 * Vineyards. tools/survey/vines.py found every row in the aerial photo. Near the rider a row consists of leaves, stems,
 * wires and posts. Farther away four metres of it are one picture, which is taken from those leaves at the start.
 */
import * as THREE from '../vendor/three.module.js';
import { casting, common } from './light.mjs';
import { reader } from './squares.mjs';
import { leafCover, leafLight } from './trees.mjs';

const PIECE = 4; // metres of row in one picture
const TALL = 1.35; // height of the vines that the leaves are laid out for
const FIELD = 64, PATCH = 16; // cells in which rows are drawn far away and near by
const PICTURES = 8, SIZE = 128; // six leaves and two bunches of grapes

function random(seed) {
  let s = seed >>> 0;
  return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0), s / 4294967296);
}

/** The rows of a square from its file, cut into pieces of about four metres that can follow the slope. */
export function readVines(bytes, count, side) {
  const read = reader(bytes), scale = side / 65535;
  const [x, z, dx, dz] = [0, 1, 2, 3].map(() => read.column(count, 3));
  const tall = read.bytes(count), ends = read.bytes(count), tint = [0, 1, 2].map(() => read.bytes(count));
  if (read.left()) throw Error('Invalid list of vine rows');
  const parts = [];
  for (let i = 0; i < count; i++) {
    const long = Math.hypot(dx[i], dz[i]) * scale, n = Math.max(1, Math.round(long / PIECE));
    for (let k = 0; k < n; k++)
      parts.push({
        x: (x[i] + (dx[i] * k) / n) * scale, z: (z[i] + (dz[i] * k) / n) * scale, dx: (dx[i] * scale) / n, dz: (dz[i] * scale) / n,
        tall: tall[i] * 0.02, tint: [tint[0][i], tint[1][i], tint[2][i]], first: k === 0 && !!(ends[i] & 1), last: k === n - 1 && !!(ends[i] & 2), at: k, row: i,
      });
  }
  return parts;
}

// ---- leaves

/** A vine leaf has five lobes with teeth. It lies across the picture: the stalk at one corner, the tip at the other. */
function drawLeaf(pen, rand, young) {
  const S = SIZE, at = (m, l) => [(0.5 + m - l) * S, (0.5 + m + l) * S], stem = -0.08;
  const lobes = [[0, 0.56, 0.52], [0.87, 0.415, 0.42], [-0.87, 0.415, 0.42], [1.83, 0.335, 0.44], [-1.83, 0.335, 0.44], [2.66, 0.24, 0.36], [-2.66, 0.24, 0.36]].map(
    ([a, long, wide]) => [a + (rand() - 0.5) * 0.1, long * (0.93 + 0.1 * rand()), wide]
  );
  const shape = new Path2D(), steps = 220;
  for (let k = 0; k <= steps; k++) {
    const a = (k / steps - 0.5) * 2 * Math.PI;
    let r = Math.abs(a) > 2.95 ? 0.05 : 0.17;
    for (const [b, long, wide] of lobes) r = Math.max(r, long * (1 - 0.62 * (Math.abs(a - b) / wide) ** 2));
    r *= 1 + 0.045 * (Math.abs(((k * 41) / steps) % 1 - 0.5) * 4 - 1);
    const p = at(stem + r * Math.cos(a), r * Math.sin(a));
    if (k) shape.lineTo(...p);
    else shape.moveTo(...p);
  }
  shape.closePath();
  const base = young ? [122, 142, 62] : [80, 108, 45], rgb = (c, f) => `rgb(${c.map((v) => Math.round(Math.min(255, v * f))).join(',')})`;
  pen.fillStyle = rgb(base, 1);
  pen.fillRect(0, 0, S, S);
  for (let k = 0; k < 90; k++) {
    pen.globalAlpha = 0.16;
    pen.fillStyle = rgb([base[0] * (0.9 + 0.3 * rand()), base[1], base[2] * (0.7 + 0.5 * rand())], 0.72 + 0.6 * rand());
    pen.beginPath();
    pen.arc(rand() * S, rand() * S, S * (0.02 + 0.09 * rand()), 0, 7);
    pen.fill();
  }
  pen.globalAlpha = 1;
  // Veins are lighter, and the leaf is a little darker beside them.
  const line = (from, a, long, wide, colour, alpha) => {
    pen.globalAlpha = alpha;
    pen.strokeStyle = colour;
    pen.lineWidth = wide * S;
    pen.beginPath();
    pen.moveTo(...at(...from));
    pen.lineTo(...at(from[0] + long * Math.cos(a), from[1] + long * Math.sin(a)));
    pen.stroke();
  };
  for (const [a, long] of lobes.slice(0, 5)) {
    line([stem, 0], a, long * 0.96, 0.05, rgb(base, 0.8), 0.35);
    for (let k = 1; k < 6; k++)
      for (const s of [-1, 1]) {
        const t = (k / 6.4) * long, from = [stem + t * Math.cos(a), t * Math.sin(a)];
        line(from, a + s * 0.8, 0.42 * (long - t) + 0.03, 0.007, rgb([150, 168, 92], 1), 0.55);
      }
    line([stem, 0], a, long * 0.96, 0.013, rgb([168, 182, 104], 1), 0.85);
  }
  pen.globalAlpha = 1;
  return shape;
}

/** A bunch of green grapes, hanging from the corner. */
function drawGrapes(pen, rand) {
  const S = SIZE, shape = new Path2D();
  pen.fillStyle = 'rgb(116,126,60)';
  pen.fillRect(0, 0, S, S);
  for (let k = 0; k < 62; k++) {
    const m = -0.30 + 0.66 * (k / 62), wide = 0.17 * (1 - 0.72 * ((m + 0.3) / 0.66)) + 0.02, l = (rand() * 2 - 1) * wide;
    const x = (0.5 + m - l) * S, y = (0.5 + m + l) * S, r = S * 0.047;
    const ball = pen.createRadialGradient(x - r * 0.3, y - r * 0.4, r * 0.1, x, y, r);
    ball.addColorStop(0, 'rgb(196,204,128)');
    ball.addColorStop(0.5, 'rgb(142,156,74)');
    ball.addColorStop(1, 'rgb(74,86,34)');
    pen.fillStyle = ball;
    pen.beginPath();
    pen.arc(x, y, r, 0, 7);
    pen.fill();
    shape.moveTo(x + r, y);
    shape.arc(x, y, r, 0, 7);
  }
  return shape;
}

function leafPictures(renderer, low) {
  const canvas = new OffscreenCanvas(SIZE, SIZE), pen = canvas.getContext('2d', { willReadFrequently: true });
  const data = new Uint8Array(4 * SIZE * SIZE * PICTURES), rand = random(41);
  for (let k = 0; k < PICTURES; k++) {
    pen.globalCompositeOperation = 'source-over';
    const shape = k < 6 ? drawLeaf(pen, rand, k > 3) : drawGrapes(pen, rand);
    const colour = pen.getImageData(0, 0, SIZE, SIZE).data;
    pen.clearRect(0, 0, SIZE, SIZE);
    pen.fillStyle = '#fff';
    pen.fill(shape);
    const cover = pen.getImageData(0, 0, SIZE, SIZE).data, o = 4 * SIZE * SIZE * k;
    for (let i = 0; i < 4 * SIZE * SIZE; i += 4) data.set([colour[i], colour[i + 1], colour[i + 2], cover[i + 3]], o + i);
  }
  const t = new THREE.DataArrayTexture(data, SIZE, SIZE, PICTURES);
  t.format = THREE.RGBAFormat;
  t.colorSpace = THREE.SRGBColorSpace;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.magFilter = THREE.LinearFilter;
  t.generateMipmaps = true;
  t.anisotropy = low ? 2 : 4;
  t.needsUpdate = true;
  renderer.initTexture(t);
  t.image.data = null; // the graphics card has it now
  return t;
}

const add = (a, b, f = 1) => a.map((v, i) => v + b[i] * f), dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a) => add([0, 0, 0], a, 1 / Math.hypot(...a));

/** The leaves of one metre of row: x along it from 0 to 1, y up, z across. The first ones alone already cover it evenly. */
function grow(low) {
  const rand = random(77), leaves = [], shoots = low ? 8 : 12;
  const leaf = (at, side, size, picture) => {
    const down = unit([(rand() - 0.5) * 1.1, -0.35 - 0.5 * rand(), side * (0.35 + 0.55 * rand())]);
    const up = [(rand() - 0.5) * 0.9, 0.7 + 0.3 * rand(), side * (0.35 + 0.5 * rand())];
    const n = unit(add(up, down, -dot(up, down))), wide = cross(n, down), half = size * 0.7071;
    leaves.push({ at: add(at, down, half * 0.5), down, wide, n, half, picture, fold: 0.12 + 0.3 * rand() });
  };
  for (let s = 0; s < shoots; s++) {
    const x = (s + 0.15 + 0.7 * rand()) / shoots, lean = (rand() - 0.5) * 0.24, out = (rand() - 0.5) * 0.16;
    const top = TALL * (0.95 + 0.09 * rand()), foot = 0.50 + 0.07 * rand();
    let side = rand() < 0.5 ? 1 : -1;
    for (let y = foot; y < top; y += (low ? 0.092 : 0.062) + 0.02 * rand()) {
      const t = (y - foot) / (top - foot), young = t > 0.86;
      const node = [x + lean * t, y, out * t * (1 - 0.4 * t) + side * (0.05 + 0.10 * rand()) * (1 - 0.55 * t * t)];
      leaf(node, side, (young ? 0.09 : 0.135) * (0.8 + 0.45 * rand()) * (low ? 1.25 : 1), young ? 4 + Math.floor(2 * rand()) : Math.floor(4.4 * rand()));
      side = -side;
    }
  }
  for (let k = 0; k < (low ? 2 : 6); k++) {
    // Grapes hang low, some behind leaves.
    const side = k % 2 ? 1 : -1, at = [rand(), 0.55 + 0.13 * rand(), side * (0.06 + 0.05 * rand())];
    leaves.push({ at, down: unit([0.1 * (rand() - 0.5), -1, 0.12 * side]), wide: [1, 0, 0], n: [0, 0, side], half: 0.12, picture: 6 + (k % 2), fold: 0 });
  }
  for (let k = leaves.length - 1; k > 0; k--) {
    const j = Math.floor(rand() * (k + 1));
    [leaves[k], leaves[j]] = [leaves[j], leaves[k]];
  }
  // How much sun reaches a leaf from either side of the row, and how much sky.
  const discs = new Float64Array(leaves.flatMap(({ at, n, half }) => [...at, ...n, (half * 0.58) ** 2]));
  const clear = ([x, y, z], [a, b, c]) => {
    let open = 1;
    for (let k = 0; k < discs.length; k += 7) {
      const slant = a * discs[k + 3] + b * discs[k + 4] + c * discs[k + 5];
      if (Math.abs(slant) < 0.05) continue;
      const ty = discs[k + 1] - y, tz = discs[k + 2] - z;
      for (let shift = -1; shift < 2; shift++) {
        const tx = discs[k] + shift - x, far = (tx * discs[k + 3] + ty * discs[k + 4] + tz * discs[k + 5]) / slant;
        if (far > 0.03 && (a * far - tx) ** 2 + (b * far - ty) ** 2 + (c * far - tz) ** 2 < discs[k + 6]) open *= 0.12; // a leaf lets a little light through
      }
      if (open < 0.02) return 0;
    }
    return open;
  };
  const ways = [];
  for (const [e, count] of [[0.45, 6], [0.95, 5]]) for (let k = 0; k < count; k++) ways.push([Math.cos(e) * Math.cos((k * 6.2832) / count), Math.sin(e), Math.cos(e) * Math.sin((k * 6.2832) / count)]);
  ways.push([0, 1, 0]);
  for (const l of leaves) {
    const from = [0, 1, 2, 3].map((k) => add(add(l.at, l.down, l.half * [0.35, -0.35, 0, 0][k]), l.wide, l.half * [0, 0, 0.35, -0.35][k]));
    const mean = (way) => from.reduce((sum, p) => sum + clear(p, way), 0) / from.length;
    // The rows beside it take away the sky low down.
    const sky = ways.reduce((sum, way) => sum + clear(l.at, way) * Math.min(1, way[1] * 0.9 + (0.75 * l.at[1]) / TALL), 0) / ways.length;
    l.light = [mean(unit([0.2, 1.11, 0.97])), mean(unit([0.2, 1.11, -0.97])), sky];
  }
  return leaves;
}

function leafGeometry(leaves) {
  const n = leaves.length, centre = new Float32Array(12 * n), offset = new Float32Array(12 * n), leaf = new Uint8Array(16 * n), light = new Uint8Array(16 * n), index = [];
  leaves.forEach((l, k) => {
    // Stalk, tip and both sides. The halves are folded up along the middle.
    const corners = [[-1, 0, 0, 0, 0], [1, 0, 0, 1, 1], [0, 1, l.fold, 0, 1], [0, -1, l.fold, 1, 0]];
    corners.forEach(([m, w, up, u, v], j) => {
      const o = 4 * k + j, at = add(add(add([0, 0, 0], l.down, m * l.half), l.wide, w * l.half), l.n, up * l.half);
      centre.set([l.at[0], l.at[1] / TALL, l.at[2]], 3 * o);
      offset.set(at, 3 * o);
      leaf.set([u, v, l.picture, Math.round((255 * k) / n)], 4 * o);
      light.set([...l.light.map((q) => Math.round(255 * Math.min(1, q))), 0], 4 * o);
    });
    index.push(4 * k, 4 * k + 1, 4 * k + 2, 4 * k + 1, 4 * k, 4 * k + 3);
  });
  return {
    count: n, index: new THREE.BufferAttribute(new Uint16Array(index), 1),
    attributes: { position: new THREE.BufferAttribute(centre, 3), offset: new THREE.BufferAttribute(offset, 3), leaf: new THREE.BufferAttribute(leaf, 4), light: new THREE.BufferAttribute(light, 4, true) },
  };
}

/** Stem, arms along the wire, wires, and the posts that every fifth metre and the ends of a row have. */
function woodGeometry() {
  const spot = [], out = [], kind = [], index = [], rand = random(9);
  const tube = (points, radii, sides) => {
    points.forEach((p, k) => {
      const q = points[Math.min(points.length - 1, k + 1)], o = points[Math.max(0, k - 1)], along = unit(add(q, o, -1));
      const a = unit(cross(along, [0.3, 0.2, 0.93])), b = cross(along, a);
      for (let j = 0; j < sides; j++) {
        const t = (2 * Math.PI * j) / sides, n = add(add([0, 0, 0], a, Math.cos(t)), b, Math.sin(t));
        spot.push(p[0] + n[0] * radii[k], p[1] + n[1] * radii[k], p[2] + n[2] * radii[k]);
        out.push(...n);
        kind.push(0, j / sides, k / points.length, radii[k]);
        if (k) {
          const v = spot.length / 3 - 1, w = j ? v - 1 : v + sides - 1;
          index.push(v, w, w - sides, v, w - sides, v - sides);
        }
      }
    });
  };
  const bend = () => (rand() - 0.5) * 0.05;
  tube([[0.5, -0.1, 0], [0.5 + bend(), 0.14, bend()], [0.5 + bend(), 0.32, bend()], [0.5, 0.52, 0]], [0.034, 0.026, 0.023, 0.027], 5);
  tube([[0.5, 0.51, 0], [0.36, 0.565, 0.01], [0.10, 0.56, 0]], [0.016, 0.012, 0.008], 4);
  tube([[0.5, 0.51, 0], [0.66, 0.57, -0.01], [0.92, 0.56, 0]], [0.016, 0.011, 0.007], 4);
  // Wires: the shader makes them as thick as they need to be.
  for (const y of [0.56, 0.86, 1.16])
    for (const x of [0, 1]) {
      for (const s of [-1, 1]) {
        spot.push(x, y, 0);
        out.push(0, s, 0);
        kind.push(1, 0, 0, 0);
      }
      const v = spot.length / 3 - 1;
      if (x) index.push(v, v - 1, v - 2, v - 1, v - 3, v - 2);
    }
  // Posts, at the first end, in the middle and at the other end.
  for (const [x, which] of [[0.02, 3], [0.97, 2], [0.98, 4]]) {
    const first = spot.length / 3;
    for (const y of [-0.25, 1.62])
      for (const [a, b] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
        spot.push(x + (which === 3 ? -0.16 : which === 4 ? 0.16 : 0) * Math.max(0, y) * 0.8 + a * 0.024, y, b * 0.018);
        out.push(...unit([a, 0, b]));
        kind.push(which, 0, y, 0);
      }
    for (let k = 0; k < 4; k++) {
      const a = first + k, b = first + ((k + 1) % 4);
      index.push(a, b, b + 4, a, b + 4, a + 4);
    }
    index.push(first + 4, first + 5, first + 6, first + 4, first + 6, first + 7);
  }
  return { index: new THREE.BufferAttribute(new Uint16Array(index), 1), attributes: { position: new THREE.Float32BufferAttribute(spot, 3), out_: new THREE.Float32BufferAttribute(out, 3), kind: new THREE.Float32BufferAttribute(kind, 4) } };
}

// ---- shaders

/** Where a metre of row stands. Every second one is turned round, every second one mirrored. */
const planted = `
in vec4 root;  // x, height, z of its beginning, and the height at its end
in vec4 way;   // to its end, height of the vines, chance
in vec4 paint; // colour, and which posts it has
uniform float full,edge;
struct Row{vec3 along,aside;float long_,back,other,chance;};
Row rowOf(){
  Row r;
  vec3 a=vec3(way.x,0.,way.y);
  r.long_=length(a);
  r.along=a/r.long_;
  r.aside=vec3(-r.along.z,0.,r.along.x);
  r.chance=way.w;
  r.back=step(.5,fract(way.w*2.));
  r.other=step(.5,fract(way.w*4.))*2.-1.;
  return r;
}
vec3 footOf(Row r,float u){return vec3(root.x,mix(root.y,root.w,u),root.z)+r.along*u*r.long_;}
vec3 tinted(){return exp2((paint.rgb*255.-128.)/64.);}
`;

const leafVertex = `
precision highp float;
#ifndef BAKE
uniform vec3 sun;
uniform float seconds,wind;
${casting}
#endif
${planted}
in vec3 offset;
in vec4 leaf,light;
out vec3 path;
out vec2 at;
flat out float picture,own;
flat out vec3 hue;
flat out vec3 reach;
void main(){
  Row r=rowOf();
  float u=mix(position.x,1.-position.x,r.back);
  vec3 foot=footOf(r,u);
#ifdef BAKE
  float big=1.;
#else
  // Fewer and larger leaves with the distance.
  float away=distance(cameraPosition,foot);
  float much=clamp(full/away,.2,1.)*(1.-smoothstep(edge*.9,edge,away));
  float here=clamp((much*1.12-leaf.w/255.)*9.,0.,1.);
  if(here<=0.){gl_Position=vec4(2.,2.,2.,1.);return;}
  float big=here/sqrt(clamp(full/away,.2,1.));
#endif
  vec3 o=offset;
  o.x*=1.-2.*r.back;
  vec3 middle=foot+vec3(0.,position.y*way.z,0.)+r.aside*position.z*r.other;
  vec3 world=middle+(r.along*o.x+vec3(0.,o.y,0.)+r.aside*o.z*r.other)*big;
  own=fract(dot(position,vec3(31.7,53.1,77.3))+r.chance*17.);
#ifndef BAKE
  world+=r.aside*sin(seconds*2.1+own*40.+world.x)*.010*wind*offset.y/.1;
  float over=dot(normalize(sun.xz),r.aside.xz*r.other);
  reach=vec3(mix(light.y,light.x,smoothstep(-.45,.45,over)),light.z,0.);
  // Shadows of other rows, houses and trees. The leaf's own row is left out: its shade is known.
  float shift=min(.34/max(.3,abs(dot(sun.xz,r.aside.xz))),.95);
  vec2 free=past(middle+sun*shift-cameraPosition,vec3(0.,1.,0.));
  reach.x*=mix(1.,free.x,free.y);
  hue=tinted()*(.74+.52*own);
  path=world-cameraPosition;
  gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
#else
  reach=light.xyz;
  hue=vec3(.74+.52*own);
  path=world;
  gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
#endif
  at=leaf.xy;
  picture=leaf.z;
}`;

const leafFragment = `${common}${leafLight}${leafCover}
uniform mediump sampler2DArray leaves;
in vec3 path;
in vec2 at;
flat in float picture,own;
flat in vec3 hue,reach;
out vec4 colour;
void main(){
  vec4 c=texture(leaves,vec3(at,picture));
#if defined(BAKE)
  if(c.a<.45)discard;
  colour=BAKE==1?vec4(sqrt(c.rgb*hue),1.):vec4(reach,1.);
#else
  float cover=leafCover(c.a,at,own*64.,${SIZE}.);
  if(cover<.03)discard;
  vec3 view=normalize(path),n=normalize(cross(dFdx(path),dFdy(path)));
  if(dot(n,view)>0.)n=-n;
  float toward=dot(n,sun);
  vec3 light=onLeaf((toward>0.?toward:-toward*.5)*reach.x,reach.y*(.7+.3*n.y));
  // Sun from behind shines through, and the lower side is paler.
  if(toward<0.)light*=vec3(1.05,1.15,.55);
  vec3 body=c.rgb*hue;
  float gloss=pow(max(0.,dot(reflect(view,n),sun)),14.)*.045*reach.x;
  colour=vec4(show(through(body*light+gloss*direct,path)),cover);
#endif
}`;

const woodVertex = `
precision highp float;
#ifndef BAKE
uniform vec3 sun;
uniform float seconds,wind;
${casting}
#endif
${planted}
in vec3 out_;
in vec4 kind;
out vec3 path,face;
out vec4 skin;
flat out float free_;
void main(){
  Row r=rowOf();
  float grow=way.z/${TALL.toFixed(2)};
  int posts=int(paint.a*255.+.5);
  bool post=kind.x>1.5;
  float u=post?position.x:mix(position.x,1.-position.x,r.back);
  vec3 foot=footOf(r,u);
  float away=0.;
#ifndef BAKE
  away=distance(cameraPosition,foot);
#endif
  bool there=!post||(kind.x<2.5?posts>=4:kind.x<3.5?(posts&1)>0:(posts&2)>0);
  if(!there||away>edge*(post?1.:.62)){gl_Position=vec4(2.,2.,2.,1.);return;}
  vec3 world=foot+vec3(0.,position.y*(post?max(1.,grow):grow),0.)+r.aside*position.z*r.other;
  face=r.along*out_.x*(1.-2.*r.back)+vec3(0.,out_.y,0.)+r.aside*out_.z*r.other;
#ifndef BAKE
  if(kind.x==1.){
    vec3 side=normalize(cross(r.along,world-cameraPosition));
    world+=side*out_.y*max(.0011,away*.00042);
    face=vec3(0.,1.,0.);
  }
  vec2 free=past(world+sun*.4-cameraPosition,vec3(0.,1.,0.));
  free_=mix(1.,free.x,free.y);
  path=world-cameraPosition;
#else
  if(kind.x==1.)world.y+=out_.y*.0015;
  free_=1.;
  path=world;
#endif
  skin=vec4(kind.x,kind.y,position.y,r.chance);
  gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
}`;

const woodFragment = (matter) => `${common}${matter.glsl}
in vec3 path,face;
in vec4 skin;
flat in float free_;
out vec4 colour;
void main(){
  vec3 c;
  float shade=1.;
  vec3 n=normalize(face);
  if(skin.x<.5){
    vec2 q=vec2(skin.y*.5,skin.z);
    c=vec3(.115,.092,.072)*grainOf(BARK,q)*(.6+.6*reliefOf(BARK,q).z);
    shade=mix(.62,.2,smoothstep(.2,.55,skin.z)); // the leaves are above it
  }else if(skin.x<1.5)c=vec3(.30,.31,.32);
  else c=skin.w>.5?vec3(.33,.34,.34):vec3(.21,.175,.135)*grainOf(PLANKS,vec2(skin.y+skin.w*3.,skin.z));
#if defined(BAKE)
  colour=BAKE==1?vec4(sqrt(c),1.):vec4(shade*.6,shade*.6,shade*.7,1.);
#else
  colour=vec4(show(through(c*lit(n,free_*shade,shade),path)),1.);
#endif
}`;

const farVertex = `
precision highp float;
#ifndef SHADOW
uniform vec3 sun;
uniform float seconds,wind;
${casting}
#endif
${planted}
uniform float last;
out vec3 path;
out vec2 at;
flat out vec3 hue;
flat out vec4 share;
void main(){
  // Two pictures: from the side, standing, and from above, lying in the leaves.
  Row r=rowOf();
  vec3 foot=footOf(r,position.x);
  bool top=position.z>.5;
#ifdef SHADOW
  share=vec4(1.);
#else
  float away=distance(cameraPosition,foot);
  float gone=smoothstep(edge*.78,edge*.9,away)*(1.-smoothstep(last*.88,last,away));
  if(gone<=0.){gl_Position=vec4(2.,2.,2.,1.);return;}
  vec3 to=normalize(cameraPosition-foot);
  // Its own shade: is the sun on the side that we see?
  float near_=sign(dot(to.xz,r.aside.xz)),over=dot(normalize(sun.xz),r.aside.xz)*near_;
  vec2 free=past(foot+vec3(0.,way.z*.7,0.)+sun*.5-cameraPosition,vec3(0.,1.,0.));
  share=vec4(top?.5:smoothstep(-.45,.45,over),mix(1.,free.x,free.y),gone,top?smoothstep(.12,.4,to.y):1.);
  hue=tinted()*(.9+.2*fract(r.chance*7.));
#endif
  vec3 world=foot+vec3(0.,(top?.86:position.y*1.06)*way.z,0.)+(top?r.aside*(position.y-.5)*.64:vec3(0.));
  float u=r.back>.5?1.-position.x:position.x;
  at=vec2(u,top?position.y*.25:.25+position.y*.75);
  path=world-cameraPosition;
  gl_Position=projectionMatrix*viewMatrix*vec4(world,1.);
}`;

const farFragment = `${common}${leafLight}
uniform sampler2D row,rowLight;
in vec3 path;
in vec2 at;
flat in vec3 hue;
flat in vec4 share;
out vec4 colour;
void main(){
  vec4 c=texture(row,at);
#ifdef SHADOW
  if(c.a<.4)discard;
  colour=vec4(1.);
#else
  if(c.a<.03)discard;
  vec3 body=c.rgb/c.a,d=texture(rowLight,at).rgb/c.a;
  body*=body;
  float sunny=mix(d.y,d.x,share.x)*share.y;
  float noise=fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
  float cover=smoothstep(.05,.7,c.a)*share.w*clamp(share.z*1.6-noise*.6,0.,1.);
  if(cover<.02)discard;
  colour=vec4(show(through(body*hue*onLeaf(.5*sunny,d.z),path)),cover);
#endif
}`;

export function createVines({ scene, casters, uniforms, matter, renderer, programs, low }) {
  const near = low ? 6 : 9, middle = low ? 24 : 44, last = low ? 150 : 320;
  const fields = new Map();
  let kit = null;

  /** Made when the first vineyard comes near. Most courses have none. */
  function prepare() {
    const leaves = leafPictures(renderer, low), leafy = leafGeometry(grow(low)), wood = woodGeometry();
    const own = { ...uniforms, ...matter.uniforms, leaves: { value: leaves }, full: { value: near }, edge: { value: middle }, last: { value: last }, row: { value: null }, rowLight: { value: null } };
    const make = (vertexShader, fragmentShader, defines = {}) =>
      new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, uniforms: own, vertexShader, fragmentShader, defines, side: THREE.DoubleSide, alphaToCoverage: !defines.SHADOW && !defines.BAKE });
    const looks = { leaf: make(leafVertex, leafFragment), wood: make(woodVertex, woodFragment(matter)), far: make(farVertex, farFragment), shadow: make(farVertex, farFragment, { SHADOW: 1 }) };
    // The picture of four metres: the lower quarter is the view from above, the rest the view from the side.
    const wide = low ? 512 : 1024, high = wide / 2, at = [];
    for (let k = 0; k < PIECE; k++) at.push({ root: [k, 0, 0, 0], way: [1, 0, TALL, (k * 0.31 + 0.07) % 1], paint: [128, 128, 128, 0] });
    const shots = [1, 2].map((BAKE) => {
      const target = new THREE.WebGLRenderTarget(wide, high, { generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter, depthBuffer: true });
      target.texture.anisotropy = 4;
      target.texture.wrapS = THREE.ClampToEdgeWrapping;
      const stage = new THREE.Scene();
      for (const [shape, material] of [[leafy, make(leafVertex, leafFragment, { BAKE })], [wood, make(woodVertex, woodFragment(matter), { BAKE })]]) {
        const m = new THREE.Mesh(planting(shape, rows(at)), material);
        m.frustumCulled = false;
        stage.add(m);
      }
      return { target, stage };
    });
    own.row.value = shots[0].target.texture;
    own.rowLight.value = shots[1].target.texture;
    const quads = {
      index: new THREE.BufferAttribute(new Uint16Array([0, 1, 2, 2, 1, 3, 4, 5, 6, 6, 5, 7]), 1),
      attributes: { position: new THREE.Float32BufferAttribute([0, 0, 0, 1, 0, 0, 0, 1, 0, 1, 1, 0, 0, 0, 1, 1, 0, 1, 0, 1, 1, 1, 1, 1], 3) },
    };
    return { leaves, leafy, wood, quads, looks, shots, painted: false };
  }

  /** Takes the pictures. Has to be repeated until all that belongs in them is ready to be drawn. */
  function paint() {
    if (!fields.size || kit?.painted) return;
    kit ||= prepare();
    const before = renderer.getRenderTarget(), colour = new THREE.Color(), alpha = renderer.getClearAlpha();
    renderer.getClearColor(colour);
    renderer.setClearColor(0, 0);
    const side = new THREE.OrthographicCamera(0, PIECE, TALL * 1.06, 0, 0.1, 10), top = new THREE.OrthographicCamera(0, PIECE, 0.32, -0.32, 0.1, 10);
    side.position.set(0, 0, 5);
    top.position.set(0, 5, 0);
    top.rotation.x = -Math.PI / 2;
    kit.painted = kit.shots.map(({ target, stage }) => {
      const { width: wide, height: high } = target;
      target.scissorTest = false;
      renderer.setRenderTarget(target);
      renderer.clear();
      return [[top, 0, high / 4], [side, high / 4, (high * 3) / 4]].map(([eye, y, h]) => {
        eye.updateMatrixWorld(true);
        target.viewport.set(0, y, wide, h);
        target.scissor.set(0, y, wide, h);
        target.scissorTest = true;
        renderer.setRenderTarget(target);
        return programs.draw(stage, eye);
      });
    }).flat().every(Boolean);
    renderer.setRenderTarget(before);
    renderer.setClearColor(colour, alpha);
    if (kit.painted) kit.shots.forEach(clear);
  }

  function clear({ stage }) {
    for (const m of stage.children) {
      m.geometry.dispose();
      m.material.dispose();
    }
    stage.clear();
  }

  const rows = (list) => ({
    count: list.length,
    root: new THREE.InstancedBufferAttribute(new Float32Array(list.flatMap((l) => l.root)), 4),
    way: new THREE.InstancedBufferAttribute(new Float32Array(list.flatMap((l) => l.way)), 4),
    paint: new THREE.InstancedBufferAttribute(new Uint8Array(list.flatMap((l) => l.paint)), 4, true),
  });

  function planting({ index, attributes }, { count, root, way, paint }) {
    const g = new THREE.InstancedBufferGeometry();
    for (const [name, a] of Object.entries({ ...attributes, root, way, paint })) g.setAttribute(name, a);
    g.setIndex(index);
    g.instanceCount = count;
    return g;
  }

  /** The ball round a cell's vines, so that what is behind the camera is left out. */
  function ball(list) {
    const low_ = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
    for (const { root, way } of list)
      for (const p of [[root[0], root[1], root[2]], [root[0] + way[0], root[3] + way[2], root[2] + way[1]]])
        p.forEach((v, k) => {
          low_[k] = Math.min(low_[k], v);
          high[k] = Math.max(high[k], v);
        });
    const c = new THREE.Vector3(...low_.map((v, k) => (v + high[k]) / 2));
    return new THREE.Sphere(c, Math.hypot(...low_.map((v, k) => high[k] - v)) / 2 + 1);
  }

  const chance = (x, z) => {
    const v = Math.sin(x * 12.9898 + z * 78.233) * 43758.5453;
    return v - Math.floor(v);
  };

  /** Heights are asked for only once per place: the end of one piece is the beginning of the next. */
  function plant(cell, pieces, step, heightAt) {
    const list = [];
    for (const p of pieces) {
      const n = Math.max(1, Math.round(Math.hypot(p.dx, p.dz) / step));
      let before = heightAt(p.x, p.z);
      if (!Number.isFinite(before)) before = heightAt(p.x + p.dx / 2, p.z + p.dz / 2); // the next square is not there yet
      for (let k = 0; k < n; k++) {
        const x = p.x + (p.dx * k) / n, z = p.z + (p.dz * k) / n;
        let after = heightAt(p.x + (p.dx * (k + 1)) / n, p.z + (p.dz * (k + 1)) / n);
        if (!Number.isFinite(after)) after = before;
        const steep = Math.abs(after - before) / Math.hypot(p.dx / n, p.dz / n);
        if (steep < 1.6) {
          // Posts stand every five metres or so.
          const post = step < 2 && (p.at * n + k) % 5 === 2 ? 4 : 0;
          list.push({ root: [x, before, z, after], way: [p.dx / n, p.dz / n, p.tall, chance(x, z)], paint: [...p.tint, post + (p.first && k === 0 ? 1 : 0) + (p.last && k === n - 1 ? 2 : 0)] });
        }
        before = after;
      }
    }
    return list.filter(({ root }) => Number.isFinite(root[1] + root[3]));
  }

  const put = (home, shape, buffers, material, sphere, name) => {
    const g = planting(shape, buffers);
    g.boundingSphere = sphere;
    const m = new THREE.Mesh(g, material);
    m.matrixAutoUpdate = false;
    m.name = name;
    home.add(m);
    return m;
  };

  function show(cell, heightAt) {
    const list = plant(cell, cell.pieces, cell.fine ? 1 : PIECE, heightAt);
    cell.meshes = [];
    cell.made = true;
    if (!list.length) return;
    const buffers = rows(list), sphere = ball(list);
    if (cell.fine) cell.meshes = [put(scene, kit.leafy, buffers, kit.looks.leaf, sphere, 'vines'), put(scene, kit.wood, buffers, kit.looks.wood, sphere, 'vine stems')];
    else cell.meshes = [put(scene, kit.quads, buffers, kit.looks.far, sphere, 'vines far'), put(casters, kit.quads, buffers, kit.looks.shadow, sphere, 'vines shadow')];
  }

  function hide(cell) {
    for (const m of cell.meshes) {
      m.removeFromParent();
      m.geometry.dispose();
    }
    cell.meshes = [];
    cell.made = false;
  }

  const away = (c, x, z) => Math.hypot(Math.max(c.left - x, 0, x - c.left - c.side), Math.max(c.top - z, 0, z - c.top - c.side));
  const release = (field) => {
    hide(field);
    for (const c of field.patches) hide(c);
  };
  return {
    paint,
    /** The rows of a square that has been loaded. */
    add(name, pieces, { left, top }) {
      const cells = new Map();
      const cell = (side, x, z, more) => {
        const i = Math.floor(x / side), j = Math.floor(z / side), key = `${side} ${i} ${j}`;
        if (!cells.has(key)) cells.set(key, { left: i * side, top: j * side, side, pieces: [], meshes: [], made: false, ...more });
        return cells.get(key);
      };
      for (const p of pieces) {
        p.x += left;
        p.z += top;
        const x = p.x + p.dx / 2, z = p.z + p.dz / 2, field = cell(FIELD, x, z), patch = cell(PATCH, x, z, { fine: true });
        field.patches ||= new Set();
        field.patches.add(patch);
        field.pieces.push(p);
        patch.pieces.push(p);
      }
      fields.set(name, [...cells.values()].filter((c) => !c.fine));
    },
    drop(name) {
      for (const field of fields.get(name) || []) release(field);
      fields.delete(name);
    },
    /** Round the camera. Returns whether something new throws a shadow. all: do not spread the work over many frames. */
    update({ x, z }, heightAt, all = false) {
      const next = [];
      paint();
      for (const list of fields.values())
        for (const f of list) {
          f.away = away(f, x, z);
          if (!f.made && f.away < last + 15) next.push(f);
          else if (f.made && f.away > last * 1.15 + 25) release(f);
          if (f.away > middle * 1.15 + 25) continue;
          for (const c of f.patches) {
            c.away = away(c, x, z);
            if (!c.made && c.away < middle + 6) next.push(c);
            else if (c.made && c.away > middle * 1.15 + 25) hide(c);
            if (!c.meshes.length) continue;
            // Patches farther out need only the first leaves.
            const [leaf, wood] = c.meshes;
            leaf.geometry.setDrawRange(0, 6 * Math.ceil(kit.leafy.count * Math.min(1, 1.12 * Math.max(0.2, near / Math.max(1, c.away)))));
            leaf.visible = wood.visible = c.away < middle;
          }
        }
      if (!next.length || !kit.painted) return false;
      next.sort((a, b) => a.away / (a.fine ? 1 : 6) - b.away / (b.fine ? 1 : 6));
      const start = performance.now();
      let cast = false;
      for (const c of next) {
        show(c, heightAt);
        cast ||= !c.fine && c.away < 140;
        if (!all && performance.now() - start > 1.2) break;
      }
      return cast;
    },
    dispose() {
      for (const name of [...fields.keys()]) this.drop(name);
      if (!kit) return;
      kit.leaves.dispose();
      for (const shot of kit.shots) {
        clear(shot);
        shot.target.dispose();
      }
      for (const m of Object.values(kit.looks)) m.dispose();
    },
  };
}
