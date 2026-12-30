/**
 * Walls, parapets, rails, fences, bridges, railways, power lines, wind turbines and street furniture where they stand.
 * tools/survey/things.py measured them or took them from the maps. Close to the rider they get their full shape.
 */
import * as THREE from '../vendor/three.module.js';
import { common } from './light.mjs';
import { load, reader, unpack } from './squares.mjs';

const SHEET = 0, BAR = 1, RAIL = 2, WIRE = 3, TRACK = 4, FENCE = 5;
const MASONRY = 0, RUBBLE = 1, CONCRETE = 2, BLOCKS = 3, KERB = 4, STEEL = 5, WOOD = 6, HEDGE = 7, ASPHALT = 8, ARCADE = 9, PLAIN = 10, BALLAST = 11, PAINT = 12, MESH = 13, STONE = 14, STRIPES = 15;
const CELL = 150, LONGEST = 110; // metres: lines are kept in cells, cut into pieces of this length
const FAR = { [MASONRY]: 900, [RUBBLE]: 520, [CONCRETE]: 1600, [BLOCKS]: 480, [KERB]: 170, [HEDGE]: 600, [ASPHALT]: 2600, [ARCADE]: 3200, [PLAIN]: 1200 };
const SEEN = { post: 300, guide: 260, lamp: 520, bench: 200, bin: 150, stop: 260, milestone: 200, sign: 260, board: 240, fountain: 240, flag: 600, cross: 500, bollard: 160, pole: 900, pylon: 3200, turbine: 12000, mast: 2400, pier: 2600, barrier: 260, tower: 12000 };

/** Reads things.bin. Places are in metres from the middle of the course: east, up, south. */
export async function loadThings(url) {
  const file = await load(url), h = file.header;
  const [a, b] = await Promise.all([unpack(file.block('lines')), unpack(file.block('spots'))]);
  const read = reader(a), kinds = read.bytes(h.lines), made = read.bytes(h.lines), hue = [0, 1, 2].map(() => read.bytes(h.lines));
  const width = read.column(h.lines, 3), height = read.column(h.lines, 3), counts = read.column(h.lines, 3);
  const place = [0, 1, 2].map(() => read.column(h.points, 3));
  if (read.left()) throw Error('Invalid list of lines');
  const lines = [];
  for (let i = 0, at = 0; i < h.lines; at += counts[i++]) {
    const points = new Float32Array(3 * counts[i]);
    for (let k = 0; k < counts[i]; k++) for (let c = 0; c < 3; c++) points[3 * k + c] = place[c][at + k] / 100;
    lines.push({ kind: kinds[i], made: made[i], hue: hue.map((c) => c[i]), width: width[i] / 1000, height: height[i] / 1000, points });
  }
  const s = reader(b), kind = s.bytes(h.spots), where = [0, 1, 2].map(() => s.column(h.spots, 3)), turn = s.bytes(h.spots), size = s.column(h.spots, 3);
  const tint = [0, 1, 2].map(() => s.bytes(h.spots)), note = s.bytes(h.spots);
  if (s.left()) throw Error('Invalid list of spots');
  const spots = Array.from({ length: h.spots }, (_, i) => ({
    kind: h.kinds[kind[i]], x: where[0][i] / 100, y: where[1][i] / 100, z: where[2][i] / 100, turn: (turn[i] / 128) * Math.PI, size: size[i] / 100, hue: tint.map((c) => c[i]), note: note[i],
  }));
  return { lines, spots, texts: h.texts };
}

// at: metres along, metres up from the foot, metres to the nearer end across. look: what it is made of and its colour.
const vertex = `
in vec3 at;
in vec4 look;
out vec3 path,on;
flat out vec4 paint;
void main(){
  on=at;paint=look*255.;
  path=(modelMatrix*vec4(position,1.)).xyz-cameraPosition;
  gl_Position=projectionMatrix*(modelViewMatrix*vec4(position,1.));
}`;

const spotVertex = `
in vec3 at;
in vec4 look;
in vec4 spot;  // foot, and which way it faces
in vec4 grow;  // scale across, up and deep, and a chance
in vec4 hue;
in float own;  // 1: takes the colour of its place, 2: turns with the wind
uniform float seconds;
out vec3 path,on;
flat out vec4 paint;
void main(){
  vec3 q=position;
  if(own>1.5){
    float a=seconds*1.15+grow.w*6.28,c=cos(a),s=sin(a);
    q.xy=mat2(c,s,-s,c)*q.xy;
    q.y+=1.;
  }
  q*=grow.xyz;
  float c=cos(spot.w),s=sin(spot.w);
  // Its front looks to the south before it is turned.
  vec3 w=vec3(q.x*c+q.z*s,q.y,-q.x*s+q.z*c);
  on=at*vec3(1.,grow.y,1.);
  paint=vec4(look.r*255.,own>.5&&own<1.5?hue.rgb*255.:look.gba*255.);
  path=spot.xyz+w-cameraPosition;
  gl_Position=projectionMatrix*viewMatrix*vec4(spot.xyz+w,1.);
}`;

const fragment = (matter) => `${common}${matter.glsl}
in vec3 path,on;
flat in vec4 paint;
out vec4 colour;
float hash(vec2 p){vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1137,.0973));q+=dot(q,q.yzx+19.19);return fract((q.x+q.y)*q.z);}
vec3 light_(vec3 c){return mix(c/12.92,pow((c+.055)/1.055,vec3(2.4)),step(.04045,c));}
// Big stones side by side: 1 on a stone, 0 in the joint, and a number for each stone.
vec2 stones(float along,float long_,float joint,float blur){
  float k=floor(along/long_),a=along-(k+.22*(hash(vec2(k,3.))-.5))*long_,b=(k+1.+.22*(hash(vec2(k+1.,3.))-.5))*long_-along;
  if(a<0.){k-=1.;}else if(b<0.){k+=1.;}
  return vec2(smoothstep(joint-blur,joint+blur,min(abs(a),abs(b))),hash(vec2(k,11.)));
}
void main(){
  float d=length(path);
  vec3 view=path/d,n=normalize(cross(dFdx(path),dFdy(path)));
  if(dot(n,view)>0.)n=-n;
  int made=int(paint.r+.5);
  vec3 c=light_(paint.gba/255.);
  float blur=max(.003,length(fwidth(on.xy))*.7),near=1.-smoothstep(.015,.09,blur);
  float high=on.y,open=mix(.62,1.,smoothstep(0.,.9,high)),mirror=0.;
  vec2 free=pastOwn(path,n,sun);
  float sunny=mix(1.,free.x,free.y);
  vec3 r=vec3(0.,0.,.5),side=normalize(vec3(n.z,0.,-n.x)+vec3(1e-4,0.,0.));
  float bend=.35,cover=1.;
  if(made==${STONE}){
    // Cut granite: speckled, with grey and yellow lichen.
    vec3 g=grainOf(CONCRETE,on.xy*2.6+paint.gb),h=grainOf(ROCK,on.xy*1.3+paint.br*.1);
    r=reliefOf(ROCK,on.xy*1.7+paint.gb);
    float moss=textureLod(relief,vec3(on.xy*.9+paint.gb*.37,float(SCREE)),1.5).b;
    c*=mix(vec3(1.),g*h,.75*near)*(.94+.12*moss);
    c=mix(c,mix(vec3(.16,.155,.13),vec3(.30,.27,.10),step(.5,fract(paint.g*.37))),smoothstep(.56,.74,moss)*.55*near);
    c*=mix(.72,1.,smoothstep(0.,.18,high));
    bend=.4;
  }else if(made==${MASONRY}||made==${RUBBLE}){
    vec2 q=made==${RUBBLE}?on.xy*1.35:on.xy*.92;
    vec3 g=grainOf(WALL,q);
    r=reliefOf(WALL,q);
    float old=textureLod(relief,vec3(on.xy/13.,float(ROCK)),3.5).b;
    c*=mix(vec3(1.),g,.25+.75*near)*(.74+.44*old);
    // Dark runs from the top, where water comes down after rain. No two metres of a wall are alike.
    float along=on.x/2.7+.8*sin(on.x*.213)+.45*sin(on.x*.531+1.7);
    float run=textureLod(relief,vec3(along,on.y/31.+.2+on.x*.0071,float(ROCK)),2.).b;
    c*=1.-.30*smoothstep(.50,.72,run)*smoothstep(.2,1.4,high)*mix(.45,1.,near);
    // From farther off no stone has the colour of the next one.
    float row=floor(on.y/.29),stone_=hash(vec2(floor(on.x/.47+.5*mod(row,2.)+.3*sin(row*2.1)),row));
    c*=mix(1.,.80+.40*stone_,(1.-near)*(1.-smoothstep(.13,.42,blur)));
    // Moss and damp low down and in the joints.
    c=mix(c,c*vec3(.62,.72,.45),(1.-r.z)*.35*near+.25*smoothstep(1.2,0.,high)*old);
    bend=.8;
  }else if(made==${CONCRETE}){
    vec3 g=grainOf(CONCRETE,on.xy);
    r=reliefOf(CONCRETE,on.xy*1.4);
    float along=on.x/3.1+.8*sin(on.x*.187)+.45*sin(on.x*.467+.9);
    float run=textureLod(relief,vec3(along,on.y/40.+on.x*.0063,float(ROCK)),2.5).b,joint=smoothstep(.012-blur*.5,.012+blur,abs(mod(on.x+3.,6.)-3.));
    c*=mix(vec3(1.),g,.35*near+.1)*(.78+.34*run)*mix(1.,mix(.5,1.,joint),near);
  }else if(made==${BLOCKS}||made==${KERB}){
    vec2 s=stones(on.x,made==${KERB}?.92:1.18,.007,blur);
    vec3 g=grainOf(CONCRETE,on.xy*1.6+s.y*7.),h=grainOf(ROCK,on.xy*.8+s.y*3.);
    r=reliefOf(ROCK,on.xy*.9+s.y*5.);
    if(made==${KERB})g=vec3(dot(g*h,vec3(.3,.6,.1))),h=vec3(1.); // sawn granite is grey
    c*=mix(vec3(1.),g*h,.55*near+.05)*(.82+.30*s.y)*mix(1.,mix(.32,1.,s.x),near);
    open=mix(.75,1.,smoothstep(0.,.35,high));
  }else if(made==${STEEL}||made==${PAINT}){
    c*=.92+.12*textureLod(relief,vec3(on.xy/1.7,float(ROCK)),2.).b;
    mirror=made==${STEEL}?.16:.05;
    open=.9;
  }else if(made==${STRIPES}){
    c=fract(on.y/1.2)<.5?vec3(.62,.02,.02):vec3(.80);
    mirror=.05;
  }else if(made==${WOOD}){
    vec3 g=grainOf(PLANKS,on.yx);
    c*=mix(vec3(1.),g,.3+.7*near);
  }else if(made==${HEDGE}){
    vec3 g=grainOf(TURF,on.xy*1.3),t=grainOf(TURF,on.xy*.31);
    r=reliefOf(TURF,on.xy*1.3);
    float lump=textureLod(relief,vec3(on.xy/2.3,float(SCREE)),2.5).b;
    c*=mix(vec3(1.),g*t,.4+.6*near)*(.55+.8*lump);
    bend=1.;
  }else if(made==${ASPHALT}){
    c=vec3(.115,.113,.11)*mix(vec3(1.),grainOf(ASPHALT,on.xz),near);
  }else if(made==${BALLAST}){
    vec2 q=on.xz;
    vec3 g=grainOf(SCREE,q*1.8);
    r=reliefOf(SCREE,q*1.8);
    c*=mix(vec3(1.),g,.4+.6*near);
    // Sleepers every 60 cm.
    float sleeper=smoothstep(.13+blur,.13-blur,abs(fract(on.x/.6)-.5)*.6)*smoothstep(1.27,1.23,abs(on.z));
    c=mix(c,vec3(.235,.215,.19)*mix(vec3(1.),grainOf(PLANKS,on.xz),near),sleeper*(.3+.7*near));
    open=1.;bend=.6;
  }else if(made==${ARCADE}){
    // Pillars with the dark road behind them.
    float gap=5.2,u=abs(fract(on.x/gap)-.5)*gap,pillar=smoothstep(gap*.5-.42-blur,gap*.5-.42+blur,u),wall=smoothstep(1.5+blur,1.5-blur,high)+smoothstep(6.05-blur,6.05+blur,high);
    float solid=clamp(pillar+wall,0.,1.);
    vec3 inner=(direct+skylight)*vec3(.030,.030,.029)*(.35+.65*smoothstep(6.,1.5,high));
    vec3 outer=c*mix(vec3(1.),grainOf(CONCRETE,on.xy),.3*near)*lit(n,sunny,1.);
    colour=vec4(show(through(mix(inner,outer,solid),path)),1.);
    return;
  }else if(made==${PLAIN}){
    // The underside of a bridge. The boards of its mould left their lines, water its stains.
    float board=abs(fract(on.y/.42)-.5)*2.,wash=textureLod(relief,vec3(on.x/9.,on.y/4.,float(ROCK)),2.5).b,cast_=abs(fract(on.x/6.5)-.5)*13.;
    c*=1.7*mix(vec3(1.),grainOf(CONCRETE,on.xy*.8),.6*near)*(.62+.72*wash)*(1.-.16*near*smoothstep(.90,.98,board))*mix(1.,.8,smoothstep(12.93,12.97,cast_));
    c*=.90+.2*hash(vec2(floor(on.y/.42),floor(on.x/6.5+.5)));
  }else if(made==${MESH}){
    // Wire mesh: too fine to see each wire from far away. It is drawn as a veil over what lies behind.
    vec2 q=abs(fract(on.xy/.06)-.5)*.06;
    float wire=1.-smoothstep(.0016,.0016+blur,min(q.x,q.y));
    cover=mix(wire,.11,smoothstep(.004,.02,blur));
  }
  vec3 tilt=normalize(n+(side*r.x+vec3(0.,1.,0.)*r.y)*bend*near);
  vec3 light=lit(tilt,sunny,open);
  if(mirror>0.){
    vec3 back=reflect(view,n);
    light+=distance_(normalize(vec3(back.x,abs(back.y),back.z)))*mirror/max(c,vec3(.05))*(.35+.65*pow(1.-abs(dot(view,n)),3.));
  }
  colour=vec4(show(through(c*light,path)),cover);
}`;

const wireVertex = `
in vec3 other;  // the next place along the wire
in vec2 make;   // half its width, and which side
in vec3 tone;
uniform vec2 view;
out vec3 path;
out vec3 hue;
out float cover;
void main(){
  vec4 a=projectionMatrix*(modelViewMatrix*vec4(position,1.)),b=projectionMatrix*(modelViewMatrix*vec4(other,1.));
  // An end behind the camera moves along the wire to where it can be seen. Its width would be endless otherwise.
  if(a.w<.4&&b.w>.4)a=mix(a,b,(.4-a.w)/(b.w-a.w));
  else if(b.w<.4&&a.w>.4)b=mix(b,a,(.4-b.w)/(a.w-b.w));
  vec2 way=(b.xy/max(b.w,.01)-a.xy/max(a.w,.01))*view;
  vec2 across=normalize(vec2(-way.y,way.x)+vec2(1e-5));
  float pixels=make.x*projectionMatrix[1][1]*view.y*.5/max(a.w,.01),k=max(pixels,.55);
  cover=min(1.,pixels/k*1.6);
  a.xy+=across*make.y*k/(view*.5)*a.w;
  path=(modelMatrix*vec4(position,1.)).xyz-cameraPosition;
  hue=tone;
  gl_Position=a;
}`;
const wireFragment = `${common}
in vec3 path,hue;
in float cover;
out vec4 colour;
void main(){colour=vec4(show(through(hue*hue*(direct*.5+skylight),path)),cover);}`;

/** Vertices of solid things. Every corner knows where on the thing it lies and what that is made of. */
class Shape {
  constructor() {
    this.position = [];
    this.at = [];
    this.look = [];
    this.own = [];
    this.index = [];
  }
  corner(p, at, made, hue, own = 0) {
    this.position.push(p[0], p[1], p[2]);
    this.at.push(at[0], at[1], at[2] || 0);
    this.look.push(made, hue[0], hue[1], hue[2]);
    this.own.push(own);
    return this.position.length / 3 - 1;
  }
  quad(a, b, c, d, u, made, hue, own) {
    const o = [a, b, c, d].map((p, i) => this.corner(p, u[i], made, hue, own))[0];
    this.index.push(o, o + 1, o + 2, o, o + 2, o + 3);
  }
  /** A strip between two lines. from, to: arrays of places. */
  strip(from, to, along, up, made, hue, own) {
    let last = -1;
    from.forEach((p, i) => {
      const o = this.corner(p, [along[i], up[0][i], up[2]?.[0] ?? 0], made, hue, own);
      this.corner(to[i], [along[i], up[1][i], up[2]?.[1] ?? 0], made, hue, own);
      if (last >= 0) this.index.push(last, o, o + 1, last, o + 1, last + 1);
      last = o;
    });
  }
  /** A box between two corners, with its foot at the lower one. */
  box([x0, y0, z0], [x1, y1, z1], made, hue, own) {
    const w = x1 - x0, h = y1 - y0, t = z1 - z0;
    const side = (a, b, long) => this.quad([...a, 0].slice(0, 3), b, [b[0], y1, b[2]], [a[0], y1, a[2]], [[0, 0], [long, 0], [long, h], [0, h]], made, hue, own);
    side([x0, y0, z1], [x1, y0, z1], w);
    side([x1, y0, z1], [x1, y0, z0], t);
    side([x1, y0, z0], [x0, y0, z0], w);
    side([x0, y0, z0], [x0, y0, z1], t);
    this.quad([x0, y1, z1], [x1, y1, z1], [x1, y1, z0], [x0, y1, z0], [[0, h], [w, h], [w, h + t], [0, h + t]], made, hue, own);
    this.quad([x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1], [[0, 0], [w, 0], [w, t], [0, t]], made, hue, own);
  }
  /** A round pole from a to b. */
  pole(a, b, r0, r1, sides, made, hue, own, cap = true) {
    const along = new THREE.Vector3(b[0] - a[0], b[1] - a[1], b[2] - a[2]), long = along.length();
    along.normalize();
    const s = new THREE.Vector3(0.31, 0.2, 0.93).cross(along).normalize(), t = new THREE.Vector3().crossVectors(along, s);
    const ring = (c, r) => Array.from({ length: sides + 1 }, (_, k) => {
      const u = (2 * Math.PI * k) / sides, x = Math.cos(u) * r, y = Math.sin(u) * r;
      return [c[0] + s.x * x + t.x * y, c[1] + s.y * x + t.y * y, c[2] + s.z * x + t.z * y];
    });
    const low = ring(a, r0), high = ring(b, r1), round = (2 * Math.PI * r0) / sides;
    for (let k = 0; k < sides; k++) this.quad(low[k], low[k + 1], high[k + 1], high[k], [[k * round, 0], [(k + 1) * round, 0], [(k + 1) * round, long], [k * round, long]], made, hue, own);
    if (cap) {
      const o = this.corner(b, [0, long], made, hue, own);
      high.forEach((p) => this.corner(p, [r1, long], made, hue, own));
      for (let k = 0; k < sides; k++) this.index.push(o, o + 1 + k, o + 2 + k);
    }
  }
  geometry(kind = THREE.BufferGeometry) {
    const g = new kind();
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.position, 3));
    g.setAttribute('at', new THREE.Float32BufferAttribute(this.at, 3));
    g.setAttribute('look', new THREE.BufferAttribute(new Uint8ClampedArray(this.look), 4, true));
    if (this.own.some(Boolean)) g.setAttribute('own', new THREE.Float32BufferAttribute(this.own, 1));
    g.setIndex(this.index);
    return g;
  }
}

/** The points of a line as places from a corner, with how far along it each lies. */
function walk(points, from, to, corner) {
  const list = [], along = [];
  let far = 0;
  for (let i = from; i <= to; i++) {
    const p = [points[3 * i] - corner[0], points[3 * i + 1] - corner[1], points[3 * i + 2] - corner[2]];
    if (i > from) far += Math.hypot(p[0] - list.at(-1)[0], p[2] - list.at(-1)[2]);
    list.push(p);
    along.push(far);
  }
  return { list, along };
}

/** Unit vectors to the right of a line at each point, stretched in corners so that its width stays. */
function rights(list) {
  return list.map((p, i) => {
    const a = list[Math.max(0, i - 1)], b = list[Math.min(list.length - 1, i + 1)], m = Math.hypot(b[0] - a[0], b[2] - a[2]) || 1;
    return [-(b[2] - a[2]) / m, (b[0] - a[0]) / m];
  });
}

const zero = (n) => Array(n).fill(0);

/** Adds a piece of a line to a shape. veil: the shape for what one can see through. */
function draw(shape, veil, line, corner, low) {
  const { kind, made, hue, width, first, second } = line;
  const { list, along } = first(corner);
  const n = list.length, start = line.start;
  const far = along.map((v) => v + start);
  if (kind === SHEET) {
    const other = second(corner).list;
    const up = other.map((q, i) => Math.hypot(q[0] - list[i][0], q[1] - list[i][1], q[2] - list[i][2]));
    // A wall that hangs down from its top counts from its foot all the same.
    const down = other[0][1] < list[0][1] && made === MASONRY;
    shape.strip(list, other, far, down ? [up, zero(n)] : [zero(n), up, made === ASPHALT ? [0, 8] : null], made, hue);
    return;
  }
  const right = rights(list);
  const beside = (off, up = 0) => list.map((p, i) => [p[0] + right[i][0] * off, p[1] + up, p[2] + right[i][1] * off]);
  if (kind === BAR) {
    const other = second(corner).list, h = width / 2;
    const top = (off) => other.map((p, i) => [p[0] + right[i][0] * off, p[1], p[2] + right[i][1] * off]);
    const tall = other.map((q, i) => q[1] - list[i][1]);
    shape.strip(beside(h), top(h), far, [zero(n), tall], made, hue);
    shape.strip(top(h), top(-h), far, [tall, tall.map((v) => v + width)], made, hue);
    shape.strip(top(-h), beside(-h), far, [tall, zero(n)], made, hue);
    for (const i of [0, n - 1]) shape.quad(beside(-h)[i], beside(h)[i], top(h)[i], top(-h)[i], [[0, 0], [width, 0], [width, tall[i]], [0, tall[i]]], made, hue);
    return;
  }
  // Something every so many metres along the line: place, direction to the right, metres along.
  const every = (gap, put) => {
    for (let m = Math.ceil(start / gap) * gap - start, i = 0; m <= along[n - 1] && gap > 0; m += gap) {
      while (i < n - 2 && along[i + 1] < m) i++;
      const t = (m - along[i]) / Math.max(1e-6, along[i + 1] - along[i]), mix = (k) => list[i][k] + (list[i + 1][k] - list[i][k]) * t;
      put([mix(0), mix(1), mix(2)], right[i]);
    }
  };
  const stake = (p, r, wide, deep, tall, off = 0) => {
    const f = [-r[1], r[0]], q = (a, b, y) => [p[0] + r[0] * (off + a) + f[0] * b, p[1] + y, p[2] + r[1] * (off + a) + f[1] * b];
    for (const [a, b, c, d] of [[-1, 1, 1, 1], [1, 1, 1, -1], [1, -1, -1, -1], [-1, -1, -1, 1]])
      shape.quad(q(a * deep, b * wide, -0.3), q(c * deep, d * wide, -0.3), q(c * deep, d * wide, tall), q(a * deep, b * wide, tall), [[0, 0], [2 * wide, 0], [2 * wide, tall + 0.3], [0, tall + 0.3]], made, hue);
    shape.quad(q(-deep, wide, tall), q(deep, wide, tall), q(deep, -wide, tall), q(-deep, -wide, tall), [[0, tall], [2 * deep, tall], [2 * deep, tall], [0, tall]], made, hue);
  };
  if (kind === RAIL) {
    // The profile of a steel rail: two waves, on posts.
    const top = line.height, wave = [[0, top], [0.05, top - 0.045], [0.05, top - 0.1], [0, top - 0.155], [0.05, top - 0.21], [0.05, top - 0.265], [0, top - 0.31]];
    const rows = low ? [wave[0], wave[3], wave[6]] : wave;
    for (let k = 0; k + 1 < rows.length; k++) shape.strip(beside(-rows[k][0], rows[k][1]), beside(-rows[k + 1][0], rows[k + 1][1]), far, [zero(n).fill(rows[k][1]), zero(n).fill(rows[k + 1][1])], STEEL, hue);
    every(width, (p, r) => stake(p, r, 0.05, 0.03, top - 0.06, 0.05));
  } else if (kind === FENCE) {
    const tall = line.height;
    every(width, (p, r) => stake(p, r, made === WOOD ? 0.05 : 0.025, made === WOOD ? 0.05 : 0.025, tall));
    if (made === WOOD) for (const y of [tall - 0.12, tall * 0.55]) shape.strip(beside(0.04, y + 0.06), beside(0.04, y - 0.06), far, [zero(n).fill(0.12), zero(n)], WOOD, hue);
    else {
      shape.strip(beside(0, tall), beside(0, tall - 0.045), far, [zero(n).fill(tall), zero(n).fill(tall - 0.045)], STEEL, hue);
      veil.strip(beside(0, tall - 0.05), beside(0, 0.08), far, [zero(n).fill(tall), zero(n)], MESH, hue);
    }
  } else if (kind === TRACK) {
    const half = width / 2, bed = half + 0.95;
    const edge = [[-bed - 0.7, -0.42], [-bed, 0.02], [bed, 0.02], [bed + 0.7, -0.42]];
    for (let k = 0; k < 3; k++) shape.strip(beside(...edge[k]), beside(...edge[k + 1]), far, [zero(n), zero(n), [edge[k][0], edge[k + 1][0]]], BALLAST, hue);
    for (const side of [-1, 1]) {
      const o = side * (half + 0.035);
      shape.strip(beside(o - 0.035, 0.17), beside(o + 0.035, 0.17), far, [zero(n).fill(1), zero(n).fill(1)], STEEL, [150, 150, 152]);
      shape.strip(beside(o - 0.03, 0.02), beside(o - 0.03, 0.17), far, [zero(n), zero(n).fill(0.6)], PAINT, [94, 66, 50]);
      shape.strip(beside(o + 0.03, 0.17), beside(o + 0.03, 0.02), far, [zero(n).fill(0.6), zero(n)], PAINT, [94, 66, 50]);
    }
  }
}

const GALVANISED = [168, 172, 172], DARK = [58, 60, 62], YELLOW = [240, 190, 0], RED = [176, 26, 22], WHITE = [226, 226, 222];

/** What each piece of street furniture looks like, one metre being one unit, its front to the south. */
const MODELS = {
  post(s) {
    // A granite post with a rounded head.
    const ring = [[0.13, 0], [0.125, 0.55], [0.115, 0.76], [0.08, 0.84], [0.03, 0.865]];
    for (let k = 0; k + 1 < ring.length; k++) s.pole([0, ring[k][1] - (k ? 0 : 0.2), 0], [0, ring[k + 1][1], 0], ring[k][0], ring[k + 1][0], 8, STONE, WHITE, 1, k === 3);
  },
  milestone(s) {
    s.box([-0.17, -0.2, -0.1], [0.17, 0.78, 0.1], STONE, WHITE, 1);
    s.pole([0, 0.76, -0.1], [0, 0.76, 0.1], 0.17, 0.17, 12, STONE, WHITE, 1);
  },
  guide(s) {
    s.pole([0, -0.3, 0], [0, 2.9, 0], 0.03, 0.03, 8, STEEL, GALVANISED);
    [[0.75, 2.66, 0.35], [-0.72, 2.5, -0.5], [0.7, 2.34, 0.05]].forEach(([w, y, t]) => {
      const c = Math.cos(t), d = Math.sin(t), p = (u, v) => [u * c, v, u * d];
      const tip = w + Math.sign(w) * 0.08;
      s.quad(p(0, y - 0.065), p(w, y - 0.065), p(w, y + 0.065), p(0, y + 0.065), [[0, 0], [1, 0], [1, 0.13], [0, 0.13]], PAINT, YELLOW);
      s.quad(p(w, y - 0.065), p(tip, y), p(tip, y), p(w, y + 0.065), [[0, 0], [0.1, 0], [0.1, 0.1], [0, 0.13]], PAINT, YELLOW);
      s.quad([p(w * 0.12, y)[0], y + 0.02, p(w * 0.12, y)[2] + 0.004], [p(w * 0.8, y)[0], y + 0.02, p(w * 0.8, y)[2] + 0.004], [p(w * 0.8, y)[0], y + 0.04, p(w * 0.8, y)[2] + 0.004], [p(w * 0.12, y)[0], y + 0.04, p(w * 0.12, y)[2] + 0.004], [[0, 0], [1, 0], [1, 0.1], [0, 0.1]], PAINT, DARK);
    });
    s.box([-0.14, 2.74, -0.012], [0.14, 2.88, 0.012], PAINT, WHITE);
  },
  lamp(s) {
    s.pole([0, -0.3, 0], [0, 1, 0], 0.085, 0.075, 10, STEEL, GALVANISED);
    s.pole([0, 1, 0], [0, 7.3, 0], 0.07, 0.045, 10, STEEL, GALVANISED);
    s.pole([0, 7.25, 0], [0, 7.5, 1.1], 0.03, 0.03, 6, STEEL, GALVANISED);
    s.box([-0.13, 7.44, 1.0], [0.13, 7.53, 1.62], PAINT, [92, 96, 98]);
  },
  bench(s) {
    for (const x of [-0.7, 0.7]) {
      s.box([x - 0.05, -0.2, -0.2], [x + 0.05, 0.42, 0.24], CONCRETE, [158, 156, 150]);
      s.box([x - 0.03, 0.42, -0.24], [x + 0.03, 0.92, -0.18], STEEL, DARK);
    }
    for (const z of [-0.12, 0.03, 0.18]) s.box([-0.95, 0.43, z - 0.06], [0.95, 0.47, z + 0.06], WOOD, WHITE, 1);
    for (const y of [0.62, 0.8]) s.box([-0.95, y, -0.2], [0.95, y + 0.12, -0.16], WOOD, WHITE, 1);
  },
  bin(s) {
    s.pole([0, 0, 0], [0, 0.95, 0], 0.2, 0.22, 12, PAINT, [72, 78, 76]);
    s.pole([0, 0.95, 0], [0, 1.02, 0], 0.23, 0.14, 12, PAINT, [52, 56, 56]);
  },
  stop(s) {
    s.pole([0, -0.3, 0], [0, 2.7, 0], 0.03, 0.03, 8, STEEL, GALVANISED);
    s.box([-0.02, 2.05, -0.015], [0.5, 2.68, 0.015], PAINT, YELLOW);
    s.box([0.06, 2.42, 0.016], [0.42, 2.58, 0.02], PAINT, [24, 32, 74]);
    s.box([-0.16, 1.1, -0.02], [0.16, 1.6, 0.03], PAINT, WHITE);
  },
  sign(s) {
    s.pole([0, -0.3, 0], [0, 2.3, 0], 0.03, 0.03, 8, STEEL, GALVANISED);
    s.box([-0.3, 1.8, 0.02], [0.3, 2.4, 0.04], PAINT, WHITE);
  },
  board(s) {
    for (const x of [-0.62, 0.62]) s.box([x - 0.05, -0.3, -0.05], [x + 0.05, 2.1, 0.05], WOOD, [128, 98, 66]);
    s.box([-0.6, 0.95, -0.02], [0.6, 1.9, 0.03], PAINT, [206, 208, 200]);
    s.box([-0.52, 1.02, 0.032], [0.1, 1.82, 0.036], PAINT, [112, 138, 98]);
    s.box([0.16, 1.02, 0.032], [0.52, 1.82, 0.036], PAINT, [172, 176, 170]);
    s.box([-0.78, 2.06, -0.24], [0.78, 2.12, 0.24], WOOD, [104, 84, 62]);
  },
  fountain(s) {
    s.box([-1.1, -0.2, -0.38], [1.1, 0.56, 0.38], STONE, WHITE, 1);
    s.box([-0.98, 0.5, -0.27], [0.98, 0.565, 0.27], PAINT, [52, 74, 76]);
    s.box([-0.13, -0.2, -0.64], [0.13, 1.25, -0.4], STONE, WHITE, 1);
    s.pole([0, 0.95, -0.42], [0, 0.86, -0.08], 0.018, 0.018, 6, STEEL, DARK);
  },
  flag(s) {
    s.pole([0, -0.3, 0], [0, 7, 0], 0.05, 0.03, 8, PAINT, WHITE);
    const cloth = (x0, x1, y0, y1, z, hue) => {
      for (let k = 0; k < 6; k++) {
        const u = (t) => x0 + ((x1 - x0) * t) / 6, w = (x) => z + 0.09 * Math.sin(x * 4.2) * Math.min(1, x * 1.4);
        s.quad([u(k), y0, w(u(k))], [u(k + 1), y0, w(u(k + 1))], [u(k + 1), y1, w(u(k + 1))], [u(k), y1, w(u(k))], [[0, 0], [1, 0], [1, 1], [0, 1]], PAINT, hue);
      }
    };
    cloth(0.05, 1.45, 5.45, 6.85, 0, [200, 16, 24]);
    for (const z of [0.012, -0.012]) {
      cloth(0.61, 0.89, 5.71, 6.59, z, WHITE);
      cloth(0.31, 1.19, 6.01, 6.29, z, WHITE);
    }
  },
  cross(s) {
    s.box([-0.08, -0.3, -0.08], [0.08, 2.4, 0.08], WOOD, [116, 92, 68]);
    s.box([-0.6, 1.62, -0.07], [0.6, 1.78, 0.07], WOOD, [116, 92, 68]);
  },
  bollard(s) {
    s.pole([0, -0.2, 0], [0, 0.85, 0], 0.06, 0.06, 10, PAINT, DARK);
  },
  pole(s) {
    s.pole([0, -0.3, 0], [0, 8, 0], 0.13, 0.085, 8, WOOD, WHITE, 1);
    s.box([-0.75, 7.4, -0.05], [0.75, 7.5, 0.05], WOOD, WHITE, 1);
  },
  barrier(s) {
    s.box([-0.18, -0.2, -0.18], [0.18, 1.0, 0.18], PAINT, [206, 206, 200]);
    s.pole([0, 0.9, 0], [0.15, 5.6, 0], 0.05, 0.04, 8, STRIPES, RED);
  },
  pylon(s) {
    // A lattice tower, 40 m tall, with three pairs of arms.
    const half = (y) => 2.9 * (1 - y / 40) ** 1.25 + 0.34, bar = (a, b, r) => s.pole(a, b, r, r, 4, STEEL, GALVANISED, 1, false);
    const levels = [0, 5.5, 10.5, 15, 19, 22.5, 25.5, 28, 30.5, 33, 35.5, 40];
    for (const [i, j] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
      for (let k = 0; k + 1 < levels.length; k++) {
        const a = half(levels[k]), b = half(levels[k + 1]);
        bar([i * a, levels[k], j * a], [i * b, levels[k + 1], j * b], 0.13 - 0.007 * k);
        // Diagonals on the face that follows this corner.
        const [ni, nj] = [-j, i];
        bar([i * a, levels[k], j * a], [ni * b, levels[k + 1], nj * b], 0.055);
        bar([ni * a, levels[k], nj * a], [i * b, levels[k + 1], j * b], 0.055);
      }
    }
    for (const [y, w] of [[28, 7.5], [33, 5.6]]) for (const side of [-1, 1]) {
      const h = half(y);
      for (const z of [-1, 1]) {
        bar([side * h, y, z * h], [side * w, y + 0.6, 0], 0.07);
        bar([side * h, y + 2, z * h], [side * w, y + 0.6, 0], 0.06);
      }
      bar([side * w, y + 0.6, 0], [side * w, y - 1.2, 0], 0.07);
    }
  },
  mast(s) {
    s.pole([0, -0.3, 0], [0, 25, 0], 0.32, 0.16, 10, STEEL, GALVANISED, 1);
    for (const [a, y] of [[0, 23], [2.1, 23], [4.2, 23], [1, 19.5]]) s.box([Math.cos(a) * 0.55 - 0.12, y - 1, Math.sin(a) * 0.55 - 0.1], [Math.cos(a) * 0.55 + 0.12, y + 1, Math.sin(a) * 0.55 + 0.1], PAINT, WHITE);
  },
  tower(s) {
    // 100 units tall: a shaft with platforms full of dishes, and a red and white mast.
    s.pole([0, -1, 0], [0, 62, 0], 4.6, 3.2, 20, CONCRETE, WHITE, 1);
    for (const y of [34, 42, 50, 58]) {
      s.pole([0, y, 0], [0, y + 0.8, 0], 6.8, 6.8, 20, CONCRETE, WHITE, 1);
      for (let k = 0; k < 9; k++) {
        const a = (k / 9) * 2 * Math.PI + y;
        if (k % 4) s.pole([Math.cos(a) * 5.4, y + 3, Math.sin(a) * 5.4], [Math.cos(a) * 6.3, y + 3, Math.sin(a) * 6.3], 0.6, 1.5, 12, PAINT, WHITE);
      }
    }
    s.pole([0, 62, 0], [0, 88, 0], 1.3, 0.9, 12, STRIPES, RED);
    s.pole([0, 88, 0], [0, 100, 0], 0.5, 0.25, 8, STRIPES, RED);
  },
  pier(s) {
    s.box([-0.5, 0, -0.65], [0.5, 1, 0.65], CONCRETE, WHITE, 1);
  },
  turbine(s) {
    s.pole([0, 0, 0], [0, 0.985, 0], 0.022, 0.0115, 20, PAINT, WHITE);
    s.box([-0.018, 0.982, -0.07], [0.018, 1.018, 0.03], PAINT, WHITE);
    s.pole([0, 1, 0.03], [0, 1, 0.052], 0.017, 0.008, 12, PAINT, WHITE);
    for (let k = 0; k < 3; k++) {
      const a = (k / 3) * 2 * Math.PI, c = Math.cos(a), d = Math.sin(a), p = (u, v, w) => [c * u - d * v, d * u + c * v, w];
      const wide = [[0.012, 0.007], [0.08, 0.021], [0.2, 0.0155], [0.47, 0.003]];
      for (let i = 0; i + 1 < wide.length; i++) {
        const [r, w] = wide[i], [q, v] = wide[i + 1];
        s.quad(p(-w * 0.35, r, 0.046), p(w * 0.65, r, 0.04), p(v * 0.65, q, 0.043), p(-v * 0.35, q, 0.046), [[0, 0], [1, 0], [1, 1], [0, 1]], PAINT, WHITE, 2);
        s.quad(p(w * 0.65, r, 0.04), p(-w * 0.35, r, 0.034), p(-v * 0.35, q, 0.04), p(v * 0.65, q, 0.043), [[0, 0], [1, 0], [1, 1], [0, 1]], PAINT, WHITE, 2);
      }
    }
  },
};
// Height that a model is drawn for, and whether it grows in width as well.
const TALL = { post: 0.86, milestone: 0.95, guide: 2.9, lamp: 7.5, bench: 1, bin: 0.95, stop: 2.7, sign: 2.4, board: 2.1, fountain: 1, flag: 7, cross: 2.4, bollard: 0.85, pole: 8, barrier: 1, pylon: 40, mast: 25, tower: 100, pier: 1, turbine: 1 };
const GROWS = new Set(['pylon', 'tower', 'turbine', 'mast', 'cross', 'flag']);

export function createThings({ scene, casters, uniforms, matter, renderer, low, data }) {
  const view = new THREE.Vector2(1, 1);
  const own = { ...uniforms, ...matter.uniforms, view: { value: view } };
  const make = (vertexShader, more = {}) => new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, uniforms: own, vertexShader, fragmentShader: fragment(matter), side: THREE.DoubleSide, ...more });
  const solid = make(vertex), placed = make(spotVertex), sheer = make(vertex, { transparent: true, depthWrite: false });
  const plainSpot = make(spotVertex, { fragmentShader: 'precision highp float;out vec4 colour;void main(){colour=vec4(1.);}' });
  const plain = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide, colorWrite: false });
  const thin = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, uniforms: own, vertexShader: wireVertex, fragmentShader: wireFragment, transparent: true, depthWrite: false, side: THREE.DoubleSide });
  const root = new THREE.Group();
  root.name = 'things';
  scene.add(root);

  // Lines, cut into pieces and sorted into cells by how far away they still matter.
  const cells = new Map();
  for (const line of data.lines) {
    const both = line.kind === SHEET || line.kind === BAR, count = line.points.length / 3 / (both ? 2 : 1);
    const reach = line.kind === WIRE ? (low ? 900 : 1900) : line.kind === RAIL || line.kind === FENCE ? 330 : line.kind === TRACK ? 620 : FAR[line.made] || 500;
    for (let a = 0, along = 0; a < count - 1; ) {
      let b = a, long = 0;
      do {
        long += Math.hypot(line.points[3 * b + 3] - line.points[3 * b], line.points[3 * b + 5] - line.points[3 * b + 2]);
        b++;
      } while (b < count - 1 && long < LONGEST);
      const m = 3 * ((a + b) >> 1), x = line.points[m], z = line.points[m + 2], from = a, to = b;
      const i = Math.floor(x / CELL), j = Math.floor(z / CELL), key = `${i},${j},${reach},${line.kind === WIRE}`;
      if (!cells.has(key)) cells.set(key, { x: (i + 0.5) * CELL, z: (j + 0.5) * CELL, reach: low ? reach * 0.7 : reach, wire: line.kind === WIRE, pieces: [], meshes: [], open: false });
      const cell = cells.get(key);
      cell.y ??= line.points[m + 1];
      cell.pieces.push({ ...line, start: along, first: (o) => walk(line.points, from, to, o), second: (o) => walk(line.points, from + count, to + count, o) });
      a = b;
      along += long;
    }
  }

  function wires(cell, corner) {
    const spots = [], other = [], make_ = [], tone = [], index = [];
    for (const p of cell.pieces) {
      const { list } = p.first(corner), spans = list.slice(1).map((q, i) => Math.hypot(q[0] - list[i][0], q[2] - list[i][2]));
      const usual = [...spans].sort((a, b) => a - b)[spans.length >> 1];
      const steps = low ? 6 : 12, line = [];
      list.forEach((a, i) => {
        if (i === list.length - 1) return void line.push(a);
        const b = list[i + 1], sag = p.height * (spans[i] / usual) ** 2;
        for (let k = 0; k < steps; k++) {
          const t = k / steps;
          line.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t - 4 * sag * t * (1 - t), a[2] + (b[2] - a[2]) * t]);
        }
      });
      for (let k = 0; k + 1 < line.length; k++) {
        const o = spots.length / 3;
        for (const [q, r, s] of [[line[k], line[k + 1], 1], [line[k + 1], line[k], -1]])
          for (const e of [-1, 1]) {
            spots.push(...q);
            other.push(...r);
            make_.push(p.width / 2, e * s);
            tone.push(...p.hue.map((v) => v / 255));
          }
        index.push(o, o + 1, o + 2, o + 2, o + 1, o + 3);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(spots, 3));
    g.setAttribute('other', new THREE.Float32BufferAttribute(other, 3));
    g.setAttribute('make', new THREE.Float32BufferAttribute(make_, 2));
    g.setAttribute('tone', new THREE.Float32BufferAttribute(tone, 3));
    g.setIndex(index);
    return g;
  }

  function open(cell) {
    cell.open = true;
    const corner = [cell.x, cell.y, cell.z];
    let g, seen = null;
    if (cell.wire) g = wires(cell, corner);
    else {
      const shape = new Shape(), veil = new Shape();
      for (const piece of cell.pieces) draw(shape, veil, piece, corner, low);
      if (!shape.index.length) return;
      g = shape.geometry();
      if (veil.index.length) seen = new THREE.Mesh(veil.geometry(), sheer);
    }
    cell.meshes = (cell.wire ? [thin] : [solid, plain]).map((m) => new THREE.Mesh(g, m));
    cell.veil = seen;
    for (const m of [...cell.meshes, ...(seen ? [seen] : [])]) {
      m.geometry.computeBoundingSphere();
      m.position.set(...corner);
      m.updateMatrix();
      m.updateMatrixWorld(true);
      m.matrixAutoUpdate = false;
      m.name = cell.wire ? 'wires' : 'walls';
    }
    cell.meshes[0].renderOrder = cell.wire ? 8 : 0;
    root.add(cell.meshes[0]);
    if (seen) {
      seen.renderOrder = 7;
      root.add(seen);
    }
    if (cell.meshes[1] && cell.reach < 1000) casters.add(cell.meshes[1]);
  }
  function shut(cell) {
    for (const m of cell.meshes) m.removeFromParent();
    cell.meshes[0]?.geometry.dispose();
    cell.veil?.removeFromParent();
    cell.veil?.geometry.dispose();
    cell.veil = null;
    cell.meshes = [];
    cell.open = false;
  }

  // Single things, one group per kind.
  const groups = [];
  for (const [kind, build] of Object.entries(MODELS)) {
    const list = data.spots.filter((s) => s.kind === kind);
    if (!list.length) continue;
    const shape = new Shape();
    build(shape);
    if (!shape.own.some(Boolean)) shape.own.fill(0), (shape.own[0] = 0.001);
    const g = shape.geometry(THREE.InstancedBufferGeometry), n = list.length;
    const spot = new THREE.InstancedBufferAttribute(new Float32Array(4 * n), 4), grow = new THREE.InstancedBufferAttribute(new Float32Array(4 * n), 4);
    const hue = new THREE.InstancedBufferAttribute(new Uint8Array(4 * n), 4, true);
    g.setAttribute('spot', spot);
    g.setAttribute('grow', grow);
    g.setAttribute('hue', hue);
    g.instanceCount = 0;
    const throws = !['turbine', 'tower', 'pylon', 'mast', 'pier'].includes(kind);
    const meshes = [new THREE.Mesh(g, placed), ...(throws ? [new THREE.Mesh(g, plainSpot)] : [])];
    for (const m of meshes) {
      m.frustumCulled = false;
      m.visible = false;
      m.name = kind;
    }
    root.add(meshes[0]);
    if (throws) casters.add(meshes[1]);
    groups.push({ kind, list, meshes, spot, grow, hue, geometry: g });
  }

  // Signs with words on them.
  const signs = data.spots.filter((s) => s.kind === 'pass').map((s) => {
    const canvas = document.createElement('canvas');
    canvas.width = 512;
    canvas.height = 192;
    const pen = canvas.getContext('2d');
    pen.fillStyle = '#5a3a1e';
    pen.fillRect(0, 0, 512, 192);
    pen.strokeStyle = '#f4f2ec';
    pen.lineWidth = 7;
    pen.strokeRect(9, 9, 494, 174);
    pen.fillStyle = '#f4f2ec';
    pen.textAlign = 'center';
    pen.textBaseline = 'middle';
    const words = (data.texts[s.note - 1] || '').split('\n');
    words.forEach((w, k) => {
      pen.font = `600 ${words.length > 1 ? 62 : 74}px "Helvetica Neue", Arial, sans-serif`;
      pen.fillText(w, 256, words.length > 1 ? 66 + 66 * k : 98, 460);
    });
    const map = new THREE.CanvasTexture(canvas);
    map.colorSpace = THREE.SRGBColorSpace;
    map.anisotropy = 4;
    const group = new THREE.Group(), board = new THREE.Mesh(new THREE.BoxGeometry(1.6, 0.6, 0.03), [0, 1, 2, 3, 4, 5].map((k) => new THREE.MeshStandardMaterial(k === 4 ? { map, roughness: 0.6 } : { color: 0x8a8d8d, roughness: 0.5 })));
    board.position.y = s.size - 0.3;
    for (const x of [-0.6, 0.6]) {
      const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, s.size + 0.3, 8), new THREE.MeshStandardMaterial({ color: 0x9a9d9d, roughness: 0.4, metalness: 0.3 }));
      pole.position.set(x, s.size / 2 - 0.15, -0.045);
      group.add(pole);
    }
    group.add(board);
    group.position.set(s.x, s.y, s.z);
    group.rotation.y = Math.PI - s.turn;
    root.add(group);
    return { group, map };
  });

  let lastX = Infinity, lastZ = Infinity;
  function gather(x, z) {
    for (const g of groups) {
      const reach = SEEN[g.kind] * (low ? 0.7 : 1);
      let n = 0;
      for (const s of g.list) {
        if (Math.hypot(s.x - x, s.z - z) > reach) continue;
        const up = s.size / TALL[g.kind], wide = g.kind === 'pier' ? s.note / 11 : GROWS.has(g.kind) ? up : 1;
        g.spot.array.set([s.x, s.y, s.z, Math.PI - s.turn], 4 * n);
        g.grow.array.set([wide, up, g.kind === 'pier' ? 1 : wide, (s.x * 0.37 + s.z * 0.11) % 1], 4 * n);
        g.hue.array.set([...s.hue, 255], 4 * n);
        n++;
      }
      g.geometry.instanceCount = n;
      for (const m of g.meshes) m.visible = n > 0;
      for (const a of [g.spot, g.grow, g.hue]) a.needsUpdate = true;
    }
  }

  const work = [];
  return {
    root,
    /** Build what has come near, one cell a frame. Returns true when something new throws a shadow. */
    update(x, z, width, height, all = false) {
      view.set(width, height);
      work.length = 0;
      let changed = false;
      for (const c of cells.values()) {
        const far = Math.hypot(c.x - x, c.z - z) - CELL * 0.6;
        if (!c.open && far < c.reach) work.push([far, c]);
        else if (c.open && far > c.reach * 1.1 + 40) shut(c);
        if (c.meshes[1]) c.meshes[1].visible = far < 230;
      }
      work.sort((a, b) => a[0] - b[0]);
      for (const [far, c] of all ? work : work.slice(0, 1)) {
        open(c);
        changed ||= far < 230 && !c.wire;
      }
      if (all || Math.hypot(x - lastX, z - lastZ) > 12) {
        lastX = x;
        lastZ = z;
        gather(x, z);
        changed = true;
      }
      return changed;
    },
    dispose() {
      for (const c of cells.values()) shut(c);
      for (const g of groups) {
        for (const m of g.meshes) m.removeFromParent();
        g.geometry.dispose();
      }
      for (const { group, map } of signs) {
        map.dispose();
        group.traverse((o) => {
          o.geometry?.dispose();
          for (const m of [].concat(o.material || [])) m.dispose();
        });
      }
      for (const m of [solid, sheer, placed, plainSpot, plain, thin]) m.dispose();
      root.removeFromParent();
      void renderer;
    },
  };
}
